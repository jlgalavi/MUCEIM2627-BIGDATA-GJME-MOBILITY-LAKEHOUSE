"""Dashboards de Gold en Streamlit: una página por pregunta.

Lee las tablas gold del lake en modo lectura. No cambia nada. Solo el mapa de trayectos del
día típico consulta silver_viajes, para no duplicar en Gold las matrices por hora.

    streamlit run scripts/dashboard.py

Necesita: requirements-dashboards.txt
"""
from contextlib import closing
import json
import math
from pathlib import Path
import sys
import threading

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lake  # noqa: E402

AZUL, NARANJA, VERDE, GRIS = '#257de0', '#f47230', '#00b894', '#8a94a3'
COLORES = [AZUL, NARANJA, VERDE, '#f2a600', '#ee7fac']
PROVINCIAS = dict(enumerate((
    'Araba/Álava,Albacete,Alicante/Alacant,Almería,Ávila,Badajoz,Illes Balears,Barcelona,Burgos,Cáceres,Cádiz,'
    'Castellón/Castelló,Ciudad Real,Córdoba,A Coruña,Cuenca,Girona,Granada,Guadalajara,Gipuzkoa,Huelva,Huesca,'
    'Jaén,León,Lleida,La Rioja,Lugo,Madrid,Málaga,Murcia,Navarra,Ourense,Asturias,Palencia,Las Palmas,'
    'Pontevedra,Salamanca,Santa Cruz de Tenerife,Cantabria,Segovia,Sevilla,Soria,Tarragona,Teruel,Toledo,'
    'Valencia/València,Valladolid,Bizkaia,Zamora,Zaragoza,Ceuta,Melilla').split(','), start=1))
TIPOS = {'laborable': 'Laborable', 'no_laborable': 'Fin de semana o festivo',
         'fin_de_semana': 'Fin de semana', 'festivo': 'Festivo'}


# ---------------------------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------------------------
@st.cache_resource
def cerrojo():
    return threading.Lock()


def version_lake():
    """Cambia cuando se vuelve a cargar el lake: así la caché no enseña datos viejos."""
    ruta = lake.leer_config()['lake'] / 'catalogo.ducklake'
    return ruta.stat().st_mtime if ruta.is_file() else None


@st.cache_data(show_spinner='Consultando el lake...')
def leer(sql, parametros, version):
    # Se abre y se cierra en cada consulta: así el lake no queda ocupado con la app abierta.
    with cerrojo(), closing(lake.conectar(lake.leer_config(), solo_lectura=True)) as con:
        return con.execute(sql, list(parametros)).df()


def consulta(sql, *parametros):
    return leer(sql, parametros, version_lake())


def exigir(comando, *tablas):
    """Si falta alguna tabla, dice qué comando la crea y para la página."""
    hay = set(consulta("SELECT table_name FROM information_schema.tables "
                       "WHERE table_catalog = 'lake' AND table_schema = 'gold'")['table_name'])
    faltan = [t for t in tablas if t not in hay]
    if faltan:
        st.warning(f'Faltan tablas: {", ".join(faltan)}. Ejecuta en la terminal:')
        st.code(comando, language='bash')
        st.stop()


# ---------------------------------------------------------------------------------------------
# Piezas comunes
# ---------------------------------------------------------------------------------------------
def miles(x, decimales=0):
    """1234567.8 -> 1.234.568, con la coma decimal española."""
    if x is None or pd.isna(x):
        return 'sin dato'
    return f'{x:,.{decimales}f}'.translate(str.maketrans(',.', '.,'))


def elegir_provincia(clave, toda='Toda España', inicial=0):
    opciones = [0, *sorted(PROVINCIAS, key=PROVINCIAS.get)]
    return st.selectbox('Provincia', opciones, key=clave, index=opciones.index(inicial),
                        format_func=lambda c: PROVINCIAS.get(c, toda))


def color(valor):
    """De -1 (rojo) a 1 (azul), pasando por gris en 0."""
    if valor is None or pd.isna(valor):
        return [200, 200, 200, 90]
    valor = max(-1.0, min(1.0, float(valor)))
    extremo = (37, 125, 224) if valor > 0 else (236, 70, 71)
    peso = abs(valor)
    return [round(215 * (1 - peso) + c * peso) for c in extremo] + [200]


def poligonos(geojson):
    """Lista de polígonos (cada uno, sus anillos) de un GeoJSON Polygon o MultiPolygon."""
    if not isinstance(geojson, str):
        return []
    figura = json.loads(geojson)
    return [figura['coordinates']] if figura['type'] == 'Polygon' else figura.get('coordinates', [])


def vista(df):
    alto = max(df['lat'].max() - df['lat'].min(), (df['lon'].max() - df['lon'].min()) * 0.75, 0.05)
    return pdk.ViewState(longitude=float(df['lon'].mean()), latitude=float(df['lat'].mean()),
                         zoom=max(4.0, min(11.0, math.log2(360 / alto) - 1)))


def mapa_zonas(df, provincia):
    """df: lon, lat, color, texto y, si hay provincia elegida, geojson."""
    df = df.dropna(subset=['lon', 'lat'])
    if df.empty:
        st.info('No hay zonas con estos filtros.')
        return
    if provincia:
        filas = [{'poligono': anillos, 'color': c, 'texto': t}
                 for g, c, t in zip(df['geojson'], df['color'], df['texto']) for anillos in poligonos(g)]
        capa = pdk.Layer('PolygonLayer', filas, get_polygon='poligono', get_fill_color='color',
                         get_line_color=[255, 255, 255], line_width_min_pixels=1, pickable=True)
    else:
        capa = pdk.Layer('ScatterplotLayer', df[['lon', 'lat', 'color', 'texto']].to_dict('records'),
                         get_position='[lon, lat]', get_fill_color='color', get_radius=2500,
                         radius_min_pixels=2, radius_max_pixels=12, pickable=True)
    st.pydeck_chart(pdk.Deck(layers=[capa], initial_view_state=vista(df), map_style=None,
                             tooltip={'text': '{texto}'}))


def como_se_calcula(texto):
    with st.expander('Cómo se calcula y qué límites tiene'):
        st.markdown(texto)


# ---------------------------------------------------------------------------------------------
# 1. Día típico
# ---------------------------------------------------------------------------------------------
def pagina_dia_tipico():
    st.title('¿Cómo es un día típico?')
    st.write('Cada línea es un grupo de días con horarios parecidos. Enseña qué parte de los viajes del día '
             'empieza en cada hora.')
    exigir('python scripts/lake.py gold\npython scripts/clustering.py',
           'gold_perfil_horario', 'gold_dias_clustering', 'gold_clusters_resumen', 'gold_zonas')

    resumen = consulta('SELECT * FROM gold.gold_clusters_resumen ORDER BY cluster_id')
    nombres = {int(f.cluster_id): nombre_grupo(f) for f in resumen.itertuples()}

    izquierda, centro, derecha = st.columns(3)
    with izquierda:
        provincia = elegir_provincia('prov_dia', inicial=46)
    with centro:
        grupo = st.selectbox('Grupo de días en el mapa', list(nombres), format_func=nombres.get)
    with derecha:
        hora = st.slider('Hora en el mapa', 0, 23, 8, format='%d h')

    curva = consulta('''
        SELECT c.cluster_id, p.hora, sum(p.viajes) / count(DISTINCT p.fecha) AS viajes,
               100 * sum(p.viajes) / sum(sum(p.viajes)) OVER (PARTITION BY c.cluster_id) AS pct
        FROM gold.gold_perfil_horario p
        JOIN gold.gold_dias_clustering c ON c.fecha = p.fecha
        WHERE ? = 0 OR p.codigo_provincia = ?
        GROUP BY c.cluster_id, p.hora ORDER BY c.cluster_id, p.hora''', provincia, provincia)
    curva['grupo'] = curva['cluster_id'].map(nombres)
    lineas = alt.Chart(curva).mark_line(strokeWidth=3, point=True).encode(
        x=alt.X('hora:Q', title='Hora', scale=alt.Scale(domain=[0, 23]), axis=alt.Axis(tickCount=12)),
        y=alt.Y('pct:Q', title='% de los viajes del día'),
        color=alt.Color('grupo:N', title=None, sort=list(nombres.values()), legend=alt.Legend(orient='top', labelLimit=0),
                        scale=alt.Scale(domain=list(nombres.values()), range=COLORES[:len(nombres)])),
        tooltip=[alt.Tooltip('grupo:N', title='Grupo'), alt.Tooltip('hora:Q', title='Hora'),
                 alt.Tooltip('pct:Q', title='% del día', format='.1f'),
                 alt.Tooltip('viajes:Q', title='Viajes', format=',.0f')])
    marca = alt.Chart(pd.DataFrame({'hora': [hora]})).mark_rule(color=GRIS, strokeDash=[4, 4]).encode(x='hora:Q')
    st.altair_chart((lineas + marca).properties(height=340))
    a_esa_hora = curva[curva['hora'] == hora]
    for columna, f in zip(st.columns(len(a_esa_hora)), a_esa_hora.itertuples()):
        columna.metric(f'{f.grupo} · a las {hora} h', f'{miles(f.pct, 1)} % del día', f'{miles(f.viajes)} viajes',
                       delta_color='off', delta_arrow='off')

    mapa, tabla = st.columns([3, 2])
    with mapa:
        st.subheader('Los 60 trayectos con más viajes a esa hora')
        flujos = consulta('''
            SELECT o.nombre_distrito AS origen, d.nombre_distrito AS destino,
                   o.lon AS origen_lng, o.lat AS origen_lat, d.lon AS destino_lng, d.lat AS destino_lat,
                   sum(v.num_viajes) / (SELECT count(*) FROM gold.gold_dias_clustering WHERE cluster_id = ?) AS viajes
            FROM silver.silver_viajes v
            JOIN gold.gold_dias_clustering c ON c.fecha = v.fecha_hora::DATE AND c.cluster_id = ?
            JOIN gold.gold_zonas o ON o.distrito_id = v.distrito_origen_id
            JOIN gold.gold_zonas d ON d.distrito_id = v.distrito_destino_id
            WHERE hour(v.fecha_hora) = ? AND o.distrito_id <> d.distrito_id
              AND (? = 0 OR o.codigo_provincia = ?)
            GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY viajes DESC LIMIT 60''', grupo, grupo, hora, provincia, provincia)
        if flujos.empty:
            st.info('No hay trayectos con estos filtros.')
        else:
            flujos['texto'] = [f'{f.origen} → {f.destino}\n{miles(f.viajes)} viajes' for f in flujos.itertuples()]
            flujos['ancho'] = 1 + 7 * flujos['viajes'] / flujos['viajes'].max()
            arcos = pdk.Layer('ArcLayer', flujos.to_dict('records'), get_source_position='[origen_lng, origen_lat]',
                              get_target_position='[destino_lng, destino_lat]', get_width='ancho',
                              get_source_color=[37, 125, 224], get_target_color=[244, 114, 48], pickable=True)
            centro_mapa = vista(flujos.rename(columns={'origen_lng': 'lon', 'origen_lat': 'lat'}))
            centro_mapa.pitch = 40
            st.pydeck_chart(pdk.Deck(layers=[arcos], initial_view_state=centro_mapa, map_style=None,
                                     tooltip={'text': '{texto}'}))
            st.caption('Cada arco va del azul (origen) al naranja (destino).')
            st.download_button('Descargar estos trayectos para Kepler.gl (CSV)',
                               flujos.drop(columns=['texto', 'ancho']).to_csv(index=False),
                               'trayectos.csv', 'text/csv')
    with tabla:
        st.subheader('Qué grupo le tocó a cada día')
        dias = consulta('SELECT fecha, tipo_dia, cluster_id, viajes FROM gold.gold_dias_clustering ORDER BY fecha')
        st.dataframe(pd.DataFrame({
            'Día': pd.to_datetime(dias['fecha']).dt.strftime('%d/%m/%Y'),
            'Calendario': dias['tipo_dia'].map(TIPOS),
            'Grupo': dias['cluster_id'].map(nombres),
            'Viajes': dias['viajes'].map(miles)}), hide_index=True)
    if len(dias) < 60:
        st.info(f'Solo hay {len(dias)} días cargados. Sirve para probar el método, no para describir todo 2023.')
    como_se_calcula('''
- Cada día se convierte en 24 porcentajes: qué parte de sus viajes empieza en cada hora.
- **K-means** junta los días con formas parecidas. El calendario no entra en el cálculo: se enseña en la tabla para comprobar si los grupos tienen sentido.
- Los grupos se calculan con toda España. El filtro de provincia cambia las curvas, no los grupos.
- Una semana no basta para ver festivos o verano: hacen falta más meses.
- El número de grupos es el que mejor separa los días según el coeficiente de silueta.''')


def nombre_grupo(fila):
    cuenta = {'laborables': fila.dias_laborable, 'fin de semana': fila.dias_fin_de_semana,
              'festivos': fila.dias_festivo}
    return f'Grupo {fila.cluster_id}: {max(cuenta, key=cuenta.get)} ({fila.dias} días)'


# ---------------------------------------------------------------------------------------------
# 2. Dónde falta transporte
# ---------------------------------------------------------------------------------------------
def pagina_desajuste():
    st.title('¿Dónde falta más transporte?')
    st.write('Comparamos cada distrito con los 100 que más se le parecen. **En rojo** (índice por debajo de 1), '
             'la gente se mueve menos que en ellos.')
    exigir('python scripts/lake.py gold', 'gold_desajuste_distritos', 'gold_distritos_parecidos', 'gold_zonas')

    izquierda, derecha = st.columns(2)
    with izquierda:
        provincia = elegir_provincia('prov_falta')
    tipos = consulta('SELECT DISTINCT tipo_dia FROM gold.gold_desajuste_distritos ORDER BY 1')['tipo_dia'].tolist()
    with derecha:
        tipo = st.selectbox('Tipo de día', tipos, format_func=lambda t: TIPOS.get(t, t))

    datos = consulta('''
        SELECT s.*, z.nombre_municipio_mitma, z.lon, z.lat, CASE WHEN ? <> 0 THEN z.geojson END AS geojson
        FROM gold.gold_desajuste_distritos s
        JOIN gold.gold_zonas z ON z.distrito_id = s.distrito_id
        WHERE s.tipo_dia = ? AND (? = 0 OR s.codigo_provincia = ?)
        ORDER BY s.puesto_peor_servido_poblacion NULLS LAST''', provincia, tipo, provincia, provincia)
    if datos.empty:
        st.info('No hay distritos con estos filtros.')
        return
    # log2: la mitad de lo esperado y el doble quedan igual de lejos del 1.
    datos['color'] = [color(math.log2(i) / 1.5 if i > 0 else -1) for i in datos['indice_servicio']]
    datos['texto'] = [f'{f.nombre_distrito}\nÍndice {miles(f.indice_servicio, 2)}\n'
                      f'Reales {miles(f.viajes_reales)} · Esperados {miles(f.viajes_estimados)}'
                      + ('\nAtípico: fuera del ranking' if f.atipico else '') for f in datos.itertuples()]

    mapa, ranking = st.columns([3, 2])
    with mapa:
        mapa_zonas(datos, provincia)
        st.caption('Rojo: menos viajes de lo esperado. Gris: lo esperado. Azul: más de lo esperado.')
    normales = datos[~datos['atipico'].astype(bool)]
    with ranking:
        st.subheader('Zonas a revisar primero')
        st.dataframe(pd.DataFrame({
            'Distrito': normales['nombre_distrito'],
            'Índice': normales['indice_servicio'].map(lambda x: miles(x, 2)),
            'Población': normales['poblacion'].map(miles)}).head(15), hide_index=True)
        st.caption('El orden pesa más donde vive más gente.')

    st.subheader('¿Por qué sale así un distrito?')
    etiquetas = dict(zip(normales['distrito_id'], normales['nombre_distrito']))
    if not etiquetas:
        return
    distrito = int(st.selectbox('Distrito', list(etiquetas), format_func=etiquetas.get))
    ficha = normales.set_index('distrito_id').loc[distrito]
    propio, esperado = ficha['viajes_reales'] / ficha['poblacion'], ficha['viajes_estimados'] / ficha['poblacion']
    uno, dos, tres = st.columns(3)
    uno.metric('Viajes por habitante y día', miles(propio, 2))
    dos.metric('En sus 100 parecidos (mediana)', miles(esperado, 2))
    tres.metric('Índice', miles(ficha['indice_servicio'], 2), f'{miles(100 * (ficha["indice_servicio"] - 1))} %')

    parecidos = consulta('''
        SELECT p.puesto, z.nombre_distrito, z.poblacion, z.renta_neta_media_persona_eur AS renta,
               z.habitantes_km2, s.viajes_reales / s.poblacion AS viajes_persona
        FROM gold.gold_distritos_parecidos p
        JOIN gold.gold_desajuste_distritos s ON s.distrito_id = p.parecido_id AND s.tipo_dia = p.tipo_dia
        JOIN gold.gold_zonas z ON z.distrito_id = p.parecido_id
        WHERE p.distrito_id = ? AND p.tipo_dia = ? ORDER BY p.puesto''', distrito, tipo)
    grafico, lista = st.columns([3, 2])
    with grafico:
        barras = alt.Chart(parecidos).mark_bar(color=GRIS).encode(
            x=alt.X('viajes_persona:Q', bin=alt.Bin(maxbins=25), title='Viajes por habitante y día'),
            y=alt.Y('count():Q', title='Número de distritos parecidos'))
        lineas = alt.Chart(pd.DataFrame({'x': [propio, esperado], 'Línea': ['Este distrito', 'Mediana de los parecidos']})
                           ).mark_rule(strokeWidth=3).encode(
            x='x:Q', color=alt.Color('Línea:N', legend=alt.Legend(orient='top', title=None), scale=alt.Scale(
                domain=['Este distrito', 'Mediana de los parecidos'], range=[NARANJA, AZUL])))
        st.altair_chart((barras + lineas).properties(height=300))
        st.caption('Cada barra cuenta distritos parecidos. Si la línea naranja queda a la izquierda, '
                   'aquí la gente se mueve menos que en ellos.')
    with lista:
        st.write('**Los 8 que más se le parecen**')
        primeros = parecidos.head(8)
        st.dataframe(pd.DataFrame({
            'Distrito': primeros['nombre_distrito'],
            'Viajes/hab.': primeros['viajes_persona'].map(lambda x: miles(x, 2)), 'Población': primeros['poblacion'].map(miles),
            'Renta (€)': primeros['renta'].map(miles), 'Hab./km²': primeros['habitantes_km2'].map(miles)}), hide_index=True)
    como_se_calcula('''
- **Mapa y ranking:** cada distrito se compara con los 100 que más se le parecen en población, renta, densidad y demanda cercana. Índice = viajes reales ÷ los que haría si su gente se moviera como la de los parecidos.
- Los viajes dentro del propio distrito no cuentan. Por eso las ciudades que son un solo distrito, como Teruel, salen peor de lo que están.
- Las zonas con 0 viajes son falta de muestra del MITMA y quedan fuera del ranking.
- **No demuestra que falte un tren o un autobús**: los datos no dicen el medio de transporte. Señala dónde mirar.
- La renta mide dónde vive la gente, no dónde trabaja. Un polígono industrial puede salir azul por eso.''')


# ---------------------------------------------------------------------------------------------
# 3. Lluvia
# ---------------------------------------------------------------------------------------------
def pagina_lluvia():
    st.title('¿Nos movemos menos cuando llueve?')
    st.write('Comparamos, **el mismo día**, los distritos donde llovió con los que no. '
             'Cada uno se mide contra su propio día normal.')
    exigir('python scripts/lake.py gold', 'gold_lluvia_mismo_dia')
    datos = consulta('SELECT * FROM gold.gold_lluvia_mismo_dia WHERE diferencia_puntos IS NOT NULL ORDER BY fecha')
    if datos.empty:
        st.info('Ningún día tiene a la vez distritos con lluvia y distritos secos.')
        return
    dias = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
    datos['fecha'] = pd.to_datetime(datos['fecha'])
    datos['dia'] = [f'{dias[f.dayofweek]} {f:%d/%m}' for f in datos['fecha']]
    menos = int((datos['diferencia_puntos'] < 0).sum())
    uno, dos = st.columns(2)
    uno.metric('Días en que se movieron menos donde llovió', f'{menos} de {len(datos)}')
    dos.metric('Diferencia en un día mediano', f'{miles(datos["diferencia_puntos"].median(), 1)} puntos')

    datos['signo'] = ['Menos viajes donde llovió' if d < 0 else 'Más viajes donde llovió' for d in datos['diferencia_puntos']]
    st.altair_chart(alt.Chart(datos).mark_bar(size=45).encode(
        x=alt.X('dia:N', title=None, sort=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y('diferencia_puntos:Q', title='Lluvia menos seco (puntos)'),
        color=alt.Color('signo:N', title=None, legend=alt.Legend(orient='top', labelLimit=0), scale=alt.Scale(
            domain=['Menos viajes donde llovió', 'Más viajes donde llovió'], range=[NARANJA, AZUL])),
        tooltip=[alt.Tooltip('dia:N', title='Día'), alt.Tooltip('diferencia_puntos:Q', title='Diferencia', format='.1f')],
    ).properties(height=320))
    st.dataframe(pd.DataFrame({
        'Día': datos['dia'], 'Distritos con lluvia': datos['distritos_lluvia'], 'Distritos secos': datos['distritos_seco'],
        'Con lluvia, frente a lo normal': datos['lluvia_pct'].map(lambda x: f'{miles(x, 1)} %'),
        'Secos, frente a lo normal': datos['seco_pct'].map(lambda x: f'{miles(x, 1)} %'),
        'Diferencia (puntos)': datos['diferencia_puntos'].map(lambda x: miles(x, 1))}), hide_index=True)
    if len(datos) < 30:
        st.warning(f'Solo hay {len(datos)} días con lluvia en algún sitio. El efecto es pequeño y hay que '
                   'confirmarlo con más meses.')
    como_se_calcula('''
- Un día cuenta como lluvioso desde **1 mm**. La lluvia de cada distrito es la de la estación de AEMET más cercana con datos.
- «Normal» es la mediana de viajes de ese mismo distrito en días del mismo tipo (laborable o fin de semana).
- Se compara dentro del mismo día para no confundir la lluvia con que sea sábado o domingo.
- AEMET mide la lluvia de 07 h a 07 h y los viajes van de 00 h a 24 h, así que hay un pequeño desfase.
- Es una asociación, no una prueba: la lluvia cae por regiones y allí podía pasar otra cosa ese día.''')


# ---------------------------------------------------------------------------------------------
# Renta
# ---------------------------------------------------------------------------------------------
def pagina_renta():
    st.title('¿Se mueve más la gente donde hay más renta?')
    st.write('Ordenamos los distritos de menos a más renta y los partimos en cinco grupos iguales.')
    exigir('python scripts/lake.py gold', 'gold_renta_movilidad')
    tipo = st.selectbox('Tipo de día', ['laborable', 'no_laborable'], format_func=TIPOS.get)
    datos = consulta('''
        SELECT grupo_renta, count(*) AS distritos, min(renta_eur) AS desde, max(renta_eur) AS hasta,
               quantile_cont(viajes_habitante, 0.25) AS p25, median(viajes_habitante) AS mediana,
               quantile_cont(viajes_habitante, 0.75) AS p75
        FROM gold.gold_renta_movilidad WHERE tipo_dia = ? GROUP BY grupo_renta ORDER BY grupo_renta''', tipo)
    if len(datos) < 5:
        st.info('No hay distritos suficientes de este tipo de día.')
        return
    nombres = ['1 · menos renta', '2', '3', '4', '5 · más renta']
    datos['grupo'] = [nombres[g - 1] for g in datos['grupo_renta']]
    pobre, rico = datos['mediana'].iloc[0], datos['mediana'].iloc[-1]
    uno, dos, tres = st.columns(3)
    uno.metric('Menos renta: viajes por habitante', miles(pobre, 2))
    dos.metric('Más renta: viajes por habitante', miles(rico, 2))
    tres.metric('Diferencia', f'{100 * (rico / pobre - 1):+.0f} %')

    base = alt.Chart(datos).encode(x=alt.X('grupo:N', title='Grupo de renta', sort=nombres, axis=alt.Axis(labelAngle=0)))
    barras = base.mark_bar(color=AZUL, size=60).encode(
        y=alt.Y('mediana:Q', title='Viajes por habitante y día'),
        tooltip=[alt.Tooltip('mediana:Q', title='Mediana', format='.2f'), alt.Tooltip('desde:Q', title='Renta desde (€)', format=',.0f'),
                 alt.Tooltip('hasta:Q', title='Renta hasta (€)', format=',.0f'), alt.Tooltip('distritos:Q', title='Distritos')])
    rango = base.mark_rule(color='#1f2733', strokeWidth=2).encode(y='p25:Q', y2='p75:Q')
    st.altair_chart((barras + rango).properties(height=320))
    st.caption('La barra es la mediana. La línea negra va del 25 % al 75 % de los distritos: hay mucha variedad en cada grupo.')

    st.subheader('¿No será porque en las ciudades hay más renta?')
    st.write('Lo comprobamos por separado en zonas poco, medio y muy densas. En cada una, de menos a más renta:')
    densidad = consulta('''
        SELECT grupo_densidad, tercio, median(viajes_habitante) AS mediana
        FROM (SELECT *, ntile(3) OVER (PARTITION BY grupo_densidad ORDER BY renta_eur) AS tercio
              FROM gold.gold_renta_movilidad WHERE tipo_dia = ?)
        GROUP BY ALL ORDER BY ALL''', tipo)
    zonas, rentas = ['Poco densas', 'Intermedias', 'Muy densas'], ['Menos renta', 'Renta media', 'Más renta']
    densidad['zona'] = [zonas[g - 1] for g in densidad['grupo_densidad']]
    densidad['renta'] = [rentas[g - 1] for g in densidad['tercio']]
    st.altair_chart(alt.Chart(densidad).mark_bar().encode(
        x=alt.X('zona:N', title=None, sort=zonas, axis=alt.Axis(labelAngle=0)), xOffset=alt.XOffset('renta:N', sort=rentas),
        y=alt.Y('mediana:Q', title='Viajes por habitante y día'),
        color=alt.Color('renta:N', title=None, sort=rentas, legend=alt.Legend(orient='top'),
                        scale=alt.Scale(domain=rentas, range=['#a9c9f3', '#5b9be8', '#1a5fb0'])),
        tooltip=[alt.Tooltip('zona:N', title='Zona'), alt.Tooltip('renta:N', title='Renta'),
                 alt.Tooltip('mediana:Q', title='Viajes por habitante', format='.2f')]).properties(height=300))
    como_se_calcula('''
- La renta es la **renta neta media por persona** del INE en cada distrito, en 2023.
- Viajes por habitante = viajes que salen del distrito, con los internos, entre su población.
- También cuentan los viajes de gente que no vive allí. En zonas de oficinas o comercio eso sube la cifra.
- Son datos de distritos, no de personas: no podemos decir que alguien viaje más por ganar más.''')


# ---------------------------------------------------------------------------------------------
# 4. Latido
# ---------------------------------------------------------------------------------------------
def pagina_latido():
    st.title('¿Qué zonas se llenan y cuáles se vacían?')
    st.write('Mueve la hora. En azul, zonas que han ganado gente desde medianoche. En rojo, las que la han perdido.')
    exigir('python scripts/lake.py gold', 'gold_latido', 'gold_zonas')
    izquierda, centro, derecha = st.columns(3)
    with izquierda:
        provincia = elegir_provincia('prov_latido', inicial=46)
    tipos = consulta('SELECT DISTINCT tipo_dia FROM gold.gold_latido ORDER BY 1')['tipo_dia'].tolist()
    with centro:
        tipo = st.selectbox('Tipo de día', tipos, format_func=lambda t: TIPOS.get(t, t))
    with derecha:
        hora = st.slider('Hora', 0, 23, 11, format='%d h')

    datos = consulta('''
        SELECT l.distrito_id, z.nombre_distrito, z.poblacion, l.saldo_acumulado, l.saldo_por_1000_hab,
               z.lon, z.lat, CASE WHEN ? <> 0 THEN z.geojson END AS geojson
        FROM gold.gold_latido l JOIN gold.gold_zonas z ON z.distrito_id = l.distrito_id
        WHERE l.tipo_dia = ? AND l.hora = ? AND (? = 0 OR z.codigo_provincia = ?)
          AND l.saldo_por_1000_hab IS NOT NULL
        ORDER BY l.saldo_por_1000_hab DESC''', provincia, tipo, hora, provincia, provincia)
    if datos.empty:
        st.info('No hay distritos con estos filtros.')
        return
    # Raíz cuadrada: sin ella, unos pocos distritos extremos dejarían el resto en gris.
    datos['color'] = [color(math.copysign(math.sqrt(abs(v) / 500), v)) for v in datos['saldo_por_1000_hab']]
    datos['texto'] = [f'{f.nombre_distrito}\n{miles(f.saldo_por_1000_hab)} por cada 1.000 habitantes\n'
                      f'Saldo: {miles(f.saldo_acumulado)} viajes' for f in datos.itertuples()]
    mapa, listas = st.columns([3, 2])
    with mapa:
        mapa_zonas(datos, provincia)
    with listas:
        for titulo, filas in (('Más se llenan', datos.head(6)), ('Más se vacían', datos.tail(6).iloc[::-1])):
            st.subheader(titulo)
            st.dataframe(pd.DataFrame({
                'Distrito': filas['nombre_distrito'],
                'Por 1.000 hab.': filas['saldo_por_1000_hab'].map(miles)}), hide_index=True)

    etiquetas = dict(zip(datos['distrito_id'], datos['nombre_distrito']))
    distrito = st.selectbox('Ver un distrito durante todo el día', list(etiquetas), format_func=etiquetas.get)
    dia = consulta('SELECT hora, saldo_por_1000_hab AS saldo FROM gold.gold_latido '
                   'WHERE distrito_id = ? AND tipo_dia = ? ORDER BY hora', int(distrito), tipo)
    pico = dia.loc[dia['saldo'].abs().idxmax()]
    signo = 'más' if pico['saldo'] > 0 else 'menos'
    st.write(f'**{etiquetas[distrito]}**, a las **{int(pico["hora"])} h**: desde medianoche han entrado '
             f'**{miles(abs(pico["saldo"]))}** viajes {signo} de los que han salido, por cada 1.000 habitantes.')
    st.altair_chart(alt.Chart(dia).mark_area(line={'color': AZUL}, color=AZUL, opacity=0.25).encode(
        x=alt.X('hora:Q', title='Hora', scale=alt.Scale(domain=[0, 23])),
        y=alt.Y('saldo:Q', title='Saldo por 1.000 habitantes'),
        tooltip=[alt.Tooltip('hora:Q', title='Hora'), alt.Tooltip('saldo:Q', title='Saldo', format=',.0f')],
    ).properties(height=260))
    como_se_calcula('''
- Saldo = viajes que entran menos viajes que salen, sumados desde las 00 h. Los viajes internos no cuentan.
- Se divide entre la población para poder comparar distritos grandes y pequeños.
- Son viajes contados por su hora de salida. No es la población exacta que hay a cada hora.''')


# ---------------------------------------------------------------------------------------------
PAGINAS = {'Latido de la ciudad': pagina_latido, 'Día típico': pagina_dia_tipico,
           'Dónde falta transporte': pagina_desajuste, 'Renta y movilidad': pagina_renta,
           'Efecto de la lluvia': pagina_lluvia}


def main():
    st.set_page_config(page_title='Movilidad en España', layout='wide')
    pagina = st.sidebar.radio('Pregunta', list(PAGINAS))
    st.sidebar.caption('Datos: MITMA, INE, AEMET y BOE. Grupo 10.')
    if version_lake() is None:
        st.error('No encuentro el lake. Carga antes Bronce, Silver y Gold (ver README).')
        st.stop()
    PAGINAS[pagina]()


if __name__ == '__main__':
    main()
