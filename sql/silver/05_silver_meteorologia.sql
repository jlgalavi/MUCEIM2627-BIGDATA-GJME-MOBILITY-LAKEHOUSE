-- silver.silver_meteorologia
-- Una fila por distrito español y día: temperatura media y lluvia.
-- AEMET mide en estaciones, no en distritos: a cada distrito se le da el dato de la
-- estación más cercana a su centroide que haya medido ese día.

-- Estaciones. AEMET da latitud y longitud como GGMMSS + hemisferio ('402456N').
-- Se pasa a grados decimales y luego a UTM 30N, el mismo sistema que los centroides,
-- para que las distancias salgan en metros.
CREATE OR REPLACE TEMP TABLE estaciones AS
WITH grados AS (
    SELECT indicativo,
           (substr(longitud, 1, 2)::INT + substr(longitud, 3, 2)::INT / 60 + substr(longitud, 5, 2)::INT / 3600)
               * CASE WHEN right(longitud, 1) = 'W' THEN -1 ELSE 1 END AS lon,
           (substr(latitud, 1, 2)::INT + substr(latitud, 3, 2)::INT / 60 + substr(latitud, 5, 2)::INT / 3600)
               * CASE WHEN right(latitud, 1) = 'S' THEN -1 ELSE 1 END AS lat
    FROM bronze.estaciones_aemet
)
SELECT indicativo,
       ST_Transform(ST_Point(lon, lat), 'EPSG:4326', 'EPSG:25830', always_xy := true) AS punto
FROM grados;

-- Observaciones. AEMET usa coma decimal; 'Ip' es lluvia inapreciable (= 0).
-- Los valores imposibles se quedan en NULL: temperatura fuera de [-50, 50] o lluvia negativa.
CREATE OR REPLACE TEMP TABLE observaciones AS
WITH numeros AS (
    SELECT indicativo,
           fecha::DATE AS fecha,
           TRY_CAST(replace(tmed, ',', '.') AS DOUBLE) AS temperatura,
           CASE WHEN prec = 'Ip' THEN 0.0 ELSE TRY_CAST(replace(prec, ',', '.') AS DOUBLE) END AS lluvia
    FROM bronze.observaciones_aemet
)
SELECT indicativo, fecha,
       CASE WHEN temperatura BETWEEN -50 AND 50 THEN temperatura END AS temperatura,
       CASE WHEN lluvia >= 0 THEN lluvia END AS lluvia
FROM numeros;

-- Cada distrito contra cada estación que midió ese día, con la distancia entre ellos.
-- arg_min(valor, distancia) = el valor de la fila con la distancia más pequeña.
-- El FILTER hace que solo cuenten las estaciones que sí tienen ese dato: la temperatura
-- y la lluvia pueden venir de estaciones distintas.
CREATE OR REPLACE TABLE silver.silver_meteorologia AS
SELECT d.distrito_id,
       o.fecha,
       arg_min(o.temperatura, ST_Distance(d.centroide, e.punto)) FILTER (WHERE o.temperatura IS NOT NULL) AS temperatura_media_c,
       arg_min(o.lluvia,      ST_Distance(d.centroide, e.punto)) FILTER (WHERE o.lluvia IS NOT NULL)      AS precipitacion_mm
FROM silver.silver_distritos d
CROSS JOIN observaciones o
JOIN estaciones e ON e.indicativo = o.indicativo
WHERE d.codigo_provincia <> 0  -- AEMET solo cubre España
GROUP BY d.distrito_id, o.fecha
ORDER BY d.distrito_id, o.fecha;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE silver.silver_meteorologia IS 'Tiempo de cada distrito español y día: el de la estación AEMET más cercana que lo midió';
COMMENT ON COLUMN silver.silver_meteorologia.distrito_id IS 'Distrito (silver_distritos)';
COMMENT ON COLUMN silver.silver_meteorologia.fecha IS 'Día';
COMMENT ON COLUMN silver.silver_meteorologia.temperatura_media_c IS 'Temperatura media del día en grados C';
COMMENT ON COLUMN silver.silver_meteorologia.precipitacion_mm IS 'Lluvia del día en mm (inapreciable = 0)';
