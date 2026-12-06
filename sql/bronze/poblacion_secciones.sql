-- bronze.poblacion_secciones
-- Fuente: INE, Censo anual de población, tabla 65032 (separador ';').
-- Personas por sección censal, sexo y nacionalidad, años 2021 en adelante.
-- Los números vienen con '.' de miles ('1.390'): bronce los deja como texto.
CREATE OR REPLACE TABLE bronze.poblacion_secciones AS
SELECT *
FROM read_csv('$datos/ine/65032.csv', delim = ';', header = true, all_varchar = true);

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE bronze.poblacion_secciones IS 'INE 65032: población por sección censal, sexo y nacionalidad (todo texto, tal cual)';
