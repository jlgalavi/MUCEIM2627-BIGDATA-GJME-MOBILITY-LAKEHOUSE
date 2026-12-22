"""Examen: responde a un polígono (WKT, longitud latitud) y un periodo.

    python scripts/poligono.py "POLYGON((-4.6 36.6, -4.3 36.6, -4.3 36.8, -4.6 36.8, -4.6 36.6))" 2023-03-09 2023-03-15

Entran los distritos que tocan el polígono, enteros. Solo lee el lake.

Lee el lake de config/lake.toml. Para leer otro, por ejemplo el que carga Airflow:

    python scripts/poligono.py --lake data/lakehouse_airflow "POLYGON(...)" 2023-03-09 2023-03-15
"""
import argparse
from contextlib import closing
from datetime import timedelta
import time

import lake

# Distritos que tocan el polígono. El contorno viene de Gold, ya en longitud y latitud.
ZONAS = '''
CREATE TEMP TABLE zonas AS
SELECT distrito_id, nombre_distrito, nombre_municipio_mitma, poblacion, renta_neta_media_persona_eur
FROM gold.gold_zonas
WHERE geojson IS NOT NULL
  AND ST_Intersects(ST_GeomFromGeoJSON(geojson), ST_GeomFromText(?))'''

# Viajes del periodo que empiezan o acaban en esas zonas.
VIAJES = '''
CREATE TEMP TABLE viajes AS
SELECT v.fecha_hora, v.distrito_origen_id, v.distrito_destino_id, v.num_viajes,
       CASE WHEN o.distrito_id IS NULL THEN 'entra'
            WHEN d.distrito_id IS NULL THEN 'sale'
            ELSE 'dentro' END AS sentido
FROM silver.silver_viajes v
LEFT JOIN zonas o ON o.distrito_id = v.distrito_origen_id
LEFT JOIN zonas d ON d.distrito_id = v.distrito_destino_id
WHERE v.fecha_hora >= ?::DATE AND v.fecha_hora < ?::DATE + 1
  AND (o.distrito_id IS NOT NULL OR d.distrito_id IS NOT NULL)'''

PREGUNTAS = {
    'Zona elegida': '''
        SELECT count(*) AS distritos, sum(poblacion)::BIGINT AS poblacion,
               median(renta_neta_media_persona_eur)::INT AS renta_mediana_eur FROM zonas''',
    'Viajes por día y sentido': '''
        PIVOT (SELECT fecha_hora::DATE AS fecha, sentido, num_viajes FROM viajes)
        ON sentido IN ('dentro', 'entra', 'sale') USING sum(num_viajes)::BIGINT ORDER BY fecha''',
    'Viajes por hora: mediana y cuartiles entre días': '''
        SELECT hora, quantile_cont(viajes, 0.25)::BIGINT AS p25, median(viajes)::BIGINT AS mediana,
               quantile_cont(viajes, 0.75)::BIGINT AS p75
        FROM (SELECT fecha_hora::DATE AS fecha, hour(fecha_hora) AS hora, sum(num_viajes) AS viajes
              FROM viajes GROUP BY ALL)
        GROUP BY hora ORDER BY hora''',
    'Con qué distritos de fuera se mueve más': '''
        SELECT s.nombre_distrito AS distrito, s.nombre_municipio_mitma AS municipio,
               sum(v.num_viajes)::BIGINT AS viajes
        FROM viajes v
        JOIN silver.silver_distritos s
          ON s.distrito_id = CASE WHEN v.sentido = 'sale' THEN v.distrito_destino_id ELSE v.distrito_origen_id END
        WHERE v.sentido <> 'dentro'
        GROUP BY ALL ORDER BY viajes DESC LIMIT 10''',
    'Dónde falta transporte (modelo, calculado con todos los días cargados)': '''
        SELECT z.nombre_distrito AS distrito, g.tipo_dia, round(g.indice_servicio, 2) AS indice_servicio,
               g.puesto_peor_servido_poblacion AS puesto_en_espana
        FROM gold.gold_desajuste_distritos g JOIN zonas z USING (distrito_id)
        WHERE g.tipo_dia = 'laborable' AND NOT g.atipico ORDER BY g.indice_servicio LIMIT 10''',
}


def dias_sin_cargar(con, inicio, fin):
    """Días del periodo que no tienen viajes en el lake, en tramos: '2023-03-16 a 2023-03-20'."""
    cargados = {fila[0] for fila in con.execute(
        'SELECT DISTINCT fecha_hora::DATE FROM silver.silver_viajes '
        'WHERE fecha_hora >= ?::DATE AND fecha_hora < ?::DATE + 1', [inicio, fin]).fetchall()}
    faltan = [dia for dia in lake.dias({'inicio': inicio, 'fin': fin}) if dia not in cargados]
    tramos = []
    for dia in faltan:
        if tramos and dia - tramos[-1][1] == timedelta(days=1):
            tramos[-1][1] = dia
        else:
            tramos.append([dia, dia])
    textos = [str(a) if a == b else f'{a} a {b}' for a, b in tramos]
    return len(faltan), ', '.join(textos[:5]) + (f' y {len(textos) - 5} tramos más' if len(textos) > 5 else '')


def main(wkt, inicio, fin, carpeta=None):
    comienzo = time.perf_counter()
    config = lake.leer_config()
    if carpeta:
        config['lake'] = (lake.RAIZ / carpeta).resolve()
    print('Lake:', config['lake'])
    if not (config['lake'] / 'catalogo.ducklake').is_file():
        raise SystemExit('En esa carpeta no hay ningún lake (falta catalogo.ducklake). Revisa --lake o carga los datos.')
    with closing(lake.conectar(config, solo_lectura=True)) as con:
        # Las tablas temporales viven en memoria, no en el lake.
        con.execute(ZONAS, [wkt])
        if not con.execute('SELECT count(*) FROM zonas').fetchall()[0][0]:
            raise SystemExit('El polígono no toca ningún distrito. Revisa que sea longitud latitud.')
        cuantos, cuales = dias_sin_cargar(con, inicio, fin)
        if cuantos:
            print(f'AVISO: {cuantos} días del periodo no están cargados y no se cuentan: {cuales}')
        con.execute(VIAJES, [inicio, fin])
        if not con.execute('SELECT count(*) FROM viajes').fetchall()[0][0]:
            raise SystemExit(f'No hay viajes cargados entre {inicio} y {fin}.')
        for titulo, sql in PREGUNTAS.items():
            print(f'\n{titulo}')
            con.sql(sql).show(max_rows=60)
    print(f'Tiempo total: {time.perf_counter() - comienzo:.1f} s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('wkt', help='polígono en WKT, longitud latitud')
    parser.add_argument('inicio', help='primer día, AAAA-MM-DD')
    parser.add_argument('fin', help='último día, AAAA-MM-DD')
    parser.add_argument('--lake', help='carpeta del lake, relativa a la del proyecto (por defecto, la de config/lake.toml)')
    argumentos = parser.parse_args()
    main(argumentos.wkt, argumentos.inicio, argumentos.fin, argumentos.lake)
