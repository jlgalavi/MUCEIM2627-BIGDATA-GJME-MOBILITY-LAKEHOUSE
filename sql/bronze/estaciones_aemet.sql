-- bronze.estaciones_aemet
-- Fuente: AEMET OpenData, inventario de estaciones (JSON).
-- Una fila por estación: indicativo, nombre, provincia, altitud y coordenadas en
-- grados-minutos-segundos ('394924N'). Todas las columnas como texto.
CREATE OR REPLACE TABLE bronze.estaciones_aemet AS
SELECT COLUMNS(*)::VARCHAR
FROM read_json('$aemet/inventario_estaciones.json');
