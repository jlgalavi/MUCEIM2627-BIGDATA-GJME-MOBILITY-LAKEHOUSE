# Diseño de Gold

Gold responde tres preguntas del diseño draw.io: cómo es un día típico de movilidad,
dónde se separa la demanda observada de la esperada y cómo se asocia la lluvia con
los viajes. Este documento define la implementación. La prueba local dispone del
9 al 15 de marzo de 2023. Los resultados anuales quedan sujetos a la cobertura real.

El cálculo usa las seis tablas de [Silver](silver.md). Para interpretar la cobertura
puede consultar `bronze.distritos_descartados` y los resúmenes de `control`. Las
fuentes y el proceso de carga están en [Bronze](bronze.md).

## Tablas propuestas

| Tabla del diseño | Una fila por | Construcción |
|---|---|---|
| `gold_zonas` | Distrito español y año | Une distritos, demografía y economía por ID y año. Conserva códigos, nombres, población, renta y nivel de imputación. Genera el GeoJSON en Gold a partir del polígono Bronze enlazado por código MITMA. Calcula la densidad cuando el área es positiva y la renta residencial agregada estimada como población × renta por persona. |
| `gold_dia_distrito` | Distrito español y fecha | Suma salidas y llegadas por separado desde los viajes horarios. Une meteorología por distrito y fecha y calendario por provincia y fecha. Calcula `llueve` y `tipo_dia` y marca avisos MITMA. |
| `gold_dias_clustering` | Fecha del periodo de análisis nacional | Guarda el total, las proporciones horarias `pct_h00` a `pct_h23`, el tipo de día, la etiqueta del clúster y su distancia al centro. La meteorología diaria es contexto opcional. |
| `gold_clusters_resumen` | Clúster del periodo | Promedia las curvas horarias, cuenta los días por tipo y recoge viajes medios y hora punta. |
| `gold_gravedad_pares` | Par de distritos españoles y periodo del modelo | Guarda distancia, días comparables, viajes diarios observados y esperados y su cociente. |
| `gold_brechas_infraestructura` | Distrito de origen y periodo del modelo | Suma los viajes esperados y observados del mismo conjunto de pares, calcula la diferencia y ordena los distritos. En la web, presenta el resultado como **brecha de demanda estimada**. |
| `gold_efecto_lluvia` | Provincia, tipo de día, condición de lluvia y periodo | Cuenta distrito-días comparables, calcula la media de salidas y compara con el grupo seco de la misma provincia y tipo de día. |

La primera versión puede generar las tablas para un único periodo configurable.
Registra inicio y fin, días disponibles y parámetros del cálculo. Si se conservan
varias ejecuciones en las mismas tablas, añade el periodo a las claves de los
resultados que dependen de él. Un ID de clúster es local a su entrenamiento.

## Cobertura y agregaciones

- Deriva los días de viajes disponibles del catálogo y comprueba el intervalo
  solicitado. Denominadores y medias usan días observados y comparables.
  Un informe de siete días se presenta como semanal.
- Distingue un día ausente, un distrito señalado por MITMA y la ausencia de
  un registro OD en un día con cobertura. Solo usa cero donde el indicador
  represente ausencia de viajes **publicados** y el día y la zona tengan
  cobertura suficiente. Una advertencia de falta de muestra no es un cero.
  Si el lote de avisos falta, indica cobertura de calidad desconocida.
- Clasifica un día local con `silver_festivos` por distrito y fecha. Deriva
  el fin de semana de la fecha y da prioridad al festivo confirmado. Marca
  como indeterminados los casos de `requiere_territorio` en
  `bronze.calendario_festivos`, unidos por provincia y fecha.
  Para la etiqueta nacional, usa las fiestas nacionales no sustituibles
  (`marca_boe = '*'`). Si se quiere incluir una fiesta sustituible, exige
  confirmación en todas las jurisdicciones contempladas.
- Para municipio o GAU, traduce ambos extremos del viaje con `silver_distritos`
  y suma por código. Conserva los flujos internos. Al agregar indicadores, suma
  numeradores y denominadores antes de calcular ratios. Pondera la renta media por
  población. Agrupa por código, no por el texto del nombre.
- Los flujos publicados a zonas extranjeras pueden contar en el perfil nacional
  como viajes con al menos un extremo español. Identifica el ámbito en la salida.
  El modelo de gravedad propuesto se limita a pares internos españoles.

## Implementación por pregunta

1. **Días típicos.** Suma viajes por fecha y hora y divide cada hora por el
   total del día. Completa con cero las horas sin registros en días cubiertos
   y deja fuera los días sin total válido. Prueba k-means con semilla fija.
   El diagrama sugiere usar entre tres y cinco clústeres. La semana sirve
   para probar el flujo y las curvas, y el modelo se interpreta cuando hay
   suficientes fechas representativas. El mapa puede consultar Silver para
   calcular los flujos horarios medios de los días de un clúster sin
   duplicar las matrices en Gold.
2. **Demanda esperada.** Usa `P_origen × E_destino / distancia_km²` como base.
   Para estas primeras pruebas, `E` es la renta residencial agregada estimada.
   Etiqueta la variable como tal y evita llamarla PIB o equipararla con puestos
   de trabajo del destino. Usa distancia geodésica entre centroides. El diseño
   propone `0,5 × √(superficie_km2/π)` para viajes internos. Aplica esa
   aproximación solo si hay una superficie válida y documenta los demás casos
   de distancia cero o ausente. Estima un factor `k` común como la suma
   observada dividida por la suma de las bases en los pares de calibración,
   con viajes diarios calculados sobre los mismos días comparables. Versiona
   ámbito, exclusiones y parámetros. La brecha es esperado menos observado
   y el cociente se calcula con denominador positivo. El umbral 0,5 del
   diagrama puede usarse como parámetro descriptivo. Una brecha por sí sola
   no demuestra carencia de infraestructura.
3. **Lluvia.** Usa el umbral inicial del diagrama, `precipitacion_mm >= 1`.
   Las mediciones ausentes quedan sin clasificar. Compara los días lluviosos
   con los secos dentro de cada provincia y tipo de día. Publica el número de
   distrito-días por grupo. Si falta referencia seca o su media es cero,
   la variación queda sin determinar. El resultado mide una asociación.

## Mapa y orden de entrega

1. Implementa `gold_zonas` y `gold_dia_distrito` para la semana. Comprueba
   claves, totales de salidas y llegadas, días sin datos y casos sin
   correspondencia. Para salidas y llegadas define si el otro extremo
   puede ser extranjero y comprueba por separado cada total.
2. Ejecuta las tres preguntas en la semana como prueba. Valida que las
   24 proporciones de cada día sumen uno, que los rankings usen los mismos
   pares y días que el modelo, y que lluvia muestre el tamaño de muestra.
   Mide el coste del modelo antes de ampliar su conjunto de pares.
3. Genera el contorno del mapa en `gold_zonas` uniendo
   `silver_distritos.codigo_distrito_mitma` con `bronze.zonificacion_distritos.ID`.
   Interpreta el WKT en EPSG:25830, repara si hace falta, conserva sus partes
   poligonales, transforma a WGS 84 en orden longitud, latitud y comprueba la
   geometría antes de serializarla a GeoJSON. Deja sin geometría las zonas sin
   contorno utilizable. Haz que el mapa seleccione región, nivel y fechas. La selección de un
   polígono puede resolverse por intersección con el GeoJSON del distrito.
   En la primera versión, incluye zonas enteras seleccionadas y explica
   ese criterio. Para consultar flujos entre dos zonas o por franja horaria
   usa los hechos Silver con esos filtros. Las capas de gravedad y
   clústeres muestran el periodo con el que fueron calculadas.
4. Amplía la carga a 2023 por etapas. Comprueba los huecos antes de
   publicar resultados anuales y evita materializar combinaciones de
   distrito, fecha, hora y nivel que no use el mapa.

## Ajustes de la página GOLD del draw.io

Conserva las siete cajas. Une `silver_festivos` por distrito y fecha y consulta
las excepciones del calendario Bronze por provincia y fecha. Añade a `gold_zonas` el GeoJSON
para el mapa, el año y el nivel de renta. Cambia `actividad_economica_eur`
por `renta_residencial_agregada_estimada_eur`. En lluvias, cobertura y
calendario admite los estados desconocidos descritos arriba. En gravedad,
sustituye el divisor fijo 365 por días comparables y documenta la distancia
geodésica, el alcance de pares y el periodo del cálculo.
