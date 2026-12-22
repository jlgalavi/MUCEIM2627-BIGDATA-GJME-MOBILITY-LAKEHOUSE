"""DAG de movilidad: descargar -> bronze -> silver -> comprobar -> gold -> clústeres.

Cada tarea llama a scripts/lake.py, el mismo programa que se usa a mano. Repetir una tarea no
duplica datos: lake.py salta los lotes ya cargados y sustituye los días que vuelve a procesar.
"""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from airflow.sdk import Param, chain, dag, get_current_context, task

RAIZ = Path(os.environ.get('LAKEHOUSE_DIR', Path(__file__).resolve().parents[2]))
PYTHON = os.environ.get('LAKEHOUSE_PYTHON', str(RAIZ / '.venv/bin/python'))
# Un lake aparte del que lee el dashboard: el catálogo local solo admite un proceso escribiendo.
LAKE = os.environ.get('LAKEHOUSE_LAKE', 'data/lakehouse_airflow')
REFERENCIAS = ['relacion_ine_mitma', 'zonificacion_distritos', 'nombres_zonas', 'poblacion_secciones',
               'renta_secciones', 'calendario_festivos', 'estaciones_aemet', 'observaciones_aemet']


def ejecutar(script, *argumentos, inicio=None, fin=None):
    """Ejecuta un script del proyecto con las fechas de esta ejecución. Si falla, falla la tarea."""
    params = get_current_context()['params']
    config = {'inicio': inicio or params['inicio'], 'fin': fin or params['fin'],
              'datos': '../DATA', 'lake': LAKE, 'memoria': '6GB', 'hilos': 6}
    with TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / 'lake.toml'
        ruta.write_text('\n'.join(f'{clave} = {json.dumps(valor)}' for clave, valor in config.items()))
        proceso = subprocess.Popen([PYTHON, '-u', f'scripts/{script}', *argumentos], cwd=RAIZ, text=True,
                                   env={**os.environ, 'LAKE_CONFIG': str(ruta)},
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for linea in proceso.stdout:
            print(linea, end='')
        if proceso.wait():
            raise RuntimeError(f'{script} {" ".join(argumentos)} terminó con error {proceso.returncode}')


@dag(schedule=None, catchup=False, max_active_runs=1, tags=['movilidad'],
     default_args={'retries': 2, 'retry_delay': timedelta(seconds=30)},
     params={'inicio': Param('2023-03-09', type='string', format='date'),
             'fin': Param('2023-03-15', type='string', format='date')})
def movilidad():

    @task
    def dias():
        params = get_current_context()['params']
        inicio, fin = date.fromisoformat(params['inicio']), date.fromisoformat(params['fin'])
        if fin < inicio:
            raise ValueError('fin debe ser igual o posterior a inicio')
        return [str(inicio + timedelta(days=n)) for n in range((fin - inicio).days + 1)]

    # Los ficheros comunes (zonas, INE...) se bajan una sola vez, antes que los días. Si cada día
    # los bajara por su cuenta, varias tareas escribirían a la vez el mismo fichero.
    @task
    def descargar_comunes():
        ejecutar('lake.py', 'descargar', '--solo', 'comunes')

    # Descargar no escribe en el lake: los días pueden ir en paralelo.
    @task(max_active_tis_per_dagrun=3)
    def descargar(dia):
        ejecutar('lake.py', 'descargar', '--solo', 'viajes', inicio=dia, fin=dia)

    # Escribir va de uno en uno: DuckLake no deja borrar y añadir a la vez en la misma tabla.
    @task(max_active_tis_per_dagrun=1)
    def bronze_referencia(tabla):
        ejecutar('lake.py', 'bronze', '--fuente', tabla)

    @task(max_active_tis_per_dagrun=1)
    def bronze_dia(dia):
        for tabla in ('viajes_distritos', 'distritos_descartados'):
            ejecutar('lake.py', 'bronze', '--fuente', tabla, inicio=dia, fin=dia)

    @task
    def silver():
        ejecutar('lake.py', 'silver')

    @task
    def comprobar():
        ejecutar('lake.py', 'comprobar')

    @task
    def gold():
        ejecutar('lake.py', 'gold')

    @task
    def clusteres():
        ejecutar('clustering.py')

    fechas = dias()
    chain(descargar_comunes(), descargar.expand(dia=fechas), bronze_referencia.expand(tabla=REFERENCIAS),
          bronze_dia.expand(dia=fechas), silver(), comprobar(), gold(), clusteres())


movilidad()
