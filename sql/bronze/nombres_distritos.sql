-- bronze.nombres_distritos
-- Fuente: MITMA, nombres_distritos.csv (separador '|'): código y nombre de cada distrito español.
CREATE OR REPLACE TABLE bronze.nombres_distritos AS
SELECT *
FROM read_csv('$datos/mitma/zonificacion/nombres_distritos.csv',
              delim = '|', header = true, all_varchar = true);

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE bronze.nombres_distritos IS 'MITMA: nombre de cada distrito (todo texto, tal cual)';
