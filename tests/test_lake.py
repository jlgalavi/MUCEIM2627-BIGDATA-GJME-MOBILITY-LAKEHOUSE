"""Prueba de punta a punta con datos inventados y diminutos.

Se crea una carpeta de datos con el mismo formato que los originales (pero con 3 distritos),
se ejecutan bronze, silver y comprobar, y se miran los resultados a mano.

    python -m unittest discover tests
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import date
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import lake  # noqa: E402
import calendario_2023 as boe  # noqa: E402


def cuadrado(x, y, lado=1000):
    """Polígono cuadrado en metros (UTM 30N), como los de MITMA."""
    return f'POLYGON (({x} {y}, {x + lado} {y}, {x + lado} {y + lado}, {x} {y + lado}, {x} {y}))'


def escribir(ruta, texto, encoding='utf-8'):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding=encoding)


VIAJES_9_MARZO = '''fecha|periodo|origen|destino|edad|viajes
20230309|08|01001|01002|0-25|2.5
20230309|08|01001|01002|NA|1.25
20230309|09|01002|FR101|NA|4
20230309|09|externo|01001|NA|3
'''


class LakeTest(unittest.TestCase):
    """Distritos de prueba: 01001 y 01002 (Álava), FR101 (Francia) y 31901_AM (zona comunal)."""

    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        raiz = Path(self.carpeta.name)
        datos = raiz / 'DATA'
        self.datos = datos
        self.config = {'inicio': '2023-03-09', 'fin': '2023-03-09', 'datos': datos,
                       'lake': raiz / 'lakehouse', 'memoria': '1GB'}

        # MITMA: polígonos (shapefile), nombres y relación con el INE.
        zonas = datos / 'mitma/zonificacion'
        zonas.mkdir(parents=True)
        duckdb.execute('LOAD spatial')
        duckdb.execute(f'''COPY (SELECT ID, ST_GeomFromText(wkt) AS geom FROM (VALUES
                ('01001', '{cuadrado(500000, 4700000)}'),
                ('01002', '{cuadrado(501000, 4700000)}'),
                ('FR101', '{cuadrado(500000, 4705000, 2000)}'),
                ('31901_AM', '{cuadrado(509000, 4700000)}')) t(ID, wkt))
            TO '{zonas}/zonificacion_distritos.shp' (FORMAT GDAL, DRIVER 'ESRI Shapefile')''')
        escribir(zonas / 'nombres_distritos.csv', 'ID|name\n01001|Alegría-Dulantzi \n01002|Amurrio\n')
        escribir(datos / lake.ARCHIVOS_NOMBRES['municipio'], '|ID|name\n0|01001|Municipio de Álava\n1|01002|Otro municipio\n')
        escribir(datos / lake.ARCHIVOS_NOMBRES['gau'], 'ID|name\n01001|Área de Álava\nGAU 1|Área compartida\n')
        escribir(zonas / 'relacion_ine_zonificacionMitma.csv',
                 'seccion_ine|distrito_ine|municipio_ine|distrito_mitma|municipio_mitma|gau_mitma\n'
                 '0100101001|0100101|01001|01001|01001|GAU 1\n'
                 '0100201001|0100201|01002|01002|01002|GAU 1\n'
                 'NA|NA|NA|31901_AM|31901_AM|31901_AM\n')

        # INE: la sección 0100301001 no está en la relación, así que se descarta (500 personas).
        # Total Nacional = 1200 + 800 + 500. El INE usa '.' para los miles y empieza con BOM.
        poblacion = ['Total Nacional;Provincias;Municipios;Secciones;Sexo;Nacionalidad;Periodo;Total',
                     'Total Nacional;;;;Total;Total;2023;2.500']
        for seccion, total, mujeres, extranjeros in (('0100101001', '1.200', '600', '100'),
                                                     ('0100201001', '800', '400', '50'),
                                                     ('0100301001', '500', '250', '0')):
            poblacion += [f'Total Nacional;01 Araba;x;{seccion} x;Total;Total;2023;{total}',
                          f'Total Nacional;01 Araba;x;{seccion} x;Mujeres;Total;2023;{mujeres}',
                          f'Total Nacional;01 Araba;x;{seccion} x;Total;Extranjera;2023;{extranjeros}',
                          f'Total Nacional;01 Araba;x;{seccion} x;Total;Total;2022;9.999']
        escribir(datos / 'ine/65032.csv', '﻿' + '\n'.join(poblacion) + '\n')
        # Renta: 01001 tiene dato de sección; 01002 no ('..') y lo saca de su distrito INE.
        escribir(datos / 'ine/30824.csv', '﻿' + '\n'.join([
            'Municipios;Distritos;Secciones;Indicadores de renta media;Periodo;Total',
            '01001 x;0100101 x;0100101001 x;Renta neta media por persona;2023;15.000',
            '01002 x;0100201 x;0100201001 x;Renta neta media por persona;2023;..',
            '01002 x;0100201 x;;Renta neta media por persona;2023;12.000']) + '\n')

        # Anexo sintético con San José en domingo, sin usar el CSV legado como fuente Bronze.
        calendario = datos / 'calendario'
        calendario.mkdir()
        cabecera = ''.join(f'<th axis="comunidad" id="header{region}">{region}</th>' for region in boe.PROVINCIAS)
        marcas = ''.join(f'<td headers="headerMarzo header1903 header{region}">***</td>'
                         for region in boe.PROVINCIAS)
        html = (f'{boe.BOE}<table>{cabecera}<td id="headerMarzo" axis="mes">MARZO</td>'
                f'<td axis="fecha" id="header1903">19 San José</td>{marcas}</table>')
        boe.generar(html.encode(), calendario / 'boe_2023')

        # AEMET, en latin-1 como el original. La estación CERCA está al lado de los distritos
        # (3°W, 42,45°N) pero no midió la lluvia; LEJOS está a unos 100 km.
        escribir(datos / 'aemet/inventario_estaciones.json', json.dumps([
            {'indicativo': 'CERCA', 'nombre': 'ÁLAVA', 'latitud': '422700N', 'longitud': '030000W'},
            {'indicativo': 'LEJOS', 'nombre': 'LEJOS', 'latitud': '432700N', 'longitud': '030000W'},
        ], ensure_ascii=False), encoding='latin-1')
        escribir(datos / 'aemet/observaciones_diarias_20230309_20230309.json', json.dumps([
            {'fecha': '2023-03-09', 'indicativo': 'CERCA', 'tmed': '12,5'},
            {'fecha': '2023-03-09', 'indicativo': 'LEJOS', 'tmed': '8,0', 'prec': 'Ip'},
        ]), encoding='latin-1')

        self.escribir_viajes(VIAJES_9_MARZO)

    def tearDown(self):
        self.carpeta.cleanup()

    def escribir_viajes(self, texto, dia='20230309'):
        ruta = self.datos / f'mitma/viajes/{dia}_Viajes_distritos.csv.gz'
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(gzip.compress(texto.encode()))

    def ejecutar(self, *pasos, recargar=False):
        with redirect_stdout(io.StringIO()):
            for paso in pasos:
                if paso == 'bronze':
                    lake.bronze(self.config, recargar)
                else:
                    getattr(lake, paso)(self.config)

    def consulta(self, sql):
        con = lake.conectar(self.config, solo_lectura=True)
        filas = con.execute(sql).fetchall()
        con.close()
        return filas

    def test_bronze_silver_y_reglas(self):
        self.ejecutar('bronze', 'silver', 'comprobar')

        self.assertEqual(self.consulta('''
            SELECT distrito_id, codigo_distrito_mitma, nombre_distrito, codigo_provincia, superficie_km2
            FROM silver.silver_distritos ORDER BY distrito_id'''), [
            (1, '01001', 'Alegría-Dulantzi', 1, 1.0),
            (2, '01002', 'Amurrio', 1, 1.0),
            (3, 'FR101', 'FR101', 0, 4.0),  # zona extranjera: su código como nombre; la comunal no entra
        ])
        self.assertEqual(self.consulta('SELECT codigo_distrito_mitma, nombre_municipio_mitma, nombre_gau_mitma '
                                       'FROM silver.silver_distritos ORDER BY distrito_id'), [
            ('01001', 'Municipio de Álava', 'Área compartida'),
            ('01002', 'Otro municipio', 'Área compartida'),
            ('FR101', 'FR101', 'FR101'),
        ])
        self.assertEqual(self.consulta('SELECT * FROM silver.silver_demografia ORDER BY 1'),
                         [(1, 2023, 1200, 600, 100), (2, 2023, 800, 400, 50)])
        self.assertEqual(self.consulta('SELECT * FROM silver.silver_economia ORDER BY 1'),
                         [(1, 2023, 15000.0, 'secciones'), (2, 2023, 12000.0, 'distrito INE')])
        # Temperatura de la estación más cercana; lluvia de la más cercana que la midió ('Ip' = 0).
        self.assertEqual(self.consulta('SELECT * FROM silver.silver_meteorologia ORDER BY distrito_id'),
                         [(1, date(2023, 3, 9), 12.5, 0.0), (2, date(2023, 3, 9), 12.5, 0.0)])
        self.assertEqual(self.consulta('SELECT * FROM silver.silver_festivos ORDER BY distrito_id'),
                         [(1, date(2023, 3, 19), 'autonomico'), (2, date(2023, 3, 19), 'autonomico')])
        self.assertEqual(len(self.consulta("SELECT table_name FROM information_schema.tables WHERE table_schema='silver'")), 6)
        self.assertEqual(self.consulta("SELECT requiere_territorio FROM bronze.calendario_festivos "
                                       "WHERE codigo_provincia = '38' AND fecha_id = '20230202'"), [(True,)])
        # Los perfiles se suman (2,5 + 1,25) y 'externo' se descarta.
        self.assertEqual(self.consulta('SELECT hour(fecha_hora), distrito_origen_id, distrito_destino_id, '
                                       'num_viajes FROM silver.silver_viajes ORDER BY 1'),
                         [(8, 1, 2, 3.75), (9, 2, 3, 4.0)])
        self.assertEqual(self.consulta('SELECT tabla, filas, cantidad FROM control.descartes '
                                       "WHERE tabla IN ('silver_demografia', 'silver_viajes', 'silver_distritos') "
                                       'ORDER BY 1'),
                         [('silver_demografia', 1, 500.0), ('silver_distritos', 1, 0.0),
                          ('silver_viajes', 1, 3.0)])

    def test_gold_distancias(self):
        # Centroides: 01001 (500500, 4700500), 01002 (501500, 4700500), FR101 (501000, 4706000).
        self.ejecutar('bronze', 'silver', 'gold')
        filas = self.consulta('SELECT distrito_origen_id, distrito_destino_id, round(distancia_m, 2) '
                              'FROM gold.gold_distancias ORDER BY 1, 2')
        lejos = round((500 ** 2 + 5500 ** 2) ** 0.5, 2)  # 5522.68 m
        # Las dos direcciones, con la misma distancia, y sin la pareja de un distrito consigo mismo.
        self.assertEqual(filas, [(1, 2, 1000.0), (1, 3, lejos), (2, 1, 1000.0),
                                 (2, 3, lejos), (3, 1, lejos), (3, 2, lejos)])

    def test_gold_pregunta_2(self):
        # 9 de marzo de 2023 = jueves: solo hay días laborables.
        # Pares con población y renta: 1->2 y 2->1 (FR101 no tiene). Distancia 1 km, banda 0-2 km.
        self.ejecutar('bronze', 'silver', 'gold')
        # Demanda real: 1->2 con 3,75 viajes en un día laborable; 2->FR101 con 4.
        self.assertEqual(self.consulta('SELECT distrito_origen_id, distrito_destino_id, tipo_dia, '
                                       'viajes_dia_medio, dias_del_tipo FROM gold.gold_demanda_real ORDER BY 1'),
                         [(1, 2, 'laborable', 3.75, 1), (2, 3, 'laborable', 4.0, 1)])
        # k = mediana de real / (P1 · renta total 2 / 1²) con el único par que tiene viajes,
        # así que el modelo reproduce 1->2 exacto; 2->1 se estima con el mismo k.
        p1, p2 = 1200, 800
        renta_1, renta_2 = p1 * 15000 / 1e6, p2 * 12000 / 1e6
        k = 3.75 / (p1 * renta_2)
        filas = self.consulta('SELECT distrito_origen_id, distrito_destino_id, banda_distancia, viajes_reales, '
                              'round(viajes_estimados, 6) FROM gold.gold_gravedad ORDER BY 1')
        self.assertEqual(filas, [(1, 2, '01: 0-2 km', 3.75, 3.75),
                                 (2, 1, '01: 0-2 km', 0.0, round(k * p2 * renta_1, 6))])
        # Desajuste: una fila por distrito con masa, ninguno atípico y todos en el ranking.
        self.assertEqual(self.consulta('SELECT distrito_id, atipico, puesto_peor_servido_poblacion IS NOT NULL '
                                       'FROM gold.gold_desajuste_distritos ORDER BY 1'),
                         [(1, False, True), (2, False, True)])
        # Cada uno se compara con el otro: 3,75 viajes entre su población.
        self.assertEqual(self.consulta('SELECT distrito_id, viajes_reales, round(viajes_estimados, 6), '
                                       'round(indice_servicio, 6) FROM gold.gold_desajuste_distritos ORDER BY 1'),
                         [(1, 3.75, round(3.75 / p2 * p1, 6), round(p2 / p1, 6)),
                          (2, 3.75, round(3.75 / p1 * p2, 6), round(p1 / p2, 6))])

    def test_dias_sin_muestra_no_cuentan_como_cero(self):
        # El viernes 10 el distrito 1 no tiene ningún viaje: ese día no tiene muestra.
        self.config['fin'] = '2023-03-10'
        self.escribir_viajes(VIAJES_9_MARZO + '20230309|10|01002|01001|NA|2\n20230309|10|01002|01002|NA|6\n')
        self.escribir_viajes('fecha|periodo|origen|destino|edad|viajes\n20230310|09|01002|FR101|NA|4\n', '20230310')
        self.ejecutar('bronze', 'silver', 'gold')
        self.assertEqual(self.consulta('SELECT distrito_origen_id, distrito_destino_id, viajes_dia_medio, '
                                       'dias_con_viajes, dias_del_tipo FROM gold.gold_demanda_real ORDER BY 1, 2'),
                         [(1, 2, 3.75, 1, 1),   # falta el origen el viernes: divide entre 1
                          (2, 1, 2.0, 1, 1),    # falta el destino
                          (2, 2, 3.0, 1, 2),    # hay muestra los dos días: el viernes es un 0
                          (2, 3, 4.0, 2, 2)])

    def test_consultas_guardadas_funcionan(self):
        # Las consultas de sql/consultas, tal como las ejecuta la web.
        self.ejecutar('bronze', 'silver')
        import web
        mesa = web.Workbench(self.config)
        try:
            resultados = {q['file']: mesa.query(q['sql'], 1000) for q in mesa.saved_queries()['queries']}
            # Tablas con su descripción (COMMENT ON de cada .sql).
            descripciones = {t['name']: t['comment'] for t in mesa.tables()['tables']}
        finally:
            mesa.close()
        self.assertEqual(sum(fila[2] for fila in resultados['01_reglas_silver.sql']['rows']), 0)
        self.assertEqual(resultados['03_poblacion_cuadra.sql']['rows'], [[2000, 500.0, 2500, True]])
        self.assertTrue(all(descripciones.values()), descripciones)

    def test_recargar_no_duplica(self):
        self.ejecutar('bronze', 'silver')
        with lake.escritor_bronze(self.config) as con:
            con.execute('CREATE TABLE silver.silver_calendario (fecha DATE)')
            con.execute('ALTER TABLE silver.silver_meteorologia ADD COLUMN estacion_temperatura VARCHAR')
        self.ejecutar('bronze', 'silver', recargar=True)
        self.assertEqual(self.consulta("SELECT count(*) FROM information_schema.tables "
                                       "WHERE table_schema = 'silver' AND table_name = 'silver_calendario'"), [(0,)])
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.viajes_distritos'), [(4,)])
        self.assertEqual(self.consulta('SELECT count(*), sum(num_viajes) FROM silver.silver_viajes'), [(2, 7.75)])
        self.assertEqual(self.consulta('SELECT count(*) FROM control.descartes'), [(7,)])

    def test_zona_desconocida_para_la_carga(self):
        self.ejecutar('bronze', 'silver')
        self.escribir_viajes(VIAJES_9_MARZO + '20230309|10|01001|99999|NA|5\n')
        self.ejecutar('bronze', recargar=True)
        with self.assertRaisesRegex(duckdb.Error, 'zonas que no están en silver_distritos'):
            self.ejecutar('silver')
        # El día no se ha tocado: la transacción se deshace entera.
        self.assertEqual(self.consulta('SELECT sum(num_viajes) FROM silver.silver_viajes'), [(7.75,)])
        self.escribir_viajes(VIAJES_9_MARZO)
        self.ejecutar('bronze', 'silver', recargar=True)

    def test_silver_solo_lee_el_lake_y_bloquea_dia_ausente(self):
        self.ejecutar('bronze', 'silver')
        config = {**self.config, 'datos': self.datos / 'inexistente', 'fin': '2023-03-10'}
        with self.assertRaisesRegex(ValueError, 'ausentes.*2023-03-10'):
            lake.silver(config)
        self.assertEqual(self.consulta('SELECT sum(num_viajes) FROM silver.silver_viajes'), [(7.75,)])
        lake.silver({**config, 'fin': self.config['fin']})
        with self.assertRaisesRegex(ValueError, 'solo admite intervalos de 2023'):
            lake.silver({**config, 'fin': '2024-01-01'})
        for ruta in (lake.RAIZ / 'sql/silver').glob('*.sql'):
            self.assertNotRegex(ruta.read_text(encoding='utf-8').lower(), r'\b(read_\w+|st_read|glob)\s*\(')

    def test_identificadores_estables_geometria_y_bloqueo_de_cambio(self):
        self.ejecutar('bronze', 'silver')
        with lake.escritor_bronze(self.config) as con:
            con.execute("""INSERT INTO bronze.zonificacion_distritos VALUES
                ('00001', 'POLYGON ((499000 4700000,500000 4701000,499000 4701000,500000 4700000,499000 4700000))')""")
            con.execute("UPDATE control.cargas_bronze SET filas = filas + 1 WHERE destino = 'bronze.zonificacion_distritos'")
        self.ejecutar('silver')
        self.assertEqual(self.consulta('SELECT distrito_id, tipo_zona FROM silver.silver_distritos ORDER BY distrito_id'),
                         [(1, 'relacion_ine'), (2, 'relacion_ine'), (3, 'extranjero'), (4, 'sin_relacion')])
        self.assertEqual(self.consulta("SELECT superficie_km2 > 0, centroide IS NOT NULL "
                                       "FROM silver.silver_distritos WHERE codigo_distrito_mitma = '00001'"),
                         [(True, True)])
        with lake.escritor_bronze(self.config) as con:
            con.execute("UPDATE bronze.relacion_ine_mitma SET gau_mitma = 'Otra GAU' WHERE distrito_mitma = '01001'")
        with self.assertRaisesRegex(duckdb.Error, 'cambia o elimina distritos'):
            self.ejecutar('silver')
        self.assertEqual(self.consulta('SELECT sum(num_viajes) FROM silver.silver_viajes'), [(7.75,)])

    def test_carga_parcial_conserva_dias_previos(self):
        ruta = self.datos / 'validacion/calidad/20230309_distritos_descartados.csv'
        escribir(ruta, 'fecha|zona\n20230309|01001\n20230309|31901_AM\n20230309|DESCONOCIDO\n')
        self.ejecutar('bronze', 'silver')
        self.escribir_viajes(VIAJES_9_MARZO.replace('20230309', '20230310'), '20230310')
        escribir(ruta.with_name('20230310_distritos_descartados.csv'), 'fecha|zona\n')
        self.config.update(inicio='2023-03-10', fin='2023-03-10')
        self.ejecutar('bronze', 'silver')
        self.assertEqual(self.consulta("SELECT fecha_hora::DATE, sum(num_viajes) FROM silver.silver_viajes GROUP BY 1 ORDER BY 1"),
                         [(date(2023, 3, 9), 7.75), (date(2023, 3, 10), 7.75)])
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.distritos_descartados'), [(3,)])
        self.assertEqual(self.consulta("SELECT sum(cantidad) FROM control.descartes WHERE tabla = 'silver_viajes'"), [(6.0,)])

    def test_fichero_con_otra_fecha_no_entra_en_bronze(self):
        self.escribir_viajes(VIAJES_9_MARZO + '20230310|00|01001|01002|NA|1\n')
        with self.assertRaisesRegex(duckdb.Error, 'trae filas de otras fechas'):
            self.ejecutar('bronze')

    def test_trazabilidad_recarga_y_recuperacion(self):
        self.ejecutar('bronze', 'bronze')
        auditoria = """SELECT cambio, estado, filas FROM control.cargas_bronze
                       WHERE destino = 'bronze.viajes_distritos' ORDER BY registrado_en"""
        self.assertEqual(self.consulta(auditoria), [('nuevo', 'cargado', 4), ('identico', 'omitido', None)])
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.viajes_distritos'), [(4,)])
        corregido = VIAJES_9_MARZO + '20230309|10|01001|01002|NA|1\n'
        self.escribir_viajes(corregido)
        with self.assertRaisesRegex(lake.RecargaRequerida, 'SHA-256'):
            self.ejecutar('bronze')
        self.assertEqual(self.consulta(auditoria)[-1], ('modificado', 'bloqueado', None))
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.viajes_distritos'), [(4,)])

        # Falta edad en la nueva versión. El control de esquema ocurre tras el INSERT.
        sin_edad = '\n'.join('|'.join(linea.split('|')[:-2] + linea.split('|')[-1:])
                             for linea in corregido.splitlines()) + '\n'
        self.escribir_viajes(sin_edad)
        with self.assertRaisesRegex(ValueError, 'esquema esperado'):
            self.ejecutar('bronze', recargar=True)
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.viajes_distritos'), [(4,)])
        self.assertEqual(self.consulta(auditoria)[-1], ('modificado', 'fallido', None))
        self.escribir_viajes(corregido)
        self.ejecutar('bronze', recargar=True)
        self.assertEqual(self.consulta(auditoria)[-1], ('modificado', 'cargado', 5))

    def test_ampliacion_y_cobertura(self):
        self.config['fin'] = '2023-03-12'
        self.escribir_viajes(VIAJES_9_MARZO.replace('20230309', '20230310'), '20230310')
        self.escribir_viajes(VIAJES_9_MARZO, '20230312')
        escribir(self.datos / 'validacion/ausencias_origen.csv',
                 'tabla;fecha;evidencia\ndistritos_descartados;2023-03-11;Comunicado de prueba\n')
        with self.assertRaises((FileNotFoundError, duckdb.Error)):
            self.ejecutar('bronze')
        with redirect_stdout(io.StringIO()):
            filas = {(tabla, dia.day): (local, estado, ultimo, origen, huella)
                     for tabla, dia, local, estado, ultimo, origen, huella in lake.cobertura(self.config)}
        self.assertEqual(filas['viajes_distritos', 10][1:3], ('cargado', 'cargado'))
        self.assertEqual(filas['viajes_distritos', 11],
                         ('ausente', 'sin archivo local', '—', 'sin confirmar', 'sin archivo local'))
        self.assertEqual(filas['viajes_distritos', 12][1:3], ('sin carga vigente', 'fallido'))
        self.assertIn('ausencia confirmada', filas['distritos_descartados', 11][3])
        self.assertEqual(filas['observaciones_aemet', 9][1:3], ('cargado', 'cargado'))

    def test_referencias_calidad_y_aemet(self):
        calidad = self.datos / 'validacion/calidad/20230309_distritos_descartados.txt'
        escribir(calidad, 'fecha|zona\n20230309|31901_AM\n')
        ampliacion = self.datos / 'aemet/observaciones_diarias_20230310_20230310.json'
        self.ejecutar('bronze')
        escribir(ampliacion, '[{"fecha":"2023-03-10","indicativo":"CERCA","nombre":"Álava","tmed":"13"}]',
                 'utf-8-sig')
        self.ejecutar('bronze')
        self.assertEqual(self.consulta('SELECT * FROM bronze.distritos_descartados'), [('20230309', '31901_AM')])
        self.assertEqual(self.consulta("SELECT nombre FROM bronze.estaciones_aemet WHERE indicativo = 'CERCA'"),
                         [('ÁLAVA',)])
        self.assertEqual(self.consulta("SELECT nombre FROM bronze.observaciones_aemet WHERE fecha = '2023-03-10'"),
                         [('Álava',)])
        self.assertEqual(self.consulta("""SELECT cambio FROM control.cargas_bronze
                                          WHERE destino = 'bronze.observaciones_aemet' AND filas = 3"""),
                         [('ampliado',)])
        escribir(calidad, 'fecha|zona\n20230309|31901_AM\n20230309|31901_AM\n')
        with self.assertRaisesRegex(duckdb.Error, 'Zona duplicada'):
            self.ejecutar('bronze', recargar=True)
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.distritos_descartados'), [(1,)])
        escribir(calidad, 'fecha|zona\n')
        with redirect_stdout(io.StringIO()):
            lake.bronze(self.config, recargar=True, seleccion='distritos_descartados')
            filas = lake.cobertura(self.config)
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.distritos_descartados'), [(0,)])
        self.assertIn(('distritos_descartados', date(2023, 3, 9),
                       'validacion/calidad/20230309_distritos_descartados.txt', 'cargado', 'cargado',
                       'sin confirmar', 'no comprobada'), filas)

    def test_particion_preexistente_no_adopta_huella(self):
        with lake.conectar(self.config) as con:
            con.execute('CREATE SCHEMA bronze')
            lake.ejecutar(con, 'bronze/viajes_distritos.sql', datos=self.datos, dia='20230309')
        with self.assertRaisesRegex(lake.RecargaRequerida, 'requiere --recargar'):
            self.ejecutar('bronze')
        self.assertEqual(self.consulta("""SELECT cambio, estado FROM control.cargas_bronze
                                          WHERE destino = 'bronze.viajes_distritos'"""),
                         [('sin_huella_previa', 'bloqueado')])
        self.ejecutar('bronze', recargar=True)
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.viajes_distritos'), [(4,)])

    def test_descarga_vinculada_a_la_huella(self):
        relativa = 'ine/ejemplo.csv'
        url = 'https://example.invalid/ejemplo.csv'
        with (
            patch.object(lake, 'fuentes', return_value=[(url, relativa)]),
            patch.object(lake, 'urlopen', return_value=io.BytesIO(b'original')) as abrir,
        ):
            self.ejecutar('descargar', 'descargar')
        abrir.assert_called_once_with(url, timeout=120)
        archivo, _ = lake.manifiesto(self.datos, [relativa])
        self.assertEqual(archivo[0]['url'], url)
        self.assertTrue(archivo[0]['descargado_en'].endswith('+00:00'))
        escribir(self.datos / relativa, 'distinto')
        archivo, _ = lake.manifiesto(self.datos, [relativa])
        self.assertIsNone(archivo[0]['descargado_en'])

    def test_descargas_de_varios_dias_a_la_vez(self):
        # Como en Airflow: primero los ficheros comunes, después tres días en paralelo.
        pedidos = []

        class Servidor(BaseHTTPRequestHandler):
            def do_GET(self):
                pedidos.append(self.path)
                time.sleep(0.05)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.path.encode())

            def log_message(self, *_):
                pass

        servidor = ThreadingHTTPServer(('127.0.0.1', 0), Servidor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{servidor.server_port}/'
        datos = self.datos.with_name('DESCARGAS')
        dias = [{'inicio': dia, 'fin': dia, 'datos': datos} for dia in ('2023-03-09', '2023-03-10', '2023-03-11')]
        try:
            with patch.object(lake, 'MITMA', base), patch.object(lake, 'INE', base), redirect_stdout(io.StringIO()):
                lake.descargar(dias[0], 'comunes')
                self.assertFalse((datos / 'mitma/viajes').exists())
                with ThreadPoolExecutor(3) as tareas:
                    list(tareas.map(lambda config: lake.descargar(config, 'viajes'), dias))
                esperadas = {nombre for config in dias for _, nombre in lake.fuentes(config)}
        finally:
            servidor.shutdown()
            servidor.server_close()
        self.assertEqual(len(esperadas), 9 + 3)
        self.assertEqual(len(pedidos), len(set(pedidos)))  # nada se pide dos veces
        self.assertEqual({f.relative_to(datos).as_posix() for f in datos.rglob('*')
                          if f.is_file() and not f.name.endswith('.descarga.json')}, esperadas)

    def test_recupera_tabla_y_particion_auditadas(self):
        self.config['fin'] = '2023-03-10'
        self.escribir_viajes(VIAJES_9_MARZO.replace('20230309', '20230310'), '20230310')
        self.ejecutar('bronze')
        with lake.conectar(self.config) as con:
            con.execute('DROP TABLE bronze.nombres_zonas')
            con.execute("DELETE FROM bronze.viajes_distritos WHERE fecha = '20230309'")
        with redirect_stdout(io.StringIO()):
            filas = lake.cobertura(self.config, verificar_huellas=True)
        viajes_9 = next(fila for fila in filas if fila[:2] == ('viajes_distritos', date(2023, 3, 9)))
        self.assertEqual(viajes_9[3:], ('lote auditado ausente', 'cargado', 'sin confirmar', 'coincide'))
        self.ejecutar('bronze')
        self.assertEqual(self.consulta('SELECT count(*) FROM bronze.nombres_zonas'), [(6,)])
        self.assertEqual(self.consulta('SELECT fecha, count(*) FROM bronze.viajes_distritos GROUP BY 1 ORDER BY 1'),
                         [('20230309', 4), ('20230310', 4)])
        self.assertEqual(self.consulta("""SELECT destino, estado FROM control.cargas_bronze
                                          WHERE detalle LIKE 'Recuperado%' ORDER BY destino"""),
                         [('bronze.nombres_zonas', 'cargado'), ('bronze.viajes_distritos', 'cargado')])

    def test_nombres_unifica_los_tres_niveles_y_audita_su_recarga(self):
        municipio = self.datos / lake.ARCHIVOS_NOMBRES['municipio']
        original = municipio.read_bytes()
        municipio.unlink()
        consulta = 'SELECT nivel, codigo_mitma, nombre FROM bronze.nombres_zonas ORDER BY 1, 2'
        esperadas = [('distrito', '01001', 'Alegría-Dulantzi '), ('distrito', '01002', 'Amurrio'),
                     ('gau', '01001', 'Área de Álava'), ('gau', 'GAU 1', 'Área compartida'),
                     ('municipio', '01001', 'Municipio de Álava'), ('municipio', '01002', 'Otro municipio')]

        def cargar(recargar=False):
            with redirect_stdout(io.StringIO()):
                lake.bronze(self.config, recargar=recargar, seleccion='nombres_zonas')

        with self.assertRaisesRegex(FileNotFoundError, 'nombres_municipios.csv'):
            cargar()
        self.assertEqual(self.consulta("SELECT table_name FROM information_schema.tables WHERE table_schema='bronze'"),
                         [])
        municipio.write_bytes(original)
        cargar()
        cargar()
        self.assertEqual(self.consulta(consulta), esperadas)
        self.assertEqual(self.consulta("SELECT table_name FROM information_schema.tables WHERE table_schema='bronze'"),
                         [('nombres_zonas',)])
        archivos, = self.consulta("SELECT archivos FROM control.cargas_bronze WHERE estado = 'cargado'")[0]
        self.assertEqual({a['nivel']: (a['ruta'], a['sha256']) for a in json.loads(archivos)},
                         {nivel: (ruta, lake.sha256_archivo(self.datos / ruta))
                          for nivel, ruta in lake.ARCHIVOS_NOMBRES.items()})

        municipio.unlink()
        with self.assertRaisesRegex(FileNotFoundError, 'nombres_municipios.csv'):
            cargar(recargar=True)
        self.assertEqual(self.consulta(consulta), esperadas)
        escribir(municipio, 'ID|name\n01001|Nombre municipal revisado\n')
        with self.assertRaisesRegex(lake.RecargaRequerida, 'SHA-256'):
            cargar()
        self.assertEqual(self.consulta(consulta), esperadas)
        escribir(municipio, 'ID|name\n01001|Uno\n01001|Dos\n')
        with self.assertRaisesRegex(duckdb.Error, 'Código MITMA duplicado'):
            cargar(recargar=True)
        self.assertEqual(self.consulta(consulta), esperadas)
        escribir(municipio, 'ID|name\n')
        with self.assertRaises(duckdb.Error):
            cargar(recargar=True)
        self.assertEqual(self.consulta(consulta), esperadas)

        escribir(municipio, '|ID|name\n0|01001|Nombre municipal revisado\n')
        cargar(recargar=True)
        self.assertEqual(self.consulta(consulta), esperadas[:-2] + [('municipio', '01001', 'Nombre municipal revisado')])
        self.assertEqual(self.consulta("""SELECT estado FROM control.cargas_bronze ORDER BY registrado_en"""),
                         [(estado,) for estado in ('fallido', 'cargado', 'omitido', 'fallido', 'bloqueado',
                                                   'fallido', 'fallido', 'cargado')])

    def test_calidad_vacia_sobrevive_repeticion_y_detecta_recreacion(self):
        calidad = self.datos / 'validacion/calidad'
        escribir(calidad / '20230309_distritos_descartados.csv', 'fecha|zona\n')
        escribir(calidad / '20230310_distritos_descartados.csv', 'fecha|zona\n20230310|31901_AM\n')
        with redirect_stdout(io.StringIO()):
            lake.bronze(self.config, seleccion='distritos_descartados')
            lake.bronze(self.config, seleccion='distritos_descartados')
        with lake.conectar(self.config) as con:
            con.execute('DROP TABLE bronze.distritos_descartados')
        otra_fecha = {**self.config, 'inicio': '2023-03-10', 'fin': '2023-03-10'}
        with redirect_stdout(io.StringIO()):
            lake.bronze(otra_fecha, seleccion='distritos_descartados')
            filas = lake.cobertura(self.config)
            lake.bronze(self.config, seleccion='distritos_descartados')
            lake.bronze(self.config, seleccion='distritos_descartados')
        self.assertEqual(next(fila[3] for fila in filas if fila[0] == 'distritos_descartados'),
                         'lote auditado ausente')
        estados = self.consulta("""SELECT estado FROM control.cargas_bronze WHERE destino = 'bronze.distritos_descartados'
                                   AND lote = '2023-03-09' ORDER BY registrado_en""")
        self.assertEqual(estados, [('cargado',), ('omitido',), ('cargado',), ('omitido',)])
        self.assertEqual(self.consulta('SELECT * FROM bronze.distritos_descartados'), [('20230310', '31901_AM')])

    def test_cobertura_compara_huellas_solo_si_se_pide(self):
        with lake.conectar(self.config) as con:
            con.execute('CREATE SCHEMA bronze')
            lake.ejecutar(con, 'bronze/viajes_distritos.sql', datos=self.datos, dia='20230309')
        config = {**self.config, 'fin': '2023-03-10'}

        def informe(verificar):
            with redirect_stdout(io.StringIO()):
                return {(fila[0], fila[1].day): fila[2:]
                        for fila in lake.cobertura(config, verificar_huellas=verificar)}

        self.assertEqual(informe(True)['viajes_distritos', 9][-1], 'sin huella previa')
        self.ejecutar('bronze', recargar=True)
        with patch.object(lake, 'sha256_archivo', side_effect=AssertionError('verificación inesperada')):
            self.assertEqual(informe(False)['viajes_distritos', 9][-1], 'no comprobada')
        self.assertEqual(informe(True)['viajes_distritos', 9][-1], 'coincide')
        self.assertEqual(informe(True)['observaciones_aemet', 9][-1], 'coincide')
        self.escribir_viajes(VIAJES_9_MARZO + '20230309|10|01001|01002|NA|1\n')
        escribir(self.datos / 'aemet/observaciones_diarias_20230310_20230310.json', '[]')
        viajes = informe(True)['viajes_distritos', 9]
        self.assertEqual((viajes[1], viajes[-1]), ('cargado', 'ha cambiado'))
        self.assertEqual(informe(True)['observaciones_aemet', 9][-1], 'ha cambiado')

    def test_auditoria_anterior_de_calidad_vacia(self):
        escribir(self.datos / 'validacion/calidad/20230309_distritos_descartados.csv', 'fecha|zona\n')
        with redirect_stdout(io.StringIO()):
            lake.bronze(self.config, seleccion='distritos_descartados')
        with lake.conectar(self.config) as con:
            con.execute('ALTER TABLE control.cargas_bronze DROP COLUMN generacion_destino')
            con.execute('COMMENT ON COLUMN bronze.distritos_descartados.fecha IS NULL')
        with redirect_stdout(io.StringIO()):
            filas = lake.cobertura(self.config, verificar_huellas=True)
            lake.bronze(self.config, seleccion='distritos_descartados')
        calidad = next(fila for fila in filas if fila[0] == 'distritos_descartados')
        self.assertEqual((calidad[3], calidad[-1]), ('vigencia sin acreditar', 'coincide'))
        self.assertEqual(self.consulta("""SELECT estado, generacion_destino IS NOT NULL
                                          FROM control.cargas_bronze ORDER BY registrado_en"""),
                         [('cargado', False), ('cargado', True)])

    def test_resumen_de_carga_parcial(self):
        self.ejecutar('bronze')
        self.config['fin'] = '2023-03-11'
        self.escribir_viajes(VIAJES_9_MARZO + '20230309|10|01001|01002|NA|1\n')
        self.escribir_viajes(VIAJES_9_MARZO.replace('20230309', '20230310'), '20230310')
        self.escribir_viajes(VIAJES_9_MARZO, '20230311')
        with redirect_stdout(io.StringIO()) as salida, self.assertRaises(lake.RecargaRequerida):
            lake.bronze(self.config, seleccion='viajes_distritos')
        resumen = salida.getvalue().split('Resumen Bronze por lote\n')[1]
        self.assertIn('cargado: 1 · viajes_distritos 2023-03-10', resumen)
        self.assertIn('omitido: 0', resumen)
        self.assertIn('bloqueado: 1 · viajes_distritos 2023-03-09', resumen)
        self.assertIn('fallido: 1 · viajes_distritos 2023-03-11', resumen)
        self.assertIn('ya están confirmados', resumen)
        self.assertEqual(self.consulta('SELECT fecha, count(*) FROM bronze.viajes_distritos GROUP BY 1 ORDER BY 1'),
                         [('20230309', 4), ('20230310', 4)])


if __name__ == '__main__':
    unittest.main()
