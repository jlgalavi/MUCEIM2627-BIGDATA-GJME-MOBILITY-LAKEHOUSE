-- Reglas de silver
-- Diseño SILVER_3. Cada fila es una regla y cuántas filas la incumplen.
-- Todo tiene que dar 0 fallos:
--   clave única     -> no hay dos filas con la misma clave primaria
--   sin NULL        -> columnas obligatorias presentes
--   distrito existe -> todo distrito_id apunta a una fila de silver_distritos

-- silver_distritos
SELECT 'silver_distritos' AS tabla, 'clave única' AS regla,
       count(*) - count(DISTINCT distrito_id) AS fallos
FROM lake.silver.silver_distritos
UNION ALL
SELECT 'silver_distritos', 'sin NULL',
       count(*) FILTER (WHERE distrito_id IS NULL OR codigo_distrito_mitma IS NULL OR nombre_distrito IS NULL
                           OR codigo_municipio_mitma IS NULL OR nombre_municipio_mitma IS NULL
                           OR codigo_gau_mitma IS NULL OR nombre_gau_mitma IS NULL
                           OR codigo_provincia IS NULL)
FROM lake.silver.silver_distritos
UNION ALL
SELECT 'silver_distritos', 'código MITMA único',
       count(*) - count(DISTINCT codigo_distrito_mitma)
FROM lake.silver.silver_distritos

-- silver_demografia
UNION ALL
SELECT 'silver_demografia', 'clave única',
       count(*) - count(DISTINCT (distrito_id, anio))
FROM lake.silver.silver_demografia
UNION ALL
SELECT 'silver_demografia', 'sin NULL',
       count(*) FILTER (WHERE distrito_id IS NULL OR anio IS NULL OR poblacion IS NULL
                           OR poblacion_mujeres IS NULL OR poblacion_extranjera IS NULL)
FROM lake.silver.silver_demografia
UNION ALL
SELECT 'silver_demografia', 'distrito existe', count(*)
FROM lake.silver.silver_demografia
WHERE distrito_id NOT IN (SELECT distrito_id FROM lake.silver.silver_distritos)

-- silver_economia
UNION ALL
SELECT 'silver_economia', 'clave única',
       count(*) - count(DISTINCT (distrito_id, anio))
FROM lake.silver.silver_economia
UNION ALL
SELECT 'silver_economia', 'sin NULL',
       count(*) FILTER (WHERE distrito_id IS NULL OR anio IS NULL OR renta_neta_media_persona_eur IS NULL)
FROM lake.silver.silver_economia
UNION ALL
SELECT 'silver_economia', 'distrito existe', count(*)
FROM lake.silver.silver_economia
WHERE distrito_id NOT IN (SELECT distrito_id FROM lake.silver.silver_distritos)

-- silver_meteorologia
UNION ALL
SELECT 'silver_meteorologia', 'clave única',
       count(*) - count(DISTINCT (distrito_id, fecha))
FROM lake.silver.silver_meteorologia
UNION ALL
SELECT 'silver_meteorologia', 'clave y valores válidos',
       count(*) FILTER (WHERE distrito_id IS NULL OR fecha IS NULL
                           OR temperatura_media_c NOT BETWEEN -50 AND 50
                           OR precipitacion_mm < 0 OR NOT isfinite(precipitacion_mm))
FROM lake.silver.silver_meteorologia
UNION ALL
SELECT 'silver_meteorologia', 'distrito existe', count(*)
FROM lake.silver.silver_meteorologia
WHERE distrito_id NOT IN (SELECT distrito_id FROM lake.silver.silver_distritos)

-- silver_viajes
UNION ALL
SELECT 'silver_viajes', 'clave única',
       count(*) - count(DISTINCT (fecha_hora, distrito_origen_id, distrito_destino_id))
FROM lake.silver.silver_viajes
UNION ALL
SELECT 'silver_viajes', 'sin NULL',
       count(*) FILTER (WHERE fecha_hora IS NULL OR distrito_origen_id IS NULL
                           OR distrito_destino_id IS NULL OR num_viajes IS NULL)
FROM lake.silver.silver_viajes
UNION ALL
SELECT 'silver_viajes', 'distrito existe', count(*)
FROM lake.silver.silver_viajes
WHERE distrito_origen_id NOT IN (SELECT distrito_id FROM lake.silver.silver_distritos)
   OR distrito_destino_id NOT IN (SELECT distrito_id FROM lake.silver.silver_distritos)

UNION ALL
SELECT 'silver_festivos', 'distrito y día únicos', count(*) - count(DISTINCT (distrito_id, fecha))
FROM lake.silver.silver_festivos
UNION ALL
SELECT 'silver_festivos', 'clave y tipo válidos', count(*)
FROM lake.silver.silver_festivos
WHERE distrito_id IS NULL OR fecha IS NULL OR tipo_festivo IS NULL
   OR tipo_festivo NOT IN ('nacional', 'autonomico')
UNION ALL
SELECT 'silver_festivos', 'distrito existe', count(*)
FROM lake.silver.silver_festivos
WHERE distrito_id NOT IN (SELECT distrito_id FROM lake.silver.silver_distritos);
