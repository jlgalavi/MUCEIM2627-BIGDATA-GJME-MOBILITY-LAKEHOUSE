# Lake compartido en S3 + Neon

Ahora el lake está en local (`data/lakehouse/`). Para el proyecto tiene que vivir en la nube,
compartido por todo el grupo: es requisito del profesor y da puntos extra.

## Qué va a cada sitio

| En local | Qué es | En la nube |
|---|---|---|
| `data/lakehouse/ficheros/` | Los datos: ficheros Parquet con las filas de cada tabla | **S3** (AWS) |
| `data/lakehouse/catalogo.ducklake` | El catálogo: qué tablas hay, sus columnas, qué Parquet forman cada una y cuál es la versión buena | **Neon** (Postgres) |

- **S3**: almacenamiento de ficheros de Amazon. Barato y sin límite de espacio. Los datos van
  en un *bucket* y se leen con direcciones `s3://bucket/...`.
- **Neon**: Postgres en la nube (capa gratuita, región Frankfurt). DuckLake guarda ahí solo el
  catálogo, que pesa poco. Hace falta Postgres porque varias personas escriben en el mismo lake
  a la vez; un fichero `.ducklake` en un portátil solo lo ve su dueño.
- **DuckDB** sigue siendo el motor y se ejecuta donde lo lances: un portátil ahora, AWS Batch
  más adelante.

## Qué cambia en el código

Solo el `ATTACH` de `conectar()` en `scripts/lake.py`. Los `.sql` de bronze y silver no
cambian: escriben en `lake.` sin saber dónde está.

```sql
-- ahora
ATTACH 'ducklake:data/lakehouse/catalogo.ducklake' AS lake
    (DATA_PATH 'data/lakehouse/ficheros');

-- con S3 + Neon
ATTACH 'ducklake:postgres:host=<host>.neon.tech dbname=<base> user=<usuario> password=<contraseña> sslmode=require' AS lake
    (DATA_PATH 's3://<bucket>/lakehouse/');
```

Las credenciales se leen de un fichero `.env` que no se sube nunca al repo (ya está en
`.gitignore`):

```
NEON_HOST=
NEON_DB=
NEON_USER=
NEON_PASSWORD=
S3_BUCKET=
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_REGION=eu-central-1
```

## Normas del profesor

- **Repo privado** antes de que haya ninguna clave cerca. Si una clave llega a un repo, aunque
  se borre después, se anula y se crea otra.
- **Usuario IAM solo con permisos de S3**, nunca las claves de la cuenta principal (root).
  Se configura con `aws configure`, no con `aws login`.
- **Bucket** con el acceso público bloqueado y el versionado desactivado.
- **Coste**: guardar es casi gratis; lo que se paga es sacar datos de AWS. Nada de `SELECT *`
  sin `LIMIT` sobre tablas grandes desde casa: agregar primero. Más adelante explicará
  AWS Batch y un VPC endpoint para que el cálculo se haga dentro de AWS.
- Todo resultado (también las regresiones de gold) se guarda en el lake, no solo en Python.

## Qué necesitamos de quien lo monte

- [ ] Repo en privado y permiso de escritura para todo el grupo
- [ ] Base de datos en Neon creada: host, nombre de la base y usuario
- [ ] Bucket de S3 creado: nombre y región
- [ ] Un usuario IAM (o una clave) por persona, solo con permisos sobre ese bucket
- [ ] Credenciales repartidas por privado, nunca por el repo ni por el grupo de WhatsApp
- [ ] Prueba: cada uno hace el `ATTACH` y lista las tablas

## Plan de migración

1. Probar el `ATTACH` con un día de viajes y comprobar que `lake.py comprobar` da 0 fallos.
2. Cargar bronze y silver de la semana de prueba (9–15 de marzo de 2023).
3. Ampliar a 3–4 meses. Para eso:
   - silver tiene que saltarse los días ya cargados, como hace bronze;
   - hace falta la clave de la API de AEMET para descargar más días de meteorología.

## Anotaciones

<!-- Dudas, respuestas y decisiones del grupo. Poned quién y cuándo. -->

-
