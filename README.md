# Mobility lakehouse

Lakehouse de movilidad con los datos abiertos del MITMA (viajes entre distritos), el INE
(población y renta), AEMET (meteorología) y el calendario de festivos.
Ahora mismo es la prueba en local: la semana del **9 al 15 de marzo de 2023**.

- **DuckDB** es el motor: lee los ficheros y ejecuta el SQL.
- **DuckLake** es el formato del lake: un catálogo (qué tablas hay y qué versión es la buena)
  más los datos en ficheros Parquet. En local el catálogo es un fichero; más adelante será
  Postgres (Neon) y los Parquet irán a S3.

## Capas

| Capa | Qué hay | Dónde |
|---|---|---|
| bronze | Representación tabular de las fuentes, con valores como texto y geometría WKT | `sql/bronze/` |
| silver | Modelo en estrella basado en SILVER_3, con seis tablas, incluida la geografía en distritos | `sql/silver/` |
| gold | Tablas listas para el análisis: distancias y pregunta 2 (demanda real, modelo gravitacional, desajuste por distrito). Diseño completo en la [Guía de Gold](docs/gold.md) | `sql/gold/` |

Los ficheros `.sql` definen las tablas. `scripts/lake.py` comprueba la identidad de cada lote y
registra su resultado en `control.cargas_bronze`.
Lo que silver deja fuera se apunta en la tabla `control.descartes`, con el motivo y cuánto es.

```
config/lake.toml        fechas, carpeta de datos y carpeta del lake
scripts/lake.py         descargar, bronze, cobertura, silver, gold, comprobar, ui
scripts/calendario_2023.py  genera el calendario provincial a partir del BOE
scripts/graficos.py     gráficos de la pregunta 2 (lee solo de gold)
scripts/web.py          web local para consultar el lake (web/index.html)
scripts/setup.sh        prepara el entorno de Python
sql/bronze/*.sql        una tabla bronze por fichero
sql/silver/*.sql        una tabla silver por fichero, numerados en el orden en que se cargan
sql/gold/*.sql          una tabla gold por fichero, numerados en el orden en que se cargan
sql/consultas/*.sql     consultas guardadas: reglas de silver, descartes, cuadres... (también en la web)
tests/test_lake.py      prueba de punta a punta con datos inventados
tests/test_web.py       la web: consultas de solo lectura, límites y errores
```

## 1. Preparar el entorno

En Ubuntu o WSL2, desde la carpeta del proyecto:

```bash
bash scripts/setup.sh
source .venv/bin/activate
```

Crea `.venv` con Python 3.11.17 y DuckDB, e instala las extensiones `ducklake`, `spatial` y `ui`.

## 2. Datos originales

Van en la carpeta `datos` de `config/lake.toml` (por defecto `../DATA`, fuera del repositorio):

```
DATA/
  mitma/viajes/20230309_Viajes_distritos.csv.gz ...
  mitma/zonificacion/zonificacion_distritos.{shp,shx,dbf,prj,cpg}
  mitma/zonificacion/nombres_distritos.csv
  mitma/zonificacion/relacion_ine_zonificacionMitma.csv
  otras_fuentes/mitma/zonificacion/municipio/nombres_municipios.csv
  otras_fuentes/mitma/zonificacion/gau/nombres_gaus.csv
  validacion/calidad/20230309_distritos_descartados.csv ...
  ine/65032.csv             población por sección censal
  ine/30824.csv             renta por sección censal
  aemet/inventario_estaciones.json
  aemet/observaciones_diarias_20230309_20230315.json
  calendario/boe_2023/{base_provincial.csv,excepciones_territoriales.csv,fuente.json}
```

El comando descarga los viajes distritales, la zonificación y los nombres de distrito,
la relación INE–MITMA y los CSV del INE. Los ficheros existentes se conservan:

```bash
python scripts/lake.py descargar
```

Con `--solo comunes` baja solo lo que vale para todos los días y con `--solo viajes`, los viajes de cada día.
Airflow lo usa para bajar varios días a la vez sin que choquen en los ficheros comunes.

AEMET se obtiene con la API o se copia del Drive del grupo. Genera el calendario a partir
del BOE antes de cargar Bronze.
El procedimiento para generar el calendario está en la [guía de Bronze](docs/bronze.md).

Coloca también los CSV MITMA de nombres de municipio y GAU en las rutas indicadas arriba.
Bronze carga los tres CSV juntos en `bronze.nombres_zonas (nivel, codigo_mitma, nombre)`.
Los tres son obligatorios. Para actualizar la tabla, usa `--fuente nombres_zonas` y, si
cambió algún archivo, `--recargar` tras revisarlo.

Si el INE falla con `CERTIFICATE_VERIFY_FAILED` es porque `www.ine.es` no envía su certificado
intermedio (FNMT «AC Componentes Informáticos»). No desactives la verificación: añade ese
certificado a una copia de los del sistema y úsala solo para descargar.

```bash
curl -sS http://www.cert.fnmt.es/certs/ACCOMP.crt | openssl x509 -inform DER > /tmp/fnmt-accomp.pem
openssl verify -CAfile /etc/ssl/certs/ca-certificates.crt /tmp/fnmt-accomp.pem   # debe decir OK
cat /etc/ssl/certs/ca-certificates.crt /tmp/fnmt-accomp.pem > /tmp/ca-ine.pem
SSL_CERT_FILE=/tmp/ca-ine.pem python scripts/lake.py descargar
```

## 3. Cargar

```bash
python scripts/lake.py bronze
python scripts/lake.py silver
python scripts/lake.py gold        # tablas gold (sql/gold, en orden)
python scripts/lake.py comprobar
```

Bronze carga viajes y calidad por día. Un archivo idéntico se omite si su lote sigue presente.
Si falta el lote, el archivo idéntico permite recuperarlo. Los modificados o preexistentes
sin huella requieren `--recargar`. Cada lote se confirma por separado, así que un comando
con error puede haber cargado otros lotes. Revisa el resumen y `cobertura` antes de ejecutar
Silver, que se actualiza por separado. Sin `--verificar-huellas`, cobertura deja sin
comprobar la coincidencia entre el archivo local y la última carga auditada.

Para autorizar una sustitución concreta, limita las fechas con `--config` y la tabla con
`--fuente`. Consulta las políticas por fuente, el catálogo preexistente y el generador del
calendario en [Consolidación de Bronze](docs/bronze.md).

```bash
python scripts/lake.py bronze --config /tmp/lake-revision.toml --fuente distritos_descartados --recargar
```

El lake queda en `data/lakehouse/`: `catalogo.ducklake` y la carpeta `ficheros/`. Van juntos.

## 4. Consultar

```bash
python scripts/lake.py ui
```

Abre la interfaz de DuckDB en http://localhost:4213, con el lake en solo lectura.

También está la web del grupo, más sencilla, con la lista de tablas y exportación a CSV:

```bash
python scripts/web.py   # http://localhost:8765
```

Las tablas están en los esquemas `bronze`, `silver` y `control` del lake. Con el nombre completo
(`lake.esquema.tabla`) la consulta funciona en las dos; en la web basta con `esquema.tabla`. Por ejemplo:

```sql
SELECT o.nombre_distrito AS origen, d.nombre_distrito AS destino, sum(v.num_viajes) AS viajes
FROM lake.silver.silver_viajes v
JOIN lake.silver.silver_distritos o ON o.distrito_id = v.distrito_origen_id
JOIN lake.silver.silver_distritos d ON d.distrito_id = v.distrito_destino_id
WHERE o.distrito_id <> d.distrito_id
GROUP BY ALL
ORDER BY viajes DESC
LIMIT 10;
```

### Un polígono y unas fechas

Responde a una zona dibujada en WKT (longitud latitud) y un periodo:

```bash
python scripts/poligono.py "POLYGON((-4.6 36.6, -4.3 36.6, -4.3 36.8, -4.6 36.8, -4.6 36.6))" 2023-03-09 2023-03-15
```

Lee el lake de `config/lake.toml`. Airflow carga en otro, `data/lakehouse_airflow`: para leer ese,
añade `--lake data/lakehouse_airflow`. Si faltan días por cargar, avisa de cuáles y responde con los que hay.

## 5. Tests

```bash
python -m unittest discover tests
```

Las pruebas usan datos sintéticos y catálogos temporales para comprobar Bronze, Silver, las
recargas, las consultas guardadas y la web.

## Pregunta 2: ¿dónde falta infraestructura?

Todo se calcula en SQL dentro del lake (`sql/gold/02` a `04`); Python solo dibuja.

| Tabla | Una fila por | Qué tiene |
|---|---|---|
| `gold_demanda_real` | origen, destino, tipo de día | Viajes reales en un día medio laborable / no laborable |
| `gold_gravedad` | origen, destino, tipo de día | Viajes estimados `k·P·E/d²` frente a los reales |
| `gold_desajuste_distritos` | distrito, tipo de día | Índice de servicio (real / esperado según distritos parecidos), atípicos y ranking de peor a mejor servido |

- **Segmentado**: un `k` por tipo de día y banda de distancia (0-2, 2-5, 5-10, 10-25, 25-50, 50-100, 100-300, >300 km).
- **Robusto**: `k` es la mediana de real / (P·E/d²), no mínimos cuadrados. Los atípicos se detectan con la MAD y quedan fuera del ranking.
- **Sin muestra no es cero**: si un distrito no tiene ningún viaje un día, ese día no entra en su media.
- **Comparación justa**: cada distrito se compara con sus 100 distritos más parecidos en población, renta, densidad y demanda cercana (la del modelo gravitacional por habitante). El índice es real / esperado según esos parecidos.
- `P` = población del origen; `E` = renta total del destino (población x renta media), como aproximación de la actividad económica.

Gráficos (necesita `pip install matplotlib`; se guardan en `data/graficos/`):

```bash
python scripts/graficos.py
python scripts/graficos.py --tipo-dia no_laborable
```

## Dashboards

Una app de Streamlit con cinco páginas: latido de la ciudad, día típico, dónde falta transporte,
renta y movilidad, y efecto de la lluvia. Solo lee el lake. Las tablas nuevas están en `sql/gold/05` a `11`, y los
grupos de días (k-means) los guarda `scripts/clustering.py` también en el lake.

```bash
~/.local/bin/uv pip install -r requirements-dashboards.txt
python scripts/lake.py gold
python scripts/clustering.py
streamlit run scripts/dashboard.py   # http://localhost:8501
```

## Decisiones de silver

La [guía de Silver](docs/silver.md) describe las claves y los enlaces de las seis tablas,
los controles de carga y los cambios que deben reflejarse en el draw.io.
