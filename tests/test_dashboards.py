"""Pruebas de las tablas gold de los dashboards y del k-means, con los datos inventados de test_lake."""
import json
import unittest

import test_lake

try:
    import clustering
except ImportError:
    clustering = None


class GoldDashboardsTest(unittest.TestCase):
    """9 de marzo de 2023: jueves seco. 10 de marzo: viernes con 5 mm de lluvia y menos viajes."""

    tearDown = test_lake.LakeTest.tearDown
    escribir_viajes = test_lake.LakeTest.escribir_viajes
    ejecutar = test_lake.LakeTest.ejecutar
    consulta = test_lake.LakeTest.consulta

    def setUp(self):
        test_lake.LakeTest.setUp(self)
        self.config['fin'] = '2023-03-10'
        self.escribir_viajes('fecha|periodo|origen|destino|edad|viajes\n'
                             '20230310|08|01001|01002|NA|1.875\n'
                             '20230310|09|01002|FR101|NA|4\n', dia='20230310')
        (self.datos / 'aemet/observaciones_diarias_20230309_20230309.json').unlink()
        test_lake.escribir(self.datos / 'aemet/observaciones_diarias_20230309_20230310.json', json.dumps([
            {'fecha': '2023-03-09', 'indicativo': 'CERCA', 'tmed': '12,5', 'prec': '0,0'},
            {'fecha': '2023-03-10', 'indicativo': 'CERCA', 'tmed': '9,0', 'prec': '5,0'}]))
        self.ejecutar('bronze', 'silver', 'gold')

    def test_zonas(self):
        filas = self.consulta('SELECT distrito_id, poblacion, round(habitantes_km2), lon BETWEEN -3.1 AND -2.9, '
                              "lat BETWEEN 42 AND 43, geojson LIKE '%Polygon%' FROM gold.gold_zonas ORDER BY 1")
        self.assertEqual(filas, [(1, 1200, 1200, True, True, True), (2, 800, 800, True, True, True)])

    def test_dia_distrito_y_perfil(self):
        self.assertEqual(self.consulta('SELECT distrito_id, day(fecha), tipo_dia, viajes_salida, viajes_llegada, llueve '
                                       'FROM gold.gold_dia_distrito ORDER BY 1, 2'),
                         [(1, 9, 'laborable', 3.75, None, False), (1, 10, 'laborable', 1.875, None, True),
                          (2, 9, 'laborable', 4.0, 3.75, False), (2, 10, 'laborable', 4.0, 1.875, True)])
        self.assertEqual(self.consulta('SELECT day(fecha), hora, sum(viajes) FROM gold.gold_perfil_horario '
                                       'GROUP BY 1, 2 HAVING sum(viajes) > 0 ORDER BY 1, 2'),
                         [(9, 8, 3.75), (9, 9, 4.0), (10, 8, 1.875), (10, 9, 4.0)])

    def test_lluvia_compara_cada_distrito_consigo_mismo(self):
        # Seco: 3,75 + 4. Con lluvia: 1,875 + 4. Cambio: 5,875 / 7,75 - 1 = -24,19 %.
        self.assertEqual(self.consulta('SELECT llueve, distrito_dias, distritos_comparables, round(variacion_pct, 2) '
                                       'FROM gold.gold_efecto_lluvia ORDER BY llueve'),
                         [(False, 2, 2, None), (True, 2, 2, -24.19)])

    def test_renta_viajes_por_habitante(self):
        # 01001: 1.200 habitantes y 15.000 €. Mediana de 3,75 y 1,875 viajes.
        self.assertEqual(self.consulta('SELECT renta_eur, round(viajes_habitante * 1200, 4) '
                                       'FROM gold.gold_renta_movilidad WHERE distrito_id = 1'), [(15000.0, 2.8125)])

    def test_lluvia_mismo_dia_necesita_los_dos_grupos(self):
        # El jueves no llueve en ningún sitio y el viernes llueve en todos: no hay con qué comparar.
        self.assertEqual(self.consulta('SELECT distritos_lluvia, distritos_seco, diferencia_puntos '
                                       'FROM gold.gold_lluvia_mismo_dia ORDER BY fecha'), [(0, 2, None), (2, 0, None)])

    def test_latido(self):
        # Media de los dos días: 01001 pierde 2,8125 viajes y tiene 1.200 habitantes.
        self.assertEqual(self.consulta('SELECT distrito_id, hora, round(saldo_acumulado, 4), round(saldo_por_1000_hab, 4) '
                                       'FROM gold.gold_latido WHERE hora IN (7, 8, 23) ORDER BY 1, 2'),
                         [(1, 7, 0.0, 0.0), (1, 8, -2.8125, -2.3438), (1, 23, -2.8125, -2.3438),
                          (2, 7, 0.0, 0.0), (2, 8, 2.8125, 3.5156), (2, 23, -1.1875, -1.4844)])


@unittest.skipIf(clustering is None, 'Falta scikit-learn (requirements-dashboards.txt)')
class ClusteringTest(unittest.TestCase):
    def test_separa_laborables_de_fin_de_semana(self):
        import pandas as pd
        filas = []
        for n, fecha in enumerate(pd.date_range('2023-03-09', periods=7)):
            finde = fecha.dayofweek >= 5
            for hora in range(24):
                punta = (12, 20) if finde else (8, 18)
                filas.append({'fecha': fecha, 'hora': hora, 'tipo_dia': 'fin_de_semana' if finde else 'laborable',
                              'viajes': 10 + (100 + n if hora in punta else 0)})
        dias = clustering.preparar(pd.DataFrame(filas))
        self.assertTrue((abs(dias[clustering.HORAS].sum(axis=1) - 100) < 1e-9).all())
        dias, resumen = clustering.agrupar(dias, k=2)
        self.assertEqual(dias.groupby('tipo_dia')['cluster_id'].unique().map(list).to_dict(),
                         {'laborable': [1], 'fin_de_semana': [2]})
        self.assertEqual(resumen['dias'].tolist(), [5, 2])
        self.assertEqual(resumen['hora_punta'].tolist(), [8, 12])


if __name__ == '__main__':
    unittest.main()
