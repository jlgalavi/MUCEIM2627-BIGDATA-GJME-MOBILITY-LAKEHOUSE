"""Gráficos de la pregunta 2 (¿dónde falta infraestructura de transporte?).

Lee SOLO de las tablas gold del lake (en modo lectura) y guarda las figuras en data/graficos/.
Todo el cálculo está en sql/gold; aquí solo se dibuja.

    python scripts/graficos.py                 # día laborable
    python scripts/graficos.py --tipo-dia no_laborable

Necesita matplotlib (no está en requirements.txt): pip install matplotlib
"""
import argparse
import math
from pathlib import Path

import lake

try:
    import matplotlib
    matplotlib.use('Agg')  # sin ventana: solo se guardan ficheros
    import matplotlib.pyplot as plt
    import matplotlib.ticker
except ImportError:
    raise SystemExit('Falta matplotlib. Instálalo con: pip install matplotlib')

SALIDA = lake.RAIZ / 'data' / 'graficos'


def ranking(con, tipo_dia, n=15):
    """Los n peor y los n mejor servidos (ranking ponderado por población, sin atípicos)."""
    peores = con.execute('''
        SELECT nombre_distrito, indice_servicio, poblacion
        FROM gold.gold_desajuste_distritos
        WHERE tipo_dia = ? AND NOT atipico
        ORDER BY puesto_peor_servido_poblacion
        LIMIT ?''', [tipo_dia, n]).fetchall()
    mejores = con.execute('''
        SELECT nombre_distrito, indice_servicio, poblacion
        FROM gold.gold_desajuste_distritos
        WHERE tipo_dia = ? AND NOT atipico
        ORDER BY puesto_peor_servido_poblacion DESC
        LIMIT ?''', [tipo_dia, n]).fetchall()
    return peores, mejores


def dibujar_ranking(peores, mejores, tipo_dia, ruta):
    fig, ejes = plt.subplots(1, 2, figsize=(14, 7), sharex=True)
    for eje, filas, titulo, color in ((ejes[0], peores, 'Peor servidos', '#c0392b'),
                                      (ejes[1], mejores, 'Mejor servidos', '#2471a3')):
        nombres = [f'{nombre} ({poblacion / 1000:.0f} mil hab.)' for nombre, _, poblacion in filas]
        valores = [indice for _, indice, _ in filas]
        eje.barh(nombres[::-1], valores[::-1], color=color)
        eje.axvline(1, color='black', linewidth=0.8)
        eje.set_xscale('log')
        eje.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: f'{x:g}'))
        eje.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        eje.set_title(titulo)
        eje.set_xlabel('Índice de servicio (1 = como sus distritos más parecidos; escala log)')
    fig.suptitle(f'Pregunta 2 · Ranking ponderado por población · día {tipo_dia.replace("_", " ")}')
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    plt.close(fig)


def dibujar_histograma(con, tipo_dia, ruta):
    filas = con.execute('''
        SELECT indice_servicio, atipico
        FROM gold.gold_desajuste_distritos
        WHERE tipo_dia = ? AND indice_servicio > 0''', [tipo_dia]).fetchall()
    normales = [math.log10(i) for i, atipico in filas if not atipico]
    atipicos = [math.log10(i) for i, atipico in filas if atipico]
    fig, eje = plt.subplots(figsize=(9, 5))
    eje.hist(normales, bins=60, color='#7f8c8d', label=f'Distritos ({len(normales)})')
    eje.hist(atipicos, bins=60, color='#e67e22', label=f'Atípicos, fuera del ranking ({len(atipicos)})')
    eje.axvline(0, color='black', linewidth=0.8)
    eje.set_xlabel('log10(índice de servicio): <0 se mueve menos de lo esperado, >0 más')
    eje.set_ylabel('Número de distritos')
    eje.set_title(f'Distribución del índice de servicio · día {tipo_dia.replace("_", " ")}')
    eje.legend()
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    plt.close(fig)


def main(tipo_dia):
    SALIDA.mkdir(parents=True, exist_ok=True)
    con = lake.conectar(lake.leer_config(), solo_lectura=True)
    try:
        peores, mejores = ranking(con, tipo_dia)
        dibujar_ranking(peores, mejores, tipo_dia, SALIDA / f'q2_ranking_{tipo_dia}.png')
        dibujar_histograma(con, tipo_dia, SALIDA / f'q2_histograma_{tipo_dia}.png')
    finally:
        con.close()
    print('Gráficos guardados en', SALIDA)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tipo-dia', choices=['laborable', 'no_laborable'], default='laborable')
    main(parser.parse_args().tipo_dia)
