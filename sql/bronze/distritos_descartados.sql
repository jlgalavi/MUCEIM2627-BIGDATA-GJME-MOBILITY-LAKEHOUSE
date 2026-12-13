-- Zonas MITMA descartadas por falta de muestra en el día indicado.
CREATE OR REPLACE TEMP TABLE calidad_del_dia AS
SELECT fecha, zona
FROM read_csv('$archivo', delim = '|', header = true,
              columns = {'fecha': 'VARCHAR', 'zona': 'VARCHAR'});

SELECT error('Fecha incorrecta o zona vacía en distritos descartados del día $dia')
FROM calidad_del_dia
WHERE fecha IS DISTINCT FROM '$dia' OR zona IS NULL OR trim(zona) = ''
LIMIT 1;

SELECT error('Zona duplicada en distritos descartados del día $dia')
FROM calidad_del_dia GROUP BY zona HAVING count(*) > 1 LIMIT 1;

CREATE TABLE IF NOT EXISTS bronze.distritos_descartados (fecha VARCHAR, zona VARCHAR);
ALTER TABLE bronze.distritos_descartados SET PARTITIONED BY (fecha);
DELETE FROM bronze.distritos_descartados WHERE fecha = '$dia';
INSERT INTO bronze.distritos_descartados SELECT fecha, zona FROM calidad_del_dia;

COMMENT ON TABLE bronze.distritos_descartados IS 'MITMA: zonas de distrito descartadas por falta de muestra, por fecha';
