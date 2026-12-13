from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import calendario_2023 as boe  # noqa: E402


class CalendarioTest(unittest.TestCase):
    def test_anexo_y_excepciones(self):
        cabecera = ''.join(f'<th axis="comunidad" id="header{region}">{region}</th>' for region in boe.PROVINCIAS)
        marcas = ''.join(f'<td headers="headerAbril header0105 header{region}"><abbr>*</abbr></td>'
                         for region in boe.PROVINCIAS)
        html = (f'{boe.BOE}<table>{cabecera}<td id="headerMayo" axis="mes">MAYO</td>'
                f'<td axis="fecha" id="header0105">1 Fiesta del Trabajo</td>{marcas}'
                '<td id="headerJunio" axis="mes">JUNIO</td><td axis="fecha">24 San Juan</td>'
                '<td headers="headerJunio header2406 headerCataluna">***</td></table>')
        fiestas = boe.leer_anexo(html)
        self.assertIn(('Madrid', date(2023, 5, 1)), fiestas)
        self.assertNotIn(('Madrid', date(2023, 4, 1)), fiestas)
        filas = list(boe.calendario(fiestas))
        indice = {(fila['codigo_provincia'], fila['fecha_id']): fila for fila in filas}
        self.assertEqual(len(filas), 52 * 365)
        self.assertEqual(len(indice), len(filas))
        san_juan = indice['08', '20230624']
        self.assertEqual((san_juan['es_festivo_base'], san_juan['es_fin_de_semana']), (1, 1))
        self.assertEqual(indice['38', '20230202']['requiere_territorio'], 1)
        self.assertEqual(indice['35', '20230202']['requiere_territorio'], 0)
        self.assertIn(('25', 'Arán', '20231226', 0, 2), boe.EXCEPCIONES)
