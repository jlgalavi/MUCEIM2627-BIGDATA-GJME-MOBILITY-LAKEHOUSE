"""Pregunta 1: agrupa los días por la forma de sus 24 horas (k-means).

Lee gold.gold_perfil_horario y guarda el resultado en el lake, en dos tablas:
    gold.gold_dias_clustering    una fila por día: sus 24 porcentajes y el grupo que le toca
    gold.gold_clusters_resumen   una fila por grupo: curva media, hora punta y qué días tiene

    python scripts/clustering.py          # elige solo el número de grupos
    python scripts/clustering.py --k 4    # fuerza cuatro grupos

Necesita: requirements-dashboards.txt
"""
import argparse

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

HORAS = [f'pct_h{h:02d}' for h in range(24)]
TIPOS = ('laborable', 'fin_de_semana', 'festivo')


def preparar(perfil):
    """De (fecha, hora, tipo_dia, viajes) a una fila por día con el % de viajes de cada hora."""
    ancho = perfil.pivot(index='fecha', columns='hora', values='viajes')
    ancho = ancho.reindex(columns=range(24)).fillna(0)
    total = ancho.sum(axis=1)
    ancho, total = ancho[total > 0], total[total > 0]
    dias = (ancho.div(total, axis=0) * 100).set_axis(HORAS, axis=1)
    dias.insert(0, 'tipo_dia', perfil.groupby('fecha')['tipo_dia'].first())
    dias.insert(1, 'viajes', total)
    return dias.reset_index()


def entrenar(matriz, k=None):
    """Devuelve el modelo y su silueta. Sin k, prueba varios y se queda con el mejor."""
    n = len(matriz)
    if n < 3:
        raise SystemExit(f'Solo hay {n} días cargados. Hacen falta al menos 3 para agrupar.')
    # Con pocos días se permite k = 2. Con muchos, de 3 a 5 como pide el enunciado.
    candidatos = [k] if k else (range(3, 6) if n >= 60 else range(2, min(5, n - 1) + 1))
    mejor = None
    for numero in candidatos:
        if not 2 <= numero <= n - 1:
            raise SystemExit(f'Con {n} días, k tiene que estar entre 2 y {n - 1}.')
        # random_state fijo: el mismo resultado cada vez que se ejecuta.
        modelo = KMeans(n_clusters=numero, n_init=20, random_state=42).fit(matriz)
        silueta = float(silhouette_score(matriz, modelo.labels_))
        print(f'k = {numero}: silueta {silueta:.3f}')
        if mejor is None or silueta > mejor[1]:
            mejor = modelo, silueta
    return mejor


def agrupar(dias, k=None):
    matriz = dias[HORAS].to_numpy()
    modelo, silueta = entrenar(matriz, k)
    # El grupo 1 es el que tiene más días, el 2 el siguiente...
    orden = pd.Series(modelo.labels_).value_counts(sort=True).index
    numero = {etiqueta: i + 1 for i, etiqueta in enumerate(orden)}
    dias = dias.copy()
    dias.insert(1, 'cluster_id', [numero[e] for e in modelo.labels_])
    dias['distancia_centro'] = np.linalg.norm(matriz - modelo.cluster_centers_[modelo.labels_], axis=1)

    filas = []
    for cluster, grupo in dias.groupby('cluster_id'):
        cuenta = grupo['tipo_dia'].value_counts()
        curva = grupo[HORAS].mean()
        filas.append({
            'cluster_id': cluster,
            'dias': len(grupo),
            **{f'dias_{tipo}': int(cuenta.get(tipo, 0)) for tipo in TIPOS},
            'viajes_medios': grupo['viajes'].mean(),
            'hora_punta': int(curva.to_numpy().argmax()),
            'k': modelo.n_clusters,
            'silueta': silueta,
            'periodo_inicio': dias['fecha'].min(),
            'periodo_fin': dias['fecha'].max(),
            **curva.to_dict(),
        })
    return dias, pd.DataFrame(filas)


def guardar(con, nombre, tabla, comentario):
    con.register('resultado', tabla)
    fechas = [c for c in tabla.columns if c in ('fecha', 'periodo_inicio', 'periodo_fin')]
    cambios = ', '.join(f'{c}::DATE AS {c}' for c in fechas)
    con.execute(f'CREATE OR REPLACE TABLE gold.{nombre} AS SELECT * REPLACE ({cambios}) FROM resultado')
    con.execute(f"COMMENT ON TABLE gold.{nombre} IS '{comentario}'")
    con.unregister('resultado')


def main(k):
    import lake
    with lake.escritor_bronze(lake.leer_config()) as con:
        if not lake.existe(con, 'gold', 'gold_perfil_horario'):
            raise SystemExit('Falta gold_perfil_horario. Ejecuta antes: python scripts/lake.py gold')
        perfil = con.execute('''SELECT fecha, hora, min(tipo_dia) AS tipo_dia, sum(viajes) AS viajes
                                FROM gold.gold_perfil_horario GROUP BY fecha, hora''').df()
        dias, resumen = agrupar(preparar(perfil), k)
        with lake.transaccion(con):
            guardar(con, 'gold_dias_clustering', dias,
                    'Cada día con su perfil horario en porcentaje y el grupo del k-means')
            guardar(con, 'gold_clusters_resumen', resumen,
                    'Cada grupo de días: curva media, hora punta y qué tipos de día contiene')
    print(dias[['fecha', 'tipo_dia', 'cluster_id']].to_string(index=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--k', type=int, help='número de grupos (por defecto, el de mejor silueta)')
    main(parser.parse_args().k)
