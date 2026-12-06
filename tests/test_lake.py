"""Prueba de punta a punta con datos inventados y diminutos.

Se crea una carpeta de datos con el mismo formato que los originales (pero con 3 distritos),
se ejecutan bronze, silver y comprobar, y se miran los resultados a mano.

    python -m unittest discover tests
"""
from contextlib import redirect_stdout
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import lake  # noqa: E402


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

        # Calendario: solo el 19 de marzo es festivo.
        escribir(datos / 'calendario/calendario_provincias_2023.csv', '﻿' + '\n'.join([
            'fecha_id;codigo_provincia;provincia;tipo_dia',
            '20230309;01;Araba/Álava;Laborable',
            '20230319;01;Araba/Álava;Festivo Autonómico']) + '\n')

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

    def escribir_viajes(self, texto):
        ruta = self.datos / 'mitma/viajes/20230309_Viajes_distritos.csv.gz'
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
        self.assertEqual(self.consulta('SELECT * FROM silver.silver_demografia ORDER BY 1'),
                         [(1, 2023, 1200, 600, 100), (2, 2023, 800, 400, 50)])
        self.assertEqual(self.consulta('SELECT * FROM silver.silver_economia ORDER BY 1'),
                         [(1, 2023, 15000.0), (2, 2023, 12000.0)])
        # Temperatura de la estación más cercana; lluvia de la más cercana que la midió ('Ip' = 0).
        self.assertEqual(self.consulta('SELECT distrito_id, temperatura_media_c, precipitacion_mm '
                                       'FROM silver.silver_meteorologia ORDER BY 1'),
                         [(1, 12.5, 0.0), (2, 12.5, 0.0)])
        self.assertEqual(self.consulta("SELECT distrito_id, fecha::VARCHAR, tipo_festivo "
                                       "FROM silver.silver_festivos ORDER BY 1"),
                         [(1, '2023-03-19', 'autonomico'), (2, '2023-03-19', 'autonomico')])
        # Los perfiles se suman (2,5 + 1,25) y 'externo' se descarta.
        self.assertEqual(self.consulta('SELECT hour(fecha_hora), distrito_origen_id, distrito_destino_id, '
                                       'num_viajes FROM silver.silver_viajes ORDER BY 1'),
                         [(8, 1, 2, 3.75), (9, 2, 3, 4.0)])
        self.assertEqual(self.consulta('SELECT tabla, filas, cantidad FROM control.descartes '
                                       "WHERE tabla IN ('silver_demografia', 'silver_viajes', 'silver_distritos') "
                                       'ORDER BY 1'),
                         [('silver_demografia', 1, 500.0), ('silver_distritos', 1, 0.0),
                          ('silver_viajes', 1, 3.0)])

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
        self.ejecutar('bronze', 'silver', recargar=True)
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

    def test_fichero_con_otra_fecha_no_entra_en_bronze(self):
        self.escribir_viajes(VIAJES_9_MARZO + '20230310|00|01001|01002|NA|1\n')
        with self.assertRaisesRegex(duckdb.Error, 'trae filas de otras fechas'):
            self.ejecutar('bronze')


if __name__ == '__main__':
    unittest.main()
