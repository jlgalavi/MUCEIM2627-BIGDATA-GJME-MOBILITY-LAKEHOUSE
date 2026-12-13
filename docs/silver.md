# Silver de movilidad en 2023

Silver integra las tablas del catálogo Bronze y expone seis tablas. La prueba
con datos reales cubre los siete días del 9 al 15 de marzo de 2023.

| Tabla | Clave lógica | Procedencia y significado |
|---|---|---|
| `silver_distritos` | `distrito_id` y código MITMA único | Zonificación, relación INE–MITMA y nombres por nivel. Incluye nombres y códigos de municipio y GAU, provincia, centroide, superficie y `tipo_zona`. |
| `silver_demografia` | `(distrito_id, anio)` | Suma de población, mujeres y personas de nacionalidad extranjera de las secciones censales enlazadas. |
| `silver_economia` | `(distrito_id, anio)` | `renta_neta_media_persona_eur` y `nivel_renta`. La renta se pondera por población. Se usa el nivel INE de distrito o municipio si falta renta de sección. |
| `silver_meteorologia` | `(distrito_id, fecha)` | `temperatura_media_c` y `precipitacion_mm`. |
| `silver_festivos` | `(distrito_id, fecha)` | Festivos del BOE confirmados por distrito. `tipo_festivo` vale `nacional` o `autonomico`. |
| `silver_viajes` | `(fecha_hora, distrito_origen_id, distrito_destino_id)` | Suma de `num_viajes` sobre los perfiles MITMA. Los dos identificadores enlazan con `silver_distritos`. |

## Cómo unir las tablas

- Une demografía y economía por `distrito_id` y `anio`. Una sección enlaza
  primero por su código INE y, si falta el enlace, por un distrito INE con un
  único destino MITMA documentado. Las personas sin correspondencia se
  contabilizan en `control.descartes`.
- Une meteorología por distrito y fecha. Para cada variable se elige la estación
  más cercana con observación válida. Pueden elegirse estaciones distintas.
  Una observación ausente queda nula y la traza de lluvia de AEMET se convierte
  a 0 mm.
- Une los festivos por distrito y fecha. El fin de semana se deriva de la
  fecha. Para distinguir una fecha no festiva de una excepción territorial
  pendiente, consulta `bronze.calendario_festivos.requiere_territorio` por
  provincia y fecha. El código oficial `marca_boe` se conserva en Bronze.
- Aplica la jerarquía MITMA a cada extremo del viaje para agregar por municipio
  o GAU. Agrupa por código y conserva los viajes internos. La semana se
  contrastó con las matrices oficiales en ambos niveles, descontando `externo`.
- `codigo_provincia = 0` indica ausencia de provincia INE. Usa `tipo_zona` para
  distinguir una zona extranjera de una zona sin relación. Los viajes con
  códigos extranjeros reconocidos pueden figurar en Silver. Las zonas comunales
  quedan en Bronze. Los viajes `externo` se registran en `control.descartes`.
- El centroide y el área plana se calculan en EPSG:25830. El WKT original
  queda en Bronze para generar el GeoJSON del mapa en Gold. Para medir
  distancias nacionales, usa un método geodésico. Para revisar falta de muestra, consulta
  `bronze.distritos_descartados` por código MITMA y fecha.

## Carga y controles

Si la web local está abierta, ciérrala antes de actualizar el catálogo.
La carga convierte los catálogos de la versión anterior al esquema actual:
sustituye `silver_calendario` por `silver_festivos` y retira las columnas
auxiliares de distritos, meteorología y renta. La migración usa el calendario
BOE ya cargado en Bronze y conserva los identificadores de distrito.

```bash
python scripts/lake.py silver
python scripts/lake.py comprobar
```

La carga conserva los identificadores y bloquea cambios de jerarquía que
puedan afectar a los hechos ya asociados. Comprueba los días de viajes antes
de escribir. Reconstruye las referencias, sustituye meteorología para el
intervalo elegido y confirma los viajes en una transacción por día.
`comprobar` revisa claves y referencias. `control.descartes` conserva los
cuadres y avisos que genera Silver.

La migración se probó en una copia del catálogo con los datos del 9 al 15 de
marzo de 2023. Las 26.201 filas de meteorología conservaron sus valores y las
18 comprobaciones del catálogo dieron cero fallos.

## Actualización de la página SILVER_3 del draw.io

- Mantén las seis cajas de la tabla anterior. Dibuja `silver_festivos` por
  distrito y fecha, con un enlace desde el calendario oficial Bronze.
- En `silver_distritos`, añade `nombre_municipio_mitma`,
  `nombre_gau_mitma` y `tipo_zona`. El polígono original queda en Bronze.
- En `silver_meteorologia`, indica que temperatura y lluvia pueden faltar.
  En `silver_economia`, añade `nivel_renta`. Conserva las claves de demografía y viajes.
- Deja `control.descartes` fuera de Silver. La composición municipal se
  consulta desde la relación Bronze. No hacen falta cajas separadas para
  geografía, cobertura, reglas de festivos ni avisos MITMA.
- Marca `PK` y `FK` como relaciones lógicas comprobadas durante la carga.

Consulta [Bronze](bronze.md) para las fuentes y la preparación del calendario
y [Gold](gold.md) para el diseño de los análisis y el mapa.
