"""Lakehouse de movilidad: descarga las fuentes, carga bronze y silver y comprueba las reglas.

    python scripts/lake.py descargar   # fuentes públicas -> carpeta de datos
    python scripts/lake.py bronze      # ficheros originales -> tablas bronze (todo texto)
    python scripts/lake.py silver      # bronze -> modelo en estrella SILVER_3
    python scripts/lake.py comprobar   # reglas de silver y lo que se ha descartado (sql/consultas/01 y 02)
    python scripts/lake.py ui          # abre el lake en la interfaz web de DuckDB

Las transformaciones están en la carpeta sql/. Este script solo las ejecuta en orden.
"""
import argparse
from datetime import date, timedelta
from pathlib import Path
import shutil
from string import Template
import tomllib
from urllib.request import urlopen

import duckdb

RAIZ = Path(__file__).resolve().parents[1]
MITMA = 'https://movilidad-opendata.mitma.es/'
INE = 'https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/'


def leer_config(ruta=RAIZ / 'config/lake.toml'):
    config = tomllib.loads(Path(ruta).read_text(encoding='utf-8'))
    # Las rutas del fichero de configuración son relativas a la carpeta del proyecto.
    config['datos'] = (RAIZ / config['datos']).resolve()
    config['lake'] = (RAIZ / config['lake']).resolve()
    return config


def dias(config):
    inicio, fin = date.fromisoformat(config['inicio']), date.fromisoformat(config['fin'])
    return [inicio + timedelta(days=n) for n in range((fin - inicio).days + 1)]


def conectar(config, solo_lectura=False):
    """DuckDB es el motor; el lake (catálogo + Parquet) se conecta con ATTACH."""
    lake = config['lake']
    lake.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{config['memoria']}'")
    con.execute(f"SET temp_directory = '{lake / 'tmp'}'")
    con.execute('LOAD ducklake')
    con.execute('LOAD spatial')
    modo = ', READ_ONLY' if solo_lectura else ''
    con.execute(f"ATTACH 'ducklake:{lake / 'catalogo.ducklake'}' AS lake "
                f"(DATA_PATH '{lake / 'ficheros'}'{modo})")
    con.execute('USE lake')
    return con


def existe(con, esquema, tabla):
    return con.execute('SELECT count(*) FROM information_schema.tables WHERE table_catalog = ? '
                       'AND table_schema = ? AND table_name = ?', ['lake', esquema, tabla]).fetchall()[0][0] > 0


def ejecutar(con, fichero, **variables):
    """Ejecuta un fichero de sql/ como una sola transacción: o se aplica entero o no se aplica.

    Los $nombres del fichero se sustituyen por las variables (rutas, día, año).
    """
    sql = Template((RAIZ / 'sql' / fichero).read_text(encoding='utf-8')).substitute(variables)
    con.execute('BEGIN')
    try:
        con.execute(sql)
        con.execute('COMMIT')
    except Exception:
        con.execute('ROLLBACK')
        raise


# ---------------------------------------------------------------------------------------------
# descargar
# ---------------------------------------------------------------------------------------------
def fuentes(config):
    """Lo que se descarga: (dirección web, fichero dentro de la carpeta de datos)."""
    lista = []
    for dia in dias(config):
        nombre = f'{dia:%Y%m%d}_Viajes_distritos.csv.gz'
        lista.append((f'{MITMA}estudios_basicos/por-distritos/viajes/ficheros-diarios/{dia:%Y-%m}/{nombre}',
                      f'mitma/viajes/{nombre}'))
    # Un shapefile son 5 ficheros que van juntos.
    for extension in ('shp', 'shx', 'dbf', 'prj', 'cpg'):
        lista.append((f'{MITMA}zonificacion/zonificacion_distritos/zonificacion_distritos.{extension}',
                      f'mitma/zonificacion/zonificacion_distritos.{extension}'))
    lista.append((f'{MITMA}zonificacion/zonificacion_distritos/nombres_distritos.csv',
                  'mitma/zonificacion/nombres_distritos.csv'))
    lista.append((f'{MITMA}zonificacion/relacion_ine_zonificacionMitma.csv',
                  'mitma/zonificacion/relacion_ine_zonificacionMitma.csv'))
    lista.append((INE + '65032.csv', 'ine/65032.csv'))  # censo anual de población por sección
    lista.append((INE + '30824.csv', 'ine/30824.csv'))  # atlas de renta por sección
    return lista


def descargar(config):
    for url, nombre in fuentes(config):
        destino = config['datos'] / nombre
        if destino.exists():
            print('ya está  ', nombre)
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        # Se baja con otro nombre y se renombra al acabar: un fichero a medias nunca
        # parece completo.
        temporal = destino.with_name(destino.name + '.part')
        with urlopen(url, timeout=120) as respuesta, temporal.open('wb') as fichero:
            shutil.copyfileobj(respuesta, fichero)
        temporal.rename(destino)
        print('descargado', nombre)


# ---------------------------------------------------------------------------------------------
# bronze
# ---------------------------------------------------------------------------------------------
def aemet_a_utf8(config):
    """AEMET publica sus JSON en latin-1 y DuckDB solo lee JSON en UTF-8.

    Se hace una copia en UTF-8 con el mismo contenido; el original no se toca.
    """
    copia = config['lake'] / 'tmp' / 'aemet'
    copia.mkdir(parents=True, exist_ok=True)
    for original in (config['datos'] / 'aemet').glob('*.json'):
        (copia / original.name).write_text(original.read_bytes().decode('latin-1'), encoding='utf-8')
    return copia


def bronze(config, recargar=False):
    con = conectar(config)
    con.execute('CREATE SCHEMA IF NOT EXISTS bronze')
    datos = config['datos']
    for tabla in ('relacion_ine_mitma', 'zonificacion_distritos', 'nombres_distritos',
                  'poblacion_secciones', 'renta_secciones', 'calendario_festivos'):
        ejecutar(con, f'bronze/{tabla}.sql', datos=datos)
        print('bronze', tabla)
    aemet = aemet_a_utf8(config)
    for tabla in ('estaciones_aemet', 'observaciones_aemet'):
        ejecutar(con, f'bronze/{tabla}.sql', aemet=aemet)
        print('bronze', tabla)
    # Los viajes se cargan día a día; un día ya cargado no se vuelve a leer (salvo --recargar).
    cargados = set()
    if existe(con, 'bronze', 'viajes_distritos'):
        cargados = {fila[0] for fila in con.execute('SELECT DISTINCT fecha FROM bronze.viajes_distritos').fetchall()}
    for dia in dias(config):
        if f'{dia:%Y%m%d}' in cargados and not recargar:
            print('bronze viajes_distritos', dia, 'ya estaba')
            continue
        ejecutar(con, 'bronze/viajes_distritos.sql', datos=datos, dia=f'{dia:%Y%m%d}')
        print('bronze viajes_distritos', dia)
    con.close()


# ---------------------------------------------------------------------------------------------
# silver
# ---------------------------------------------------------------------------------------------
def silver(config):
    con = conectar(config)
    con.execute('CREATE SCHEMA IF NOT EXISTS silver')
    con.execute('CREATE SCHEMA IF NOT EXISTS control')
    con.execute('CREATE TABLE IF NOT EXISTS control.descartes '
                '(tabla VARCHAR, motivo VARCHAR, dia DATE, filas BIGINT, cantidad DOUBLE)')
    con.execute("COMMENT ON TABLE control.descartes IS 'Lo que silver deja fuera: tabla, motivo, "
                "día (si va por días), filas y cuánto suponen (personas, viajes...)'")
    anio = date.fromisoformat(config['inicio']).year
    for fichero in ('01_silver_distritos.sql', '02_secciones.sql', '03_silver_demografia.sql',
                    '04_silver_economia.sql', '05_silver_meteorologia.sql', '06_silver_festivos.sql'):
        ejecutar(con, f'silver/{fichero}', anio=anio)
        print('silver', fichero)
    for dia in dias(config):
        ejecutar(con, 'silver/07_silver_viajes.sql', dia=dia.isoformat(), dia_mitma=f'{dia:%Y%m%d}')
        print('silver 07_silver_viajes.sql', dia)
    con.close()


def comprobar(config):
    con = conectar(config, solo_lectura=True)
    # Son las dos primeras consultas guardadas: las mismas que se ven en la web.
    reglas = con.sql((RAIZ / 'sql/consultas/01_reglas_silver.sql').read_text(encoding='utf-8'))
    reglas.show(max_rows=100)
    con.sql((RAIZ / 'sql/consultas/02_descartes.sql').read_text(encoding='utf-8')).show(max_rows=100)
    fallos = con.sql('SELECT sum(fallos) FROM reglas').fetchall()[0][0]
    con.close()
    if fallos:
        raise SystemExit(f'{fallos} fallos en las reglas de silver')
    print('Todas las reglas de silver se cumplen.')


def ui(config):
    """Interfaz web de DuckDB (http://localhost:4213) con el lake conectado en solo lectura."""
    con = conectar(config, solo_lectura=True)
    con.execute('LOAD ui')
    print(con.execute('CALL start_ui_server()').fetchall()[0][0], '· Ctrl+C para cerrar')
    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paso', choices=['descargar', 'bronze', 'silver', 'comprobar', 'ui'])
    parser.add_argument('--recargar', action='store_true', help='bronze: vuelve a leer los días ya cargados')
    argumentos = parser.parse_args()
    config = leer_config()
    if argumentos.paso == 'bronze':
        bronze(config, argumentos.recargar)
    else:
        {'descargar': descargar, 'silver': silver, 'comprobar': comprobar, 'ui': ui}[argumentos.paso](config)
