-- bronze.renta_secciones
-- Fuente: INE, Atlas de distribución de renta de los hogares, tabla 30824 (separador ';').
-- Seis indicadores de renta media por municipio, distrito y sección censal, 2015 en adelante.
-- '.' y '..' son las marcas del INE para "dato no disponible": bronce las deja como están.
CREATE OR REPLACE TABLE bronze.renta_secciones AS
SELECT *
FROM read_csv('$datos/ine/30824.csv', delim = ';', header = true, all_varchar = true);
