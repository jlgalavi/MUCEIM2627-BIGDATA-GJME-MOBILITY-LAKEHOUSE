"""Genera los archivos de carga Bronze y la comparación con el calendario anterior."""
import argparse
import csv
from datetime import date, timedelta
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path


BOE = 'BOE-A-2022-16755'
URL_BOE = f'https://www.boe.es/buscar/doc.php?id={BOE}'
ARCHIVOS_CARGA = ('base_provincial.csv', 'excepciones_territoriales.csv')
# Identificadores de las columnas del anexo y códigos de provincia INE.
PROVINCIAS = {
    'Andalucia': '04 11 14 18 21 23 29 41', 'Aragon': '22 44 50', 'Asturias': '33',
    'Baleares': '07', 'Canarias': '35 38', 'Cantabria': '39', 'CastillaLM': '02 13 16 19 45',
    'CastillaYL': '05 09 24 34 37 40 42 47 49', 'Cataluna': '08 17 25 43',
    'Extremadura': '06 10', 'Galicia': '15 27 32 36', 'Madrid': '28', 'Murcia': '30',
    'Navarra': '31', 'PaisVasco': '01 20 48', 'Rioja': '26', 'Valencia': '03 12 46',
    'Ceuta': '51', 'Melilla': '52',
}
MESES = 'Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre'.split()
MARCAS = {'*', '**', '***'}
# Notas 1 y 2 de la resolución. Una sustitución se expresa mediante dos reglas.
EXCEPCIONES = (
    ('38', 'El Hierro', '20230925', 1, 1),
    ('35', 'Fuerteventura', '20230915', 1, 1),
    ('35', 'Gran Canaria', '20230908', 1, 1),
    ('38', 'La Gomera', '20231009', 1, 1),
    ('38', 'La Palma', '20230805', 1, 1),
    ('35', 'Lanzarote y La Graciosa', '20230915', 1, 1),
    ('38', 'Tenerife', '20230202', 1, 1),
    ('25', 'Arán', '20230617', 1, 2),
    ('25', 'Arán', '20231226', 0, 2),
)


class CeldasBOE(HTMLParser):
    def __init__(self):
        super().__init__()
        self.celdas = []
        self.actual = None

    def handle_starttag(self, tag, attrs):
        if tag in ('td', 'th'):
            self.actual = dict(attrs), []

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.actual is not None:
            atributos, fragmentos = self.actual
            self.celdas.append((atributos, ' '.join(''.join(fragmentos).split())))
            self.actual = None

    def handle_data(self, data):
        if self.actual is not None:
            self.actual[1].append(data)


def leer_anexo(html):
    if BOE not in html:
        raise ValueError(f'El HTML debe corresponder a {BOE}')
    parser = CeldasBOE()
    parser.feed(html)
    comunidades = {attrs['id'].removeprefix('header') for attrs, _ in parser.celdas
                   if attrs.get('axis') == 'comunidad'}
    if comunidades != PROVINCIAS.keys():
        raise ValueError('Las comunidades del anexo no coinciden con la correspondencia provincial')
    meses = {f'header{mes}': numero for numero, mes in enumerate(MESES, 1)}
    fiestas = {}
    mes = dia_mes = None
    for attrs, contenido in parser.celdas:
        # La celda del 1 de mayo apunta a «headerAbril» en el HTML.
        # El encabezado visible y el número que encabeza la fila prevalecen.
        if attrs.get('axis') == 'mes':
            mes = meses[attrs['id']]
        if attrs.get('axis') == 'fecha':
            dia_mes = int(contenido.split()[0])
        if contenido not in MARCAS or 'headers' not in attrs:
            continue
        _, _, comunidad = attrs['headers'].split()
        dia = date(2023, mes, dia_mes)
        clave = comunidad.removeprefix('header'), dia
        if clave in fiestas:
            raise ValueError(f'Fiesta duplicada en el anexo: {clave}')
        fiestas[clave] = contenido
    if set(comunidad for comunidad, _ in fiestas) != comunidades:
        raise ValueError('El anexo no produjo fiestas para todas las comunidades')
    return fiestas


def calendario(fiestas):
    excepciones = {(provincia, fecha) for provincia, _, fecha, _, _ in EXCEPCIONES}
    for comunidad, provincias in PROVINCIAS.items():
        for provincia in provincias.split():
            for n in range(365):
                dia = date(2023, 1, 1) + timedelta(days=n)
                fecha = f'{dia:%Y%m%d}'
                marca = fiestas.get((comunidad, dia), '')
                yield {
                    'fecha_id': fecha, 'codigo_provincia': provincia,
                    'es_fin_de_semana': int(dia.weekday() >= 5), 'es_festivo_base': int(bool(marca)),
                    'marca_boe': marca, 'requiere_territorio': int((provincia, fecha) in excepciones),
                }


def escribir(ruta, columnas, filas):
    with ruta.open('x', encoding='utf-8', newline='') as fichero:
        escritor = csv.DictWriter(fichero, columnas, delimiter=';')
        escritor.writeheader()
        escritor.writerows(filas)


def generar(fuente, salida):
    base = list(calendario(leer_anexo(fuente.decode('utf-8-sig'))))
    salida.mkdir()
    escribir(salida / ARCHIVOS_CARGA[0], list(base[0]), base)
    columnas = ['codigo_provincia', 'territorio', 'fecha_id', 'es_festivo', 'nota_boe']
    escribir(salida / ARCHIVOS_CARGA[1], columnas,
             (dict(zip(columnas, regla)) for regla in EXCEPCIONES))
    procedencia = {'resolucion': BOE, 'url': URL_BOE, 'anio': 2023,
                   'sha256_html': sha256(fuente).hexdigest(),
                   'sha256_archivos': {a: sha256((salida / a).read_bytes()).hexdigest() for a in ARCHIVOS_CARGA}}
    (salida / 'fuente.json').write_text(json.dumps(procedencia, indent=2) + '\n', encoding='utf-8')
    return base


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html_boe', type=Path)
    parser.add_argument('salida', type=Path, help='directorio nuevo para el calendario generado')
    args = parser.parse_args()
    base = generar(args.html_boe.read_bytes(), args.salida)
    print(f'{len(base)} filas provinciales, {len(EXCEPCIONES)} reglas territoriales')


if __name__ == '__main__':
    main()
