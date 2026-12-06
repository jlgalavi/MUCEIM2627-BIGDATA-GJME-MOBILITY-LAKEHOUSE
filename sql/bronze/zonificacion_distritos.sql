-- bronze.zonificacion_distritos
-- Fuente: MITMA, shapefile zonificacion_distritos (ETRS89 / UTM 30N, en metros).
-- Una fila por distrito: su código y su polígono. El polígono se guarda como texto WKT
-- ('POLYGON ((x y, ...))') para que bronce sea todo texto; silver lo vuelve a geometría.
CREATE OR REPLACE TABLE bronze.zonificacion_distritos AS
SELECT ID::VARCHAR AS ID,
       ST_AsText(geom) AS geometria
FROM ST_Read('$datos/mitma/zonificacion/zonificacion_distritos.shp');
