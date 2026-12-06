-- bronze.observaciones_aemet
-- Fuente: AEMET OpenData, valores climatológicos diarios de todas las estaciones (JSON).
-- Una fila por estación y día. Los decimales vienen con coma ('19,4') y la lluvia
-- inapreciable como 'Ip': bronce lo deja como texto.
CREATE OR REPLACE TABLE bronze.observaciones_aemet AS
SELECT COLUMNS(*)::VARCHAR
FROM read_json('$aemet/observaciones_diarias_*[0-9].json');

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE bronze.observaciones_aemet IS 'AEMET: medidas diarias de cada estación (temperatura, lluvia...) (todo texto, tal cual)';
