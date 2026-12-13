CREATE TABLE IF NOT EXISTS silver.silver_meteorologia (
    distrito_id INT, fecha DATE, temperatura_media_c DOUBLE, precipitacion_mm DOUBLE
);
ALTER TABLE silver.silver_meteorologia DROP COLUMN IF EXISTS estacion_temperatura;
ALTER TABLE silver.silver_meteorologia DROP COLUMN IF EXISTS distancia_temperatura_m;
ALTER TABLE silver.silver_meteorologia DROP COLUMN IF EXISTS estacion_precipitacion;
ALTER TABLE silver.silver_meteorologia DROP COLUMN IF EXISTS distancia_precipitacion_m;
ALTER TABLE silver.silver_meteorologia DROP COLUMN IF EXISTS precipitacion_inapreciable;
COMMENT ON TABLE silver.silver_meteorologia IS 'Mediciones AEMET de la estación más cercana por variable y día; distancia esférica al centroide';

-- Coordenadas del inventario AEMET en grados, minutos, segundos y hemisferio.
CREATE OR REPLACE TEMP TABLE estaciones AS
WITH grados AS (
    SELECT indicativo,
           (substr(longitud, 1, 2)::INT + substr(longitud, 3, 2)::INT / 60 + substr(longitud, 5, 2)::INT / 3600)
               * CASE WHEN right(longitud, 1) = 'W' THEN -1 ELSE 1 END AS lon,
           (substr(latitud, 1, 2)::INT + substr(latitud, 3, 2)::INT / 60 + substr(latitud, 5, 2)::INT / 3600)
               * CASE WHEN right(latitud, 1) = 'S' THEN -1 ELSE 1 END AS lat
    FROM bronze.estaciones_aemet
    WHERE regexp_full_match(latitud, '[0-9]{2}[0-5][0-9][0-5][0-9][NS]')
      AND regexp_full_match(longitud, '[0-9]{2}[0-5][0-9][0-5][0-9][EW]')
)
SELECT indicativo, ST_Point(lon, lat) AS punto FROM grados WHERE abs(lat) <= 90;

SELECT error('Indicativo AEMET repetido con coordenadas válidas')
FROM estaciones GROUP BY indicativo HAVING count(*) > 1 LIMIT 1;

CREATE OR REPLACE TEMP TABLE observaciones AS
WITH numeros AS (
    SELECT indicativo, fecha::DATE AS fecha,
           TRY_CAST(replace(tmed, ',', '.') AS DOUBLE) AS temperatura,
           CASE WHEN prec = 'Ip' THEN 0.0 ELSE TRY_CAST(replace(prec, ',', '.') AS DOUBLE) END AS lluvia
    FROM bronze.observaciones_aemet WHERE fecha::DATE IN ($fechas)
)
SELECT indicativo, fecha, CASE WHEN temperatura BETWEEN -50 AND 50 THEN temperatura END AS temperatura,
       CASE WHEN lluvia >= 0 AND isfinite(lluvia) THEN lluvia END AS lluvia
FROM numeros;

-- Se calcula una sola vez por estación y distrito en cada ejecución.
CREATE OR REPLACE TEMP TABLE distancias_aemet AS
WITH centroides AS (
    SELECT distrito_id, ST_Transform(centroide, 'EPSG:25830', 'OGC:CRS84', always_xy := true) AS punto
    FROM silver.silver_distritos WHERE codigo_provincia <> 0 AND centroide IS NOT NULL
)
SELECT d.distrito_id, e.indicativo, ST_Distance_Sphere(d.punto, e.punto) AS metros
FROM centroides d CROSS JOIN estaciones e
SEMI JOIN observaciones o USING (indicativo);

DELETE FROM silver.silver_meteorologia WHERE fecha IN ($fechas);

-- Para cada variable gana la estación con dato válido más cercana.
-- Si dos estaciones están a la misma distancia, decide el indicativo.
INSERT INTO silver.silver_meteorologia BY NAME
WITH candidatas AS (
    SELECT d.distrito_id, o.*,
           struct_pack(distancia := d.metros, indicativo := o.indicativo) AS prioridad
    FROM distancias_aemet d
    JOIN observaciones o USING (indicativo)
), seleccion AS (
    SELECT distrito_id, fecha,
           arg_min(temperatura, prioridad) AS temperatura_media_c,
           arg_min(lluvia, prioridad) AS precipitacion_mm
    FROM candidatas
    GROUP BY distrito_id, fecha
)
SELECT d.distrito_id, f.fecha, s.temperatura_media_c, s.precipitacion_mm
FROM silver.silver_distritos d
CROSS JOIN (SELECT DISTINCT fecha FROM observaciones) f
LEFT JOIN seleccion s ON s.distrito_id = d.distrito_id AND s.fecha = f.fecha
WHERE d.codigo_provincia <> 0;
