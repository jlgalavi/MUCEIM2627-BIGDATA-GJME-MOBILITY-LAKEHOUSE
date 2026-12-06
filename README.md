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
| bronze | Los ficheros originales tal cual, todo como texto | `sql/bronze/` |
| silver | Modelo en estrella del diseño SILVER_3 del draw.io: tipos correctos, sin NULL, todo cuelga de `silver_distritos` | `sql/silver/` |
| gold | Tablas para el dashboard (pendiente) | |

Cada tabla tiene su fichero `.sql` comentado. `scripts/lake.py` solo los ejecuta en orden.
Lo que silver deja fuera se apunta en la tabla `control.descartes`, con el motivo y cuánto es.

```
config/lake.toml        fechas, carpeta de datos y carpeta del lake
scripts/lake.py         descargar, bronze, silver, comprobar, ui
scripts/web.py          web local para consultar el lake (web/index.html)
scripts/setup.sh        prepara el entorno de Python
sql/bronze/*.sql        una tabla bronze por fichero
sql/silver/*.sql        una tabla silver por fichero, numerados en el orden en que se cargan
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
  ine/65032.csv             población por sección censal
  ine/30824.csv             renta por sección censal
  aemet/inventario_estaciones.json
  aemet/observaciones_diarias_20230309_20230315.json
  calendario/calendario_provincias_2023.csv
```

MITMA e INE se descargan solos (lo que ya está no se vuelve a bajar):

```bash
python scripts/lake.py descargar
```

AEMET y el calendario se copian del Drive del grupo: AEMET necesita clave de la API y el
calendario lo preparamos nosotros.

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
python scripts/lake.py bronze      # unos 3 minutos la primera vez
python scripts/lake.py silver      # unos 15 segundos
python scripts/lake.py comprobar   # todas las reglas tienen que dar 0 fallos
```

Los viajes se cargan día a día. En bronze, un día ya cargado se salta; con `--recargar` se
vuelve a leer y se sustituye. Silver siempre se rehace entera. En ningún caso se duplican filas.

Cada fichero `.sql` va en una transacción: si un control falla (por ejemplo, un viaje con un
distrito que no existe), ese fichero no deja nada a medias.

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

## 5. Tests

```bash
python -m unittest discover tests
```

Crean una carpeta de datos diminuta (3 distritos, un día) con el mismo formato que los
originales y pasan bronze, silver y las reglas sobre ella.

## Decisiones de silver

Están explicadas en el comentario de cada `.sql`. Las principales:

- Las 49 zonas comunales (Bardenas Reales y similares) no entran: no tienen códigos INE ni población.
- Las 117 zonas de Francia y Portugal sí entran, porque hay viajes hacia ellas. Tienen provincia 0 y, como MITMA no publica su nombre, su nombre es su código.
- Los viajes desde o hacia `externo` se descartan: no tienen polígono.
- La renta es una media ponderada por población: primero por secciones; si un distrito no tiene ninguna sección con dato, se usa su distrito INE y, si tampoco, su municipio.
- La meteorología de cada distrito es la de la estación de AEMET más cercana que midió ese día. La temperatura y la lluvia se buscan por separado.
