-- Renta media por residente. Si falta en la sección, se usa el distrito o el municipio INE.
CREATE OR REPLACE TEMP TABLE renta_ine AS
SELECT left(Municipios, 5) AS municipio_ine,
       left(Distritos, 7) AS distrito_ine,
       left(Secciones, 10) AS seccion,
       try_cast(replace(Total, '.', '') AS DOUBLE) AS renta
FROM bronze.renta_secciones
WHERE Periodo = '$anio'
  AND "Indicadores de renta media" = 'Renta neta media por persona';

SELECT error('Renta INE duplicada en su nivel territorial para $anio')
FROM renta_ine
GROUP BY municipio_ine, distrito_ine, seccion
HAVING count(*) > 1;

-- Solo se pondera con residentes de secciones asignadas al distrito MITMA.
CREATE OR REPLACE TEMP TABLE renta_distrito AS
WITH poblacion_asignada AS (
    SELECT p.seccion, s.codigo_distrito_mitma, p.poblacion
    FROM personas_seccion p
    JOIN seccion_distrito s USING (seccion)
    WHERE s.codigo_distrito_mitma IS NOT NULL
), renta_secciones AS (
    SELECT p.codigo_distrito_mitma, sum(r.renta * p.poblacion) / nullif(sum(p.poblacion), 0) AS renta
    FROM poblacion_asignada p
    JOIN renta_ine r USING (seccion)
    WHERE r.renta IS NOT NULL
    GROUP BY p.codigo_distrito_mitma
), renta_distritos_ine AS (
    SELECT p.codigo_distrito_mitma, sum(r.renta * p.poblacion) / nullif(sum(p.poblacion), 0) AS renta
    FROM poblacion_asignada p
    JOIN renta_ine r ON r.distrito_ine = left(p.seccion, 7)
    WHERE r.seccion IS NULL AND r.renta IS NOT NULL
    GROUP BY p.codigo_distrito_mitma
), renta_municipios AS (
    SELECT p.codigo_distrito_mitma, sum(r.renta * p.poblacion) / nullif(sum(p.poblacion), 0) AS renta
    FROM poblacion_asignada p
    JOIN renta_ine r ON r.municipio_ine = left(p.seccion, 5)
    WHERE r.distrito_ine IS NULL AND r.renta IS NOT NULL
    GROUP BY p.codigo_distrito_mitma
)
SELECT d.distrito_id,
       coalesce(s.renta, i.renta, m.renta) AS renta,
       CASE
           WHEN s.renta IS NOT NULL THEN 'secciones'
           WHEN i.renta IS NOT NULL THEN 'distrito INE'
           WHEN m.renta IS NOT NULL THEN 'municipio INE'
       END AS nivel
FROM silver.silver_distritos d
LEFT JOIN renta_secciones s USING (codigo_distrito_mitma)
LEFT JOIN renta_distritos_ine i USING (codigo_distrito_mitma)
LEFT JOIN renta_municipios m USING (codigo_distrito_mitma)
WHERE d.codigo_provincia <> 0;

CREATE OR REPLACE TABLE silver.silver_economia AS
SELECT distrito_id,
       $anio AS anio,
       renta AS renta_neta_media_persona_eur,
       nivel AS nivel_renta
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
FROM renta_ine r
ANTI JOIN personas_seccion p USING (seccion)
WHERE r.seccion IS NOT NULL AND r.renta IS NOT NULL;
