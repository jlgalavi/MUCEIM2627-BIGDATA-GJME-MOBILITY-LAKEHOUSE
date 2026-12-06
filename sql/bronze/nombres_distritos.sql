-- bronze.nombres_distritos
-- Fuente: MITMA, nombres_distritos.csv (separador '|'): código y nombre de cada distrito español.
CREATE OR REPLACE TABLE bronze.nombres_distritos AS
SELECT *
FROM read_csv('$datos/mitma/zonificacion/nombres_distritos.csv',
              delim = '|', header = true, all_varchar = true);
