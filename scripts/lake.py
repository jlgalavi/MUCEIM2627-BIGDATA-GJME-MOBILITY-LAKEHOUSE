"""Lakehouse de movilidad: descarga las fuentes, carga bronze y silver y comprueba las reglas.

    python scripts/lake.py descargar   # fuentes públicas -> carpeta de datos
    python scripts/lake.py bronze      # ficheros originales -> tablas bronze (todo texto)
    python scripts/lake.py silver      # bronze -> modelo en estrella SILVER_3
    python scripts/lake.py gold        # silver -> tablas para el análisis (sql/gold, en orden)
    python scripts/lake.py comprobar   # reglas de silver y lo que se ha descartado (sql/consultas/01 y 02)
    python scripts/lake.py ui          # abre el lake en la interfaz web de DuckDB

Las transformaciones están en la carpeta sql/. Este script solo las ejecuta en orden.
"""
import argparse
from contextlib import closing, contextmanager, nullcontext
import csv
from datetime import date, datetime, timedelta, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
from string import Template
from tempfile import TemporaryDirectory
import tomllib
from typing import NamedTuple
from urllib.request import urlopen
from uuid import UUID, uuid4

import duckdb
from calendario_2023 import ARCHIVOS_CARGA, BOE, URL_BOE

RAIZ = Path(__file__).resolve().parents[1]
# Airflow indica aquí la configuración de cada ejecución.
CONFIG = Path(os.environ.get('LAKE_CONFIG', RAIZ / 'config/lake.toml'))
MITMA = 'https://movilidad-opendata.mitma.es/'
INE = 'https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/'


def leer_config(ruta=CONFIG):
    config = tomllib.loads(Path(ruta).read_text(encoding='utf-8'))
    # Las rutas del fichero de configuración son relativas a la carpeta del proyecto.
    config['datos'] = (RAIZ / config['datos']).resolve()
    config['lake'] = (RAIZ / config['lake']).resolve()
    return config


def dias(config):
    inicio, fin = date.fromisoformat(config['inicio']), date.fromisoformat(config['fin'])
    if fin < inicio:
        raise ValueError('fin debe ser igual o posterior a inicio')
    return [inicio + timedelta(days=n) for n in range((fin - inicio).days + 1)]


def conectar(config, solo_lectura=False):
    """DuckDB es el motor; el lake (catálogo + Parquet) se conecta con ATTACH."""
    lake = config['lake']
    if config.get('reubicar_copia') and not (
        (lake / 'catalogo.ducklake').is_file() and (lake / 'ficheros').is_dir()
    ):
        raise ValueError('reubicar_copia requiere una copia existente del catálogo y de ficheros/')
    if not solo_lectura:
        lake.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{config['memoria']}'")
    con.execute(f"SET threads = {int(config.get('hilos', 2))}")
    con.execute('SET preserve_insertion_order = false')
    con.execute(f"SET temp_directory = '{literal((lake / 'tmp').as_posix())}'")
    con.execute('LOAD ducklake')
    con.execute('LOAD spatial')
    con.execute('SET geometry_always_xy = true')
    opciones = [f"DATA_PATH '{literal((lake / 'ficheros').as_posix())}'"]
    if solo_lectura:
        opciones.append('READ_ONLY')
    if config.get('reubicar_copia'):
        opciones.append('OVERRIDE_DATA_PATH true')
    con.execute(f"ATTACH 'ducklake:{literal((lake / 'catalogo.ducklake').as_posix())}' AS lake "
                f"({', '.join(opciones)})")
    con.execute('USE lake')
    return con


def existe(con, esquema, tabla):
    return con.execute('SELECT count(*) FROM information_schema.tables WHERE table_catalog = ? '
                       'AND table_schema = ? AND table_name = ?', ['lake', esquema, tabla]).fetchall()[0][0] > 0


@contextmanager
def transaccion(con):
    con.execute('BEGIN')
    try:
        yield
        con.execute('COMMIT')
    except Exception:
        con.execute('ROLLBACK')
        raise


def ejecutar(con, fichero, **variables):
    """Ejecuta un fichero de sql/ como una sola transacción."""
    with transaccion(con):
        con.execute(leer_sql(fichero, **variables))


def leer_sql(fichero, **variables):
    return Template((RAIZ / 'sql' / fichero).read_text(encoding='utf-8')).substitute(variables)


# ---------------------------------------------------------------------------------------------
# descargar
# ---------------------------------------------------------------------------------------------
def fuentes(config, solo=None):
    """Lo que se descarga: (dirección web, fichero dentro de la carpeta de datos).

    solo='viajes' deja los ficheros de cada día; solo='comunes', los que valen para todos los días.
    """
    lista = []
    if solo != 'comunes':
        for dia in dias(config):
            nombre = f'{dia:%Y%m%d}_Viajes_distritos.csv.gz'
            lista.append((f'{MITMA}estudios_basicos/por-distritos/viajes/ficheros-diarios/{dia:%Y-%m}/{nombre}',
                          f'mitma/viajes/{nombre}'))
    if solo == 'viajes':
        return lista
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


def descargar(config, solo=None):
    for url, nombre in fuentes(config, solo):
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
        descarga = datetime.now(timezone.utc).isoformat()
        huella = sha256_archivo(temporal)
        temporal.rename(destino)
        destino.with_name(destino.name + '.descarga.json').write_text(
            json.dumps({'url': url, 'sha256': huella, 'descargado_en': descarga}), encoding='utf-8')
        print('descargado', nombre)


# ---------------------------------------------------------------------------------------------
# bronze
# ---------------------------------------------------------------------------------------------
ARCHIVOS_NOMBRES = {
    'distrito': 'mitma/zonificacion/nombres_distritos.csv',
    'municipio': 'otras_fuentes/mitma/zonificacion/municipio/nombres_municipios.csv',
    'gau': 'otras_fuentes/mitma/zonificacion/gau/nombres_gaus.csv',
}
REFERENCIAS = {
    'relacion_ine_mitma': ('MITMA', ('mitma/zonificacion/relacion_ine_zonificacionMitma.csv',)),
    'zonificacion_distritos': ('MITMA', tuple(
        f'mitma/zonificacion/zonificacion_distritos.{ext}' for ext in ('shp', 'shx', 'dbf', 'prj', 'cpg'))),
    'nombres_zonas': ('MITMA', tuple(ARCHIVOS_NOMBRES.values())),
    'poblacion_secciones': ('INE 65032', ('ine/65032.csv',)),
    'renta_secciones': ('INE 30824', ('ine/30824.csv',)),
    'calendario_festivos': (BOE, tuple(f'calendario/boe_2023/{a}' for a in (*ARCHIVOS_CARGA, 'fuente.json'))),
    'estaciones_aemet': ('AEMET', ('aemet/inventario_estaciones.json',)),
    'observaciones_aemet': ('AEMET', ()),
}
DIARIAS = ('viajes_distritos', 'distritos_descartados')
PATRON_AEMET = re.compile(r'observaciones_diarias_(\d{8})_(\d{8})\.json')


def sha256_archivo(ruta):
    with ruta.open('rb') as fichero:
        return file_digest(fichero, 'sha256').hexdigest()


def manifiesto(datos, rutas):
    archivos = []
    for relativa in rutas:
        ruta = datos / relativa
        if not ruta.is_file():
            raise FileNotFoundError(f'Falta el fichero local {relativa}')
        huella = sha256_archivo(ruta)
        archivo = {'ruta': relativa, 'sha256': huella, 'descargado_en': None}
        evidencia = ruta.with_name(ruta.name + '.descarga.json')
        if evidencia.is_file():
            try:
                meta = json.loads(evidencia.read_text(encoding='utf-8'))
                descarga = datetime.fromisoformat(meta['descargado_en'])
                if meta['sha256'] == huella and descarga.utcoffset() is not None:
                    archivo.update(descargado_en=descarga.isoformat(), url=meta['url'])
            except (ValueError, KeyError, TypeError):
                pass
        archivos.append(archivo)
    identidad = [(a['ruta'], a['sha256']) for a in archivos]
    return archivos, sha256(json.dumps(identidad).encode()).hexdigest()


def json_aemet(ruta):
    contenido = ruta.read_bytes()
    try:
        texto = contenido.decode('utf-8-sig')
        codificacion = 'UTF-8 con BOM' if contenido.startswith(b'\xef\xbb\xbf') else 'UTF-8'
    except UnicodeDecodeError:
        texto = contenido.decode('latin-1')
        codificacion = 'Latin-1'
        if any('\x80' <= caracter <= '\x9f' for caracter in texto):
            raise ValueError(f'Codificación AEMET ambigua en {ruta.name} (bytes de control Latin-1)')
    filas = json.loads(texto)
    if not isinstance(filas, list) or not all(isinstance(fila, dict) for fila in filas):
        raise ValueError(f'Se esperaba un array de objetos AEMET en {ruta.name}')
    return texto, filas, codificacion


def archivos_aemet(datos):
    return sorted(p.relative_to(datos).as_posix() for p in (datos / 'aemet').glob('observaciones_diarias_*.json')
                  if p.is_file() and PATRON_AEMET.fullmatch(p.name))


def intervalo_aemet(relativa):
    inicio, fin = PATRON_AEMET.fullmatch(Path(relativa).name).groups()
    return tuple(date.fromisoformat(fecha) for fecha in (inicio, fin))


def preparar_archivos(datos, copia, archivos, tabla):
    for archivo in archivos:
        relativa = archivo['ruta']
        destino = copia / relativa
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(datos / relativa, destino)
        if sha256_archivo(destino) != archivo['sha256']:
            raise ValueError(f'{relativa} cambió durante la carga')
        if tabla in ('estaciones_aemet', 'observaciones_aemet'):
            texto, filas, codificacion = json_aemet(destino)
            archivo['codificacion'] = codificacion
            if tabla == 'observaciones_aemet':
                inicio, fin = intervalo_aemet(relativa)
                if fin < inicio or any(not inicio <= date.fromisoformat(f['fecha']) <= fin for f in filas):
                    raise ValueError(f'Fechas fuera del intervalo del nombre en {relativa}')
            destino.write_text(texto, encoding='utf-8')


def rutas_diarias(datos, tabla, dia):
    if tabla == 'viajes_distritos':
        return [f'mitma/viajes/{dia:%Y%m%d}_Viajes_distritos.csv.gz']
    base = f'validacion/calidad/{dia:%Y%m%d}_distritos_descartados'
    return [base + ext for ext in ('.csv', '.txt') if (datos / (base + ext)).is_file()]


def crear_control(con):
    con.execute('CREATE SCHEMA IF NOT EXISTS control')
    con.execute('''CREATE TABLE IF NOT EXISTS control.cargas_bronze (
        id UUID, registrado_en TIMESTAMPTZ, fuente VARCHAR, destino VARCHAR, lote VARCHAR,
        referencia_inicio DATE, referencia_fin DATE, archivos JSON, huella_sha256 VARCHAR,
        cambio VARCHAR, estado VARCHAR, filas BIGINT, detalle VARCHAR
    )''')
    con.execute('ALTER TABLE control.cargas_bronze ADD COLUMN IF NOT EXISTS generacion_destino UUID')
    con.execute("COMMENT ON TABLE control.cargas_bronze IS "
                "'Intentos Bronze por tabla y lote. archivos lista rutas, SHA-256 y descarga acreditada por archivo'")


class EventoBronze(NamedTuple):
    lote: str
    estado: str
    inicio: date | None
    fin: date | None
    archivos: str
    huella: str | None
    filas: int | None
    generacion: UUID | None


def eventos_bronze(con, tabla, *, lote=None, generacion=True):
    campos = 'generacion_destino' if generacion else 'NULL'
    filtro = "AND lote = ? AND estado = 'cargado'" if lote else ''
    limite = 'LIMIT 1' if lote else ''
    parametros = [f'bronze.{tabla}', lote] if lote else [f'bronze.{tabla}']
    return [EventoBronze(*fila) for fila in con.execute(f'''
        SELECT lote, estado, referencia_inicio, referencia_fin, archivos, huella_sha256, filas, {campos}
        FROM control.cargas_bronze WHERE destino = ? {filtro}
        ORDER BY registrado_en DESC, id DESC {limite}''', parametros).fetchall()]


def cargado_sin_huella(con, tabla, dia):
    if not existe(con, 'bronze', tabla):
        return False
    if dia is None:
        return True
    return con.execute(f'SELECT EXISTS (FROM bronze.{tabla} WHERE fecha = ?)',
                       [f'{dia:%Y%m%d}']).fetchone()[0]


def filas_lote(con, tabla, dia):
    filtro = ' WHERE fecha = ?' if dia else ''
    parametros = [f'{dia:%Y%m%d}'] if dia else []
    return con.execute(f'SELECT count(*) FROM bronze.{tabla}{filtro}', parametros).fetchone()[0]


def generacion_calidad(con, *, crear=False):
    # Un lote vacío no tiene filas en Parquet. Vinculamos su auditoría a la tabla
    # que lo recibió, incluso si se elimina y después se crea otra con el mismo nombre.
    fila = con.execute("""SELECT comment FROM duckdb_columns()
                          WHERE database_name = 'lake' AND schema_name = 'bronze'
                            AND table_name = 'distritos_descartados' AND column_name = 'fecha'""").fetchone()
    marca = 'Generación Bronze: '
    if fila and fila[0] and fila[0].startswith(marca):
        return fila[0].removeprefix(marca)
    if crear:
        generacion = str(uuid4())
        con.execute(f"COMMENT ON COLUMN bronze.distritos_descartados.fecha IS '{marca}{generacion}'")
        return generacion
    return None


def vigencia_lote(evento, filas, generacion=None, *, calidad=False):
    if filas is None or (filas == 0 and evento.filas):
        return 'lote auditado ausente'
    if evento.filas is None:
        return 'vigencia sin acreditar'
    if filas != evento.filas:
        return 'lote auditado incompleto o alterado'
    if calidad:
        if evento.generacion is None:
            return 'vigencia sin acreditar' if evento.filas == 0 else 'cargado'
        if str(evento.generacion) != generacion:
            return 'lote auditado ausente'
    return 'cargado'


def periodo_tabla(con, tabla, dia):
    if dia:
        return dia, dia
    if tabla in ('poblacion_secciones', 'renta_secciones'):
        minimo, maximo = con.execute(f'SELECT min(Periodo::INT), max(Periodo::INT) FROM bronze.{tabla}').fetchone()
        return (date(minimo, 1, 1), date(maximo, 12, 31)) if minimo is not None else (None, None)
    if tabla == 'calendario_festivos':
        campo = "strptime(fecha_id, '%Y%m%d')::DATE"
    elif tabla == 'observaciones_aemet':
        campo = 'fecha::DATE'
    else:
        return None, None
    return con.execute(f'SELECT min({campo}), max({campo}) FROM bronze.{tabla}').fetchone()


def literal(valor):
    return str(valor).replace("'", "''")


def comprobar_cabecera(ruta, esperadas):
    with ruta.open(encoding='utf-8-sig', newline='') as fichero:
        cabecera = next(csv.reader(fichero, delimiter='|'), [])
    if cabecera not in esperadas:
        raise ValueError(f'Cabecera inesperada en {ruta.name}: {cabecera}')


def cargar_sql(con, tabla, copia, rutas, dia):
    variables = {'datos': literal(copia.as_posix()), 'aemet': literal((copia / 'aemet').as_posix())}
    if tabla == 'nombres_zonas':
        for nivel, relativa in ARCHIVOS_NOMBRES.items():
            ruta = copia / relativa
            esperadas = [['ID', 'name']]
            if nivel == 'municipio':
                esperadas.append(['', 'ID', 'name'])
            comprobar_cabecera(ruta, esperadas)
            variables[nivel] = literal(ruta.as_posix())
    if tabla == 'distritos_descartados':
        comprobar_cabecera(copia / rutas[0], [['fecha', 'zona']])
    if tabla == 'calendario_festivos':
        carpeta = (copia / rutas[0]).parent
        meta = json.loads((carpeta / 'fuente.json').read_text(encoding='utf-8'))
        if (meta['resolucion'], meta['url'], meta['anio']) != (BOE, URL_BOE, 2023) or not re.fullmatch(
            r'[0-9a-f]{64}', meta['sha256_html']
        ):
            raise ValueError(f'La procedencia debe identificar el HTML de {BOE} y el año 2023')
        if meta['sha256_archivos'] != {a: sha256_archivo(carpeta / a) for a in ARCHIVOS_CARGA}:
            raise ValueError('Los archivos del calendario no coinciden con las huellas del generador')
    if dia:
        variables.update(dia=f'{dia:%Y%m%d}', archivo=literal((copia / rutas[0]).as_posix()))
    sql = leer_sql(f'bronze/{tabla}.sql', **variables)
    con.execute(sql)
    if tabla == 'viajes_distritos':
        esperadas = {fila[0] for fila in con.execute('DESCRIBE bronze.viajes_distritos').fetchall()}
        archivo = {fila[0] for fila in con.execute('DESCRIBE fichero_del_dia').fetchall()}
        if esperadas != archivo or not {'fecha', 'periodo', 'origen', 'destino', 'viajes'} <= archivo:
            raise ValueError('Las columnas del fichero de viajes difieren del esquema esperado')


class RecargaRequerida(ValueError):
    """El lote ya existe y falta autorización explícita para sustituirlo."""


def cargar_lote(con, config, fuente, tabla, rutas, recargar, dia=None):
    lote = dia.isoformat() if dia else 'completo'
    anterior = next(iter(eventos_bronze(con, tabla, lote=lote)), None)
    niveles = {ruta: nivel for nivel, ruta in ARCHIVOS_NOMBRES.items()} if tabla == 'nombres_zonas' else {}
    archivos = [{'ruta': ruta, **({'nivel': niveles[ruta]} if niveles else {})} for ruta in rutas]
    huella = cambio = filas = generacion = None
    referencia = (dia, dia)

    def registrar(estado, detalle=None):
        con.execute('INSERT INTO control.cargas_bronze VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    [str(uuid4()), datetime.now(timezone.utc), fuente, f'bronze.{tabla}', lote,
                     *referencia, json.dumps(archivos), huella, cambio, estado, filas, detalle, generacion])

    try:
        if not rutas:
            raise FileNotFoundError(f'No hay archivos locales para {tabla} {lote}')
        if dia and len(rutas) != 1:
            raise ValueError(f'Hay más de un fichero local para {tabla} {lote}: {rutas}')
        if tabla == 'observaciones_aemet':
            intervalos = [intervalo_aemet(ruta) for ruta in rutas]
            referencia = min(i[0] for i in intervalos), max(i[1] for i in intervalos)
        archivos, huella = manifiesto(config['datos'], rutas)
        if niveles:
            for archivo in archivos:
                archivo['nivel'] = niveles[archivo['ruta']]
        detalle_recuperacion = None
        if anterior:
            cambio = 'identico' if anterior.huella == huella else 'modificado'
            if cambio == 'identico' and not recargar:
                presentes = filas_lote(con, tabla, dia) if existe(con, 'bronze', tabla) else None
                marca = generacion_calidad(con) if tabla == 'distritos_descartados' else None
                vigencia = vigencia_lote(anterior, presentes, marca, calidad=tabla == 'distritos_descartados')
                if vigencia == 'cargado':
                    referencia = anterior.inicio, anterior.fin
                    registrar('omitido')
                    print(f'bronze {tabla} {lote} omitido (SHA-256 idéntico)')
                    return 'omitido'
                detalle_recuperacion = f'Recuperado con SHA-256 idéntico: {vigencia}'
            if tabla == 'observaciones_aemet' and cambio == 'modificado':
                previos = {a['ruta']: a['sha256'] for a in json.loads(anterior.archivos)}
                actuales = {a['ruta']: a['sha256'] for a in archivos}
                if previos.items() < actuales.items():
                    cambio = 'ampliado'
        else:
            cambio = 'sin_huella_previa' if cargado_sin_huella(con, tabla, dia) else 'nuevo'
        if cambio in ('modificado', 'sin_huella_previa') and not recargar:
            detalle = 'requiere --recargar'
            if anterior:
                detalle += f' (SHA-256 anterior {anterior.huella}, local {huella})'
            registrar('bloqueado', detalle)
            raise RecargaRequerida(f'{tabla} {lote}: {detalle}')

        with TemporaryDirectory(prefix='bronze-', dir=config['lake']) as temporal:
            copia = Path(temporal)
            preparar_archivos(config['datos'], copia, archivos, tabla)
            with transaccion(con):
                cargar_sql(con, tabla, copia, rutas, dia)
                referencia = periodo_tabla(con, tabla, dia)
                filas = filas_lote(con, tabla, dia)
                if tabla == 'distritos_descartados':
                    generacion = generacion_calidad(con, crear=True)
                registrar('cargado', detalle_recuperacion)
        print(f'bronze {tabla} {lote} cargado ({filas} filas)'
              + (f' · {detalle_recuperacion}' if detalle_recuperacion else ''))
        return 'cargado'
    except RecargaRequerida as error:
        print(f'bronze {tabla} {lote} bloqueado ({error})')
        raise
    except Exception as error:
        filas = generacion = None
        registrar('fallido', str(error))
        print(f'bronze {tabla} {lote} fallido ({error})')
        raise


@contextmanager
def escritor_bronze(config):
    # Serializa la comparación de huellas y las escrituras locales, incluso entre procesos.
    import fcntl

    config['lake'].mkdir(parents=True, exist_ok=True)
    with (config['lake'] / 'bronze.lock').open('ab') as bloqueo:
        fcntl.flock(bloqueo, fcntl.LOCK_EX)
        with closing(conectar(config)) as con:
            yield con


def bronze(config, recargar=False, seleccion=None):
    fechas = dias(config)
    errores = []
    resultados = {estado: [] for estado in ('cargado', 'omitido', 'bloqueado', 'fallido', 'sin archivo')}

    def procesar(con, fuente, tabla, rutas, dia=None):
        identificador = f'{tabla} {dia or "completo"}'
        try:
            estado = cargar_lote(con, config, fuente, tabla, rutas, recargar, dia)
        except Exception as error:
            estado = 'bloqueado' if isinstance(error, RecargaRequerida) else 'fallido'
            errores.append(error)
        resultados[estado].append(identificador)

    with escritor_bronze(config) as con:
        con.execute('CREATE SCHEMA IF NOT EXISTS bronze')
        crear_control(con)
        for tabla, (fuente, rutas) in REFERENCIAS.items():
            if seleccion and tabla != seleccion:
                continue
            if tabla == 'observaciones_aemet':
                rutas = archivos_aemet(config['datos'])
            if tabla == 'zonificacion_distritos':
                rutas = tuple(ruta for ruta in rutas if not ruta.endswith(('.prj', '.cpg'))
                              or (config['datos'] / ruta).is_file())
            procesar(con, fuente, tabla, rutas)
        for dia in fechas:
            for tabla in DIARIAS:
                if seleccion and tabla != seleccion:
                    continue
                rutas = rutas_diarias(config['datos'], tabla, dia)
                if not rutas or not all((config['datos'] / ruta).is_file() for ruta in rutas):
                    print(f'bronze {tabla} {dia} sin archivo local')
                    resultados['sin archivo'].append(f'{tabla} {dia}')
                    if tabla == 'viajes_distritos' and not cargado_sin_huella(con, tabla, dia):
                        errores.append(FileNotFoundError(f'Falta el archivo local de {tabla} {dia}'))
                    continue
                procesar(con, 'MITMA', tabla, rutas, dia)
    print('Resumen Bronze por lote')
    for estado, lotes in resultados.items():
        detalle = f' · {", ".join(lotes)}' if lotes else ''
        print(f'{estado}: {len(lotes)}{detalle}')
    if errores:
        print('Bronze terminó con error. Los lotes cargados del resumen ya están confirmados.')
        raise errores[0]


def ausencias_origen(datos):
    ruta = datos / 'validacion/ausencias_origen.csv'
    if not ruta.is_file():
        return {}
    with ruta.open(encoding='utf-8-sig', newline='') as fichero:
        filas = csv.DictReader(fichero, delimiter=';')
        if filas.fieldnames != ['tabla', 'fecha', 'evidencia']:
            raise ValueError(f'Cabecera inesperada en {ruta}')
        ausencias = {}
        for fila in filas:
            tabla, dia = fila['tabla'], date.fromisoformat(fila['fecha'])
            if tabla not in (*DIARIAS, 'observaciones_aemet') or not (fila['evidencia'] or '').strip():
                raise ValueError(f'Ausencia sin fuente o evidencia en {ruta}: {tabla} {dia}')
            ausencias[tabla, dia] = fila['evidencia']
        return ausencias


def inventario_aemet(datos, rutas):
    observados, declarados, ilegibles = set(), set(), set()
    for relativa in rutas:
        inicio, fin = intervalo_aemet(relativa)
        dias_archivo = {inicio + timedelta(days=n) for n in range((fin - inicio).days + 1)}
        declarados.update(dias_archivo)
        try:
            _, filas, _ = json_aemet(datos / relativa)
            fechas = {date.fromisoformat(f['fecha']) for f in filas}
            if not fechas <= dias_archivo:
                raise ValueError('Fechas fuera del intervalo')
            observados.update(fechas)
        except (ValueError, KeyError, TypeError, OSError):
            ilegibles.update(dias_archivo)
    return observados, declarados, ilegibles


def comparar_huella(datos, rutas, evento, verificar):
    if not rutas:
        return 'sin archivo local'
    if evento is None or evento.huella is None:
        return 'sin huella previa'
    if not verificar:
        return 'no comprobada'
    try:
        _, huella = manifiesto(datos, rutas)
    except OSError:
        return 'archivo ilegible o desaparecido'
    return 'coincide' if huella == evento.huella else 'ha cambiado'


def cobertura(config, verificar_huellas=False):
    """Compara el intervalo configurado con archivos y datos del catálogo en solo lectura."""
    fechas = dias(config)
    datos = config['datos']
    ausencias = ausencias_origen(datos)
    rutas_aemet = archivos_aemet(datos)
    observados, declarados, ilegibles = inventario_aemet(datos, rutas_aemet)
    hay_catalogo = (config['lake'] / 'catalogo.ducklake').is_file()
    filas = []
    with (closing(conectar(config, solo_lectura=True)) if hay_catalogo else nullcontext()) as con:
        hay_auditoria = con is not None and existe(con, 'control', 'cargas_bronze')
        hay_generacion = hay_auditoria and con.execute("""
            SELECT EXISTS (FROM information_schema.columns WHERE table_catalog = 'lake'
            AND table_schema = 'control' AND table_name = 'cargas_bronze'
            AND column_name = 'generacion_destino')""").fetchone()[0]
        for tabla in (*DIARIAS, 'observaciones_aemet'):
            fisicos, ultimos, exitos = {}, {}, {}
            hay_tabla = con is not None and existe(con, 'bronze', tabla)
            calidad = tabla == 'distritos_descartados'
            generacion = generacion_calidad(con) if hay_tabla and calidad else None
            diario = tabla in DIARIAS
            if hay_tabla:
                formato = '%Y%m%d' if tabla in DIARIAS else '%Y-%m-%d'
                valores = con.execute(f'SELECT fecha, count(*) FROM bronze.{tabla} '
                                      'WHERE fecha BETWEEN ? AND ? GROUP BY fecha',
                                      [fechas[0].strftime(formato), fechas[-1].strftime(formato)]).fetchall()
                fisicos = {date.fromisoformat(fecha): cantidad for fecha, cantidad in valores}
            eventos = eventos_bronze(con, tabla, generacion=hay_generacion) if hay_auditoria else []
            if diario:
                for evento in eventos:
                    dia = date.fromisoformat(evento.lote)
                    ultimos.setdefault(dia, evento.estado)
                    if evento.estado == 'cargado':
                        exitos.setdefault(dia, evento)
            else:
                exito_aemet = next((evento for evento in eventos if evento.estado == 'cargado'), None)
                estado_aemet = None
                if exito_aemet:
                    estado_aemet = vigencia_lote(exito_aemet, filas_lote(con, tabla, None) if hay_tabla else None)
                huella_aemet = comparar_huella(datos, rutas_aemet, exito_aemet, verificar_huellas)
                for evento in eventos:
                    if evento.estado in ('fallido', 'bloqueado'):
                        intervalos = [intervalo_aemet(a['ruta']) for a in json.loads(evento.archivos)]
                        cubiertos = [dia for dia in fechas if not intervalos or any(a <= dia <= b for a, b in intervalos)]
                    else:
                        cubiertos = [dia for dia in fechas if evento.inicio and evento.inicio <= dia <= evento.fin]
                    for dia in cubiertos:
                        ultimos.setdefault(dia, evento.estado)
            for dia in fechas:
                vigente = None
                if diario:
                    rutas = [ruta for ruta in rutas_diarias(datos, tabla, dia) if (datos / ruta).is_file()]
                    local = ', '.join(rutas) or 'ausente'
                    exito = exitos.get(dia)
                    comparacion = comparar_huella(datos, rutas, exito, verificar_huellas)
                    if exito:
                        vigente = vigencia_lote(exito, fisicos.get(dia, 0) if hay_tabla else None,
                                               generacion, calidad=calidad)
                else:
                    local = 'con observaciones' if dia in observados else 'ausente'
                    if dia in ilegibles:
                        local = 'JSON ilegible o con fechas inválidas'
                    elif dia in declarados and dia not in observados:
                        local = 'intervalo declarado sin observaciones'
                    comparacion = huella_aemet if local != 'ausente' else 'sin archivo local'
                    if exito_aemet and exito_aemet.inicio and exito_aemet.inicio <= dia <= exito_aemet.fin:
                        if dia in fisicos or estado_aemet != 'cargado':
                            vigente = estado_aemet
                evidencia = ausencias.get((tabla, dia))
                origen = f'ausencia confirmada ({evidencia})' if evidencia else 'sin confirmar'
                if vigente is None:
                    if dia in fisicos:
                        vigente = 'cargado sin huella'
                    elif ultimos.get(dia) in ('fallido', 'bloqueado'):
                        vigente = 'sin carga vigente'
                    else:
                        vigente = 'pendiente' if local != 'ausente' else 'sin archivo local'
                filas.append((tabla, dia, local, vigente, ultimos.get(dia, '—'), origen, comparacion))
    print('Fuente | Fecha | Archivo local | Carga vigente | Último intento | Ausencia en origen | Huella local')
    for fila in filas:
        print(' | '.join(map(str, fila)))
    return filas


# ---------------------------------------------------------------------------------------------
# silver
# ---------------------------------------------------------------------------------------------
def silver(config):
    fechas = dias(config)
    if fechas[0].year != 2023 or fechas[-1].year != 2023:
        raise ValueError('Silver solo admite intervalos de 2023 (población, renta y calendario de referencia)')
    with escritor_bronze(config) as con:
        comprobar_dias_bronze(con, fechas)
        with transaccion(con):
            con.execute('CREATE SCHEMA IF NOT EXISTS silver')
            con.execute('CREATE TABLE IF NOT EXISTS control.descartes '
                        '(tabla VARCHAR, motivo VARCHAR, dia DATE, filas BIGINT, cantidad DOUBLE)')
            con.execute("COMMENT ON TABLE control.descartes IS 'Descartes Silver, su motivo, filas y cantidad'")
            dimension_previa(con)
            for fichero in ('01_silver_distritos.sql', '02_secciones.sql', '03_silver_demografia.sql',
                            '04_silver_economia.sql', '06_silver_festivos.sql'):
                con.execute(leer_sql(f'silver/{fichero}', anio=2023))
            con.execute(leer_sql('silver/05_silver_meteorologia.sql',
                                 fechas=', '.join(f"DATE '{dia}'" for dia in fechas)))
        for dia in fechas:
            variables = dict(dia=dia.isoformat(), dia_mitma=f'{dia:%Y%m%d}')
            with transaccion(con):
                con.execute(leer_sql('silver/07_silver_viajes.sql', **variables))
            print('silver', dia, 'confirmado')


def dimension_previa(con):
    if existe(con, 'silver', 'silver_distritos'):
        con.execute('CREATE TEMP TABLE distritos_previos AS SELECT distrito_id, codigo_distrito_mitma, '
                    'codigo_municipio_mitma, codigo_gau_mitma, codigo_provincia FROM silver.silver_distritos')
    else:
        tablas = ('silver_viajes', 'silver_demografia', 'silver_economia', 'silver_meteorologia',
                  'silver_festivos', 'silver_calendario')
        if any(existe(con, 'silver', tabla) for tabla in tablas):
            raise ValueError('Silver tiene hechos sin dimensión de distritos. Restaura la dimensión antes de continuar')
        con.execute('CREATE TEMP TABLE distritos_previos (distrito_id INT, codigo_distrito_mitma VARCHAR, '
                    'codigo_municipio_mitma VARCHAR, codigo_gau_mitma VARCHAR, codigo_provincia INT)')


def comprobar_dias_bronze(con, fechas):
    """Comprueba que hay viajes para cada día antes de modificar Silver."""
    viajes = {date.fromisoformat(fila[0]) for fila in con.execute(
        'SELECT DISTINCT fecha FROM bronze.viajes_distritos WHERE fecha BETWEEN ? AND ?',
        [f'{fechas[0]:%Y%m%d}', f'{fechas[-1]:%Y%m%d}']).fetchall()}
    faltan = sorted(set(fechas) - viajes)
    if faltan:
        raise ValueError('Silver bloqueado. Viajes Bronze ausentes: ' + ', '.join(map(str, faltan)))
    observados = {fila[0] for fila in con.execute(
        'SELECT DISTINCT fecha::DATE FROM bronze.observaciones_aemet').fetchall()}
    faltan = sorted(set(fechas) - observados)
    if faltan:
        print('Aviso: días sin observaciones AEMET: ' + ', '.join(map(str, faltan)))


# ---------------------------------------------------------------------------------------------
# gold
# ---------------------------------------------------------------------------------------------
def gold(config):
    """Ejecuta sql/gold/*.sql en orden de nombre (01_, 02_...). Cada fichero es una tabla."""
    with escritor_bronze(config) as con:
        con.execute('CREATE SCHEMA IF NOT EXISTS gold')
        for fichero in sorted((RAIZ / 'sql/gold').glob('*.sql')):
            ejecutar(con, f'gold/{fichero.name}')
            print('gold', fichero.name)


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
    parser.add_argument('paso', choices=['descargar', 'bronze', 'cobertura', 'silver', 'gold', 'comprobar', 'ui'])
    parser.add_argument('--config', type=Path, default=CONFIG)
    parser.add_argument('--fuente', choices=[*REFERENCIAS, *DIARIAS], help='bronze: carga solo la tabla elegida')
    parser.add_argument('--recargar', action='store_true',
                        help='bronze: reprocesa los lotes seleccionados, incluidos los modificados o sin huella')
    parser.add_argument('--verificar-huellas', action='store_true', help='cobertura: compara SHA-256 con la última carga')
    parser.add_argument('--solo', choices=['comunes', 'viajes'],
                        help='descargar: solo los ficheros comunes o solo los viajes de cada día')
    argumentos = parser.parse_args()
    config = leer_config(argumentos.config)
    if argumentos.solo and argumentos.paso != 'descargar':
        parser.error('--solo se usa con descargar')
    if argumentos.verificar_huellas and argumentos.paso != 'cobertura':
        parser.error('--verificar-huellas se usa con cobertura')
    if argumentos.paso == 'bronze':
        bronze(config, argumentos.recargar, argumentos.fuente)
    else:
        if argumentos.fuente or argumentos.recargar:
            parser.error('--fuente y --recargar se usan con bronze')
        if argumentos.paso == 'cobertura':
            cobertura(config, argumentos.verificar_huellas)
        elif argumentos.paso == 'descargar':
            descargar(config, argumentos.solo)
        else:
            {'silver': silver, 'gold': gold,
             'comprobar': comprobar, 'ui': ui}[argumentos.paso](config)
