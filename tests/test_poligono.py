"""Pruebas de scripts/poligono.py con los datos inventados de test_lake."""
from contextlib import redirect_stdout
import io
import subprocess
import sys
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

    def test_elegir_lake(self):
        otra = self.config['lake']
        self.config['lake'] = otra.with_name('no_existe')
        with self.assertRaisesRegex(SystemExit, 'no hay ningún lake'):
            self.responder(ZONA, '2023-03-09', '2023-03-09')
        salida = self.responder(ZONA, '2023-03-09', '2023-03-09', str(otra))
        self.assertIn(f'Lake: {otra.resolve()}', salida)
        self.assertIn('Viajes por día y sentido', salida)

    def test_avisa_de_los_dias_sin_cargar(self):
        self.assertNotIn('AVISO', self.responder(ZONA, '2023-03-09', '2023-03-09'))
        salida = self.responder(ZONA, '2023-03-07', '2023-03-12')
        self.assertIn('AVISO: 5 días del periodo no están cargados y no se cuentan: '
                      '2023-03-07 a 2023-03-08, 2023-03-10 a 2023-03-12', salida)
        self.assertIn('Viajes por día y sentido', salida)

    def test_linea_de_comandos(self):
        # Un WKT con coordenadas negativas no se confunde con una opción.
        orden = [sys.executable, str(lake.RAIZ / 'scripts/poligono.py'), ZONA, '2023-03-09', '2023-03-09']
        for lugar in (3, 5):
            proceso = subprocess.run([*orden[:lugar - 1], '--lake', str(self.config['lake']), *orden[lugar - 1:]],
                                     capture_output=True, text=True)
            self.assertEqual(proceso.returncode, 0, proceso.stderr)
            self.assertIn('Tiempo total', proceso.stdout)


if __name__ == '__main__':
    unittest.main()
