-- silver.silver_demografia
-- Una fila por distrito y año: cuánta gente vive en él.
-- Se suman las secciones censales de cada distrito (tablas de 02_secciones.sql).

CREATE OR REPLACE TABLE silver.silver_demografia AS
SELECT d.distrito_id,
       $anio AS anio,
       sum(p.poblacion)::INT            AS poblacion,
       sum(p.poblacion_mujeres)::INT    AS poblacion_mujeres,
       sum(p.poblacion_extranjera)::INT AS poblacion_extranjera
FROM personas_seccion p
JOIN seccion_distrito s        ON s.seccion = p.seccion
JOIN silver.silver_distritos d ON d.codigo_distrito_mitma = s.codigo_distrito_mitma
GROUP BY d.distrito_id
ORDER BY d.distrito_id;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE silver.silver_demografia IS 'Población de cada distrito y año: suma de sus secciones censales (INE)';
COMMENT ON COLUMN silver.silver_demografia.distrito_id IS 'Distrito (silver_distritos)';
COMMENT ON COLUMN silver.silver_demografia.anio IS 'Año del censo';
COMMENT ON COLUMN silver.silver_demografia.poblacion IS 'Personas empadronadas';
COMMENT ON COLUMN silver.silver_demografia.poblacion_mujeres IS 'Mujeres';
COMMENT ON COLUMN silver.silver_demografia.poblacion_extranjera IS 'Personas de nacionalidad extranjera';

-- Descartes: secciones a las que no se ha podido dar distrito.
DELETE FROM control.descartes WHERE tabla = 'silver_demografia';
INSERT INTO control.descartes
SELECT 'silver_demografia', 'sección sin distrito MITMA', NULL, count(*), coalesce(sum(poblacion), 0)
FROM seccion_distrito s JOIN personas_seccion p USING (seccion)
LEFT JOIN silver.silver_distritos d USING (codigo_distrito_mitma)
WHERE d.distrito_id IS NULL;

-- Control: población en silver + población descartada = total de España según el INE
-- (la fila 'Total Nacional', la que no tiene provincia).
-- IS DISTINCT FROM en vez de <>: si algún número sale NULL, también es un error.
SELECT error('La población no cuadra con el total nacional del INE')
FROM (SELECT
        (SELECT coalesce(sum(poblacion), 0) FROM silver.silver_demografia) AS en_silver,
        (SELECT cantidad FROM control.descartes WHERE tabla = 'silver_demografia') AS descartada,
        (SELECT replace(Total, '.', '')::BIGINT
         FROM bronze.poblacion_secciones
         WHERE Periodo = '$anio' AND Provincias IS NULL
           AND Sexo = 'Total' AND Nacionalidad = 'Total') AS total_ine)
WHERE total_ine IS NULL OR en_silver + descartada IS DISTINCT FROM total_ine;
