-- bronze.relacion_ine_mitma
-- Fuente: MITMA, relacion_ine_zonificacionMitma.csv (separador '|').
-- Una fila por sección censal del INE con su distrito, municipio y GAU de MITMA.
-- Bronce guarda el fichero tal cual: todas las columnas como texto.
CREATE OR REPLACE TABLE bronze.relacion_ine_mitma AS
SELECT *
FROM read_csv('$datos/mitma/zonificacion/relacion_ine_zonificacionMitma.csv',
              delim = '|', header = true, all_varchar = true);

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE bronze.relacion_ine_mitma IS 'MITMA: a qué distrito, municipio y GAU de MITMA pertenece cada sección censal del INE (todo texto, tal cual)';
