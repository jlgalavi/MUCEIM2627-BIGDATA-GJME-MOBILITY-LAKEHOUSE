-- ¿Cuadra la población con el INE?
-- Población en silver + población descartada tiene que dar el total de España del INE.
WITH numeros AS (
    SELECT (SELECT sum(poblacion) FROM lake.silver.silver_demografia)      AS en_silver,
           (SELECT sum(cantidad) FROM lake.control.descartes
            WHERE tabla = 'silver_demografia')                             AS descartada,
           (SELECT replace(Total, '.', '')::BIGINT FROM lake.bronze.poblacion_secciones
            WHERE Periodo = '2023' AND Provincias IS NULL
              AND Sexo = 'Total' AND Nacionalidad = 'Total')               AS total_ine
)
SELECT en_silver,
       descartada,
       total_ine,
       en_silver + descartada = total_ine AS cuadra
FROM numeros
