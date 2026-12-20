-- gold.gold_zonas
-- Una fila por distrito español: nombres, población, renta, densidad, posición y contorno.
-- Para qué sirve: es la ficha de cada zona para los mapas y los filtros de los dashboards.
-- Fuentes: silver_distritos, silver_demografia, silver_economia y el polígono de Bronze.
--
-- Decisiones:
--   * Solo distritos españoles: Francia y Portugal no tienen población ni renta del INE.
--   * El contorno se simplifica a 50 m. El mapa se ve igual y pesa mucho menos.
--   * Si un polígono no se puede reparar, el contorno queda vacío y el distrito se conserva.

CREATE OR REPLACE TEMP TABLE zonas_contorno AS
WITH originales AS (
    SELECT ID AS codigo, TRY(ST_GeomFromText(geometria)) AS g
    FROM bronze.zonificacion_distritos
), reparadas AS (
    SELECT codigo, TRY(ST_CollectionExtract(
               CASE WHEN ST_IsValid(g) THEN g ELSE ST_MakeValid(g) END, 3)) AS g
    FROM originales
), simples AS (
    SELECT codigo, ST_SimplifyPreserveTopology(g, 50) AS g
    FROM reparadas
    WHERE g IS NOT NULL AND NOT ST_IsEmpty(g)
)
SELECT codigo,
       ST_AsGeoJSON(ST_Transform(g, 'EPSG:25830', 'OGC:CRS84', always_xy := true))::VARCHAR AS geojson
FROM simples;

CREATE OR REPLACE TEMP TABLE zonas_centro AS
SELECT distrito_id,
       ST_Transform(centroide, 'EPSG:25830', 'OGC:CRS84', always_xy := true) AS punto
FROM silver.silver_distritos
WHERE centroide IS NOT NULL;

CREATE OR REPLACE TABLE gold.gold_zonas AS
SELECT d.distrito_id,
       d.codigo_distrito_mitma,
       d.nombre_distrito,
       d.codigo_municipio_mitma,
       d.nombre_municipio_mitma,
       d.codigo_gau_mitma,
       d.nombre_gau_mitma,
       d.codigo_provincia,
       p.anio,
       p.poblacion,
       p.poblacion_mujeres,
       p.poblacion_extranjera,
       e.renta_neta_media_persona_eur,
       e.nivel_renta,
       p.poblacion * e.renta_neta_media_persona_eur AS renta_residencial_agregada_estimada_eur,
       d.superficie_km2,
       CASE WHEN d.superficie_km2 > 0 THEN p.poblacion / d.superficie_km2 END AS habitantes_km2,
       ST_X(c.punto) AS lon,
       ST_Y(c.punto) AS lat,
       z.geojson
FROM silver.silver_distritos d
LEFT JOIN silver.silver_demografia p ON p.distrito_id = d.distrito_id
LEFT JOIN silver.silver_economia e   ON e.distrito_id = d.distrito_id AND e.anio = p.anio
LEFT JOIN zonas_centro c             ON c.distrito_id = d.distrito_id
LEFT JOIN zonas_contorno z           ON z.codigo = d.codigo_distrito_mitma
WHERE d.codigo_provincia <> 0
ORDER BY d.distrito_id;

COMMENT ON TABLE gold.gold_zonas IS 'Ficha de cada distrito español: nombres, población, renta, densidad y contorno para el mapa';
COMMENT ON COLUMN gold.gold_zonas.renta_residencial_agregada_estimada_eur IS 'Población x renta media. Mide dónde vive la renta, no dónde están los empleos';
COMMENT ON COLUMN gold.gold_zonas.geojson IS 'Contorno en WGS 84 (longitud, latitud), simplificado a 50 m';

-- Control: ningún distrito repetido.
SELECT error('gold_zonas tiene distritos repetidos')
FROM gold.gold_zonas
HAVING count(*) <> count(DISTINCT distrito_id);
