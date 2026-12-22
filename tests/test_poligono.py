"""Pruebas de scripts/poligono.py con los datos inventados de test_lake."""
from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import patch

import test_lake
import lake
import poligono

# Los distritos de prueba están junto a 3°W, 42,45°N.
ZONA = 'POLYGON((-3.1 42.4, -2.9 42.4, -2.9 42.5, -3.1 42.5, -3.1 42.4))'


class PoligonoTest(unittest.TestCase):
    tearDown = test_lake.LakeTest.tearDown
    escribir_viajes = test_lake.LakeTest.escribir_viajes
    ejecutar = test_lake.LakeTest.ejecutar

    def setUp(self):
        test_lake.LakeTest.setUp(self)
        self.ejecutar('bronze', 'silver', 'gold')

    def responder(self, *argumentos):
        with patch.object(lake, 'leer_config', return_value=dict(self.config)), redirect_stdout(io.StringIO()) as salida:
            poligono.main(*argumentos)
        return salida.getvalue()

    def test_donde_falta_transporte_sin_atipicos(self):
        with lake.escritor_bronze(self.config) as con:
            con.execute('UPDATE gold.gold_desajuste_distritos SET atipico = true WHERE distrito_id = 1')
        falta = self.responder(ZONA, '2023-03-09', '2023-03-09').split('Dónde falta transporte')[1]
        self.assertIn('Amurrio', falta)
        self.assertNotIn('Alegría-Dulantzi', falta)


if __name__ == '__main__':
    unittest.main()
