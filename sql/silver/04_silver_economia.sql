-- silver.silver_economia
-- Una fila por distrito español y año: renta neta media por persona (euros).
-- La renta es una media, no se puede sumar: la del distrito es la media de sus secciones
-- ponderada por cuánta gente vive en cada una.
-- Si un distrito no tiene ninguna sección con dato, se baja de nivel:
--   1º secciones, 2º distritos INE que contiene, 3º su municipio INE.

-- Renta del año. '.' y '..' significan "sin dato" en el INE: TRY_CAST los deja en NULL.
-- Cada fila es de un nivel: si Secciones es NULL es de distrito INE, y si Distritos
-- también es NULL es de municipio.
CREATE OR REPLACE TEMP TABLE renta AS
SELECT left(Municipios, 5) AS municipio_ine,
       left(Distritos, 7)  AS distrito_ine,
       left(Secciones, 10) AS seccion,
       TRY_CAST(replace(Total, '.', '') AS DOUBLE) AS renta
FROM bronze.renta_secciones
WHERE Periodo = '$anio'
  AND "Indicadores de renta media" = 'Renta neta media por persona'
  AND TRY_CAST(replace(Total, '.', '') AS DOUBLE) IS NOT NULL;

-- Nivel 1: filas de sección -> media ponderada por la población de cada sección.
CREATE OR REPLACE TEMP TABLE renta_por_secciones AS
SELECT s.codigo_distrito_mitma,
       sum(r.renta * p.poblacion) / sum(p.poblacion) AS renta
FROM renta r
JOIN personas_seccion p ON p.seccion = r.seccion
JOIN seccion_distrito s ON s.seccion = r.seccion
WHERE r.seccion IS NOT NULL AND s.codigo_distrito_mitma IS NOT NULL
GROUP BY s.codigo_distrito_mitma;

-- Nivel 2: filas de distrito INE -> ponderadas por la población de cada distrito INE.
CREATE OR REPLACE TEMP TABLE renta_por_distrito_ine AS
WITH poblacion_distrito_ine AS (
    SELECT left(seccion, 7) AS distrito_ine, sum(poblacion) AS poblacion
    FROM personas_seccion
    GROUP BY 1
)
SELECT x.distrito_mitma AS codigo_distrito_mitma,
       sum(r.renta * p.poblacion) / sum(p.poblacion) AS renta
FROM renta r
JOIN (SELECT DISTINCT distrito_ine, distrito_mitma FROM relacion) x ON x.distrito_ine = r.distrito_ine
JOIN poblacion_distrito_ine p ON p.distrito_ine = r.distrito_ine
WHERE r.seccion IS NULL AND r.distrito_ine IS NOT NULL
GROUP BY x.distrito_mitma;

-- Nivel 3: filas de municipio -> ponderadas por la población de cada municipio.
CREATE OR REPLACE TEMP TABLE renta_por_municipio AS
WITH poblacion_municipio AS (
    SELECT left(seccion, 5) AS municipio_ine, sum(poblacion) AS poblacion
    FROM personas_seccion
    GROUP BY 1
)
SELECT x.distrito_mitma AS codigo_distrito_mitma,
       sum(r.renta * p.poblacion) / sum(p.poblacion) AS renta
FROM renta r
JOIN (SELECT DISTINCT municipio_ine, distrito_mitma FROM relacion) x ON x.municipio_ine = r.municipio_ine
JOIN poblacion_municipio p ON p.municipio_ine = r.municipio_ine
WHERE r.distrito_ine IS NULL
GROUP BY x.distrito_mitma;

-- Para cada distrito español, el primer nivel que tenga dato.
CREATE OR REPLACE TEMP TABLE renta_distrito AS
SELECT d.distrito_id,
       coalesce(s.renta, i.renta, m.renta) AS renta,
       CASE WHEN s.renta IS NOT NULL THEN 'secciones'
            WHEN i.renta IS NOT NULL THEN 'distrito INE'
            WHEN m.renta IS NOT NULL THEN 'municipio INE'
       END AS nivel
FROM silver.silver_distritos d
LEFT JOIN renta_por_secciones s    ON s.codigo_distrito_mitma = d.codigo_distrito_mitma
LEFT JOIN renta_por_distrito_ine i ON i.codigo_distrito_mitma = d.codigo_distrito_mitma
LEFT JOIN renta_por_municipio m    ON m.codigo_distrito_mitma = d.codigo_distrito_mitma
WHERE d.codigo_provincia <> 0;  -- las zonas de Francia y Portugal no tienen renta del INE

CREATE OR REPLACE TABLE silver.silver_economia AS
SELECT distrito_id,
       $anio AS anio,
       renta AS renta_neta_media_persona_eur
FROM renta_distrito
WHERE renta IS NOT NULL
ORDER BY distrito_id;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE silver.silver_economia IS 'Renta de cada distrito español y año (INE), media ponderada por población';
COMMENT ON COLUMN silver.silver_economia.distrito_id IS 'Distrito (silver_distritos)';
COMMENT ON COLUMN silver.silver_economia.anio IS 'Año de la renta';
COMMENT ON COLUMN silver.silver_economia.renta_neta_media_persona_eur IS 'Renta neta media por persona en euros. De sus secciones; si no hay dato, de su distrito INE o su municipio';

-- Descartes y avisos: qué distritos no salen del nivel 1 y qué secciones no se han podido ponderar.
DELETE FROM control.descartes WHERE tabla = 'silver_economia';
INSERT INTO control.descartes
SELECT 'silver_economia', 'renta tomada del distrito INE (ninguna sección con dato)', NULL, count(*), 0
FROM renta_distrito WHERE nivel = 'distrito INE'
UNION ALL
SELECT 'silver_economia', 'renta tomada del municipio INE (ninguna sección con dato)', NULL, count(*), 0
FROM renta_distrito WHERE nivel = 'municipio INE'
UNION ALL
SELECT 'silver_economia', 'distrito sin renta en ningún nivel', NULL, count(*), 0
FROM renta_distrito WHERE nivel IS NULL
UNION ALL
SELECT 'silver_economia', 'sección con renta pero sin población ese año (código antiguo)', NULL, count(*), 0
FROM renta
WHERE seccion IS NOT NULL AND seccion NOT IN (SELECT seccion FROM personas_seccion);
