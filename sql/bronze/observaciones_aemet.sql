-- bronze.observaciones_aemet
-- Fuente: AEMET OpenData, valores climatológicos diarios de todas las estaciones (JSON).
-- Una fila por estación y día. Los decimales vienen con coma ('19,4') y la lluvia
-- inapreciable como 'Ip': bronce lo deja como texto.
CREATE OR REPLACE TABLE bronze.observaciones_aemet AS
SELECT COLUMNS(*)::VARCHAR
FROM read_json('$aemet/observaciones_diarias_*[0-9].json', union_by_name = true);

ALTER TABLE bronze.observaciones_aemet ADD COLUMN IF NOT EXISTS tmed VARCHAR;
ALTER TABLE bronze.observaciones_aemet ADD COLUMN IF NOT EXISTS prec VARCHAR;

SELECT error('Observación AEMET sin fecha o indicativo')
FROM bronze.observaciones_aemet
WHERE fecha IS NULL OR indicativo IS NULL OR trim(indicativo) = ''
LIMIT 1;

SELECT error('Fecha e indicativo repetidos en observaciones AEMET')
FROM bronze.observaciones_aemet
GROUP BY fecha, indicativo HAVING count(*) > 1
LIMIT 1;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE bronze.observaciones_aemet IS 'AEMET: medidas diarias de cada estación (temperatura, lluvia...) (todo texto, tal cual)';
