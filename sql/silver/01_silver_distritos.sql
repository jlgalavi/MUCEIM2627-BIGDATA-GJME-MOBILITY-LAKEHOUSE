-- silver.silver_distritos
-- Una fila por distrito MITMA. Es el centro de la estrella: todas las demás tablas
-- de silver apuntan aquí con distrito_id.
-- Fuentes: bronze.zonificacion_distritos (polígonos), bronze.nombres_distritos y
-- bronze.relacion_ine_mitma (a qué municipio, GAU y provincia pertenece cada distrito).

-- Control: un distrito pertenece a un solo municipio, un solo GAU y una sola provincia.
SELECT error('Hay distritos con más de un municipio, GAU o provincia en la relación INE-MITMA')
FROM bronze.relacion_ine_mitma
WHERE municipio_ine <> 'NA'
GROUP BY distrito_mitma
HAVING count(DISTINCT municipio_mitma) > 1
    OR count(DISTINCT gau_mitma) > 1
    OR count(DISTINCT left(municipio_ine, 2)) > 1;

-- Municipio, GAU y provincia de cada distrito español.
-- La provincia son los 2 primeros dígitos del código INE del municipio.
CREATE OR REPLACE TEMP TABLE jerarquia AS
SELECT distrito_mitma                        AS codigo,
       any_value(municipio_mitma)            AS municipio,
       any_value(gau_mitma)                  AS gau,
       any_value(left(municipio_ine, 2))::INT AS provincia
FROM bronze.relacion_ine_mitma
WHERE municipio_ine <> 'NA'
GROUP BY distrito_mitma;

-- Zonas comunales (Bardenas Reales y similares): municipio_ine = 'NA'.
-- No tienen códigos INE ni población, así que no entran en silver.
CREATE OR REPLACE TEMP TABLE comunales AS
SELECT DISTINCT distrito_mitma AS codigo
FROM bronze.relacion_ine_mitma
WHERE municipio_ine = 'NA';

CREATE OR REPLACE TABLE silver.silver_distritos AS
SELECT
    -- Número del distrito: su posición ordenando por código MITMA.
    (row_number() OVER (ORDER BY z.ID))::INT AS distrito_id,
    z.ID AS codigo_distrito_mitma,
    -- Las zonas de Francia y Portugal no están en la relación INE (j.codigo es NULL)
    -- y MITMA no publica su nombre: usamos el código como nombre.
    CASE WHEN j.codigo IS NULL THEN z.ID ELSE trim(n.name) END AS nombre_distrito,
    -- Para esas zonas extranjeras: son su propio municipio y GAU, y provincia 0.
    coalesce(j.municipio, z.ID) AS codigo_municipio_mitma,
    coalesce(j.gau, z.ID)       AS codigo_gau_mitma,
    coalesce(j.provincia, 0)    AS codigo_provincia,
    -- Polígonos en ETRS89 / UTM 30N (metros). ST_MakeValid arregla 2 polígonos que se
    -- cortan a sí mismos; no cambia ni su área ni su centroide.
    ST_Centroid(ST_MakeValid(ST_GeomFromText(z.geometria)))      AS centroide,
    ST_Area(ST_MakeValid(ST_GeomFromText(z.geometria))) / 1e6    AS superficie_km2
FROM bronze.zonificacion_distritos z
LEFT JOIN jerarquia j ON j.codigo = z.ID
LEFT JOIN bronze.nombres_distritos n ON n.ID = z.ID
WHERE z.ID NOT IN (SELECT codigo FROM comunales)
ORDER BY z.ID;

-- Lo que se queda fuera, apuntado en control.descartes.
DELETE FROM control.descartes WHERE tabla = 'silver_distritos';
INSERT INTO control.descartes
SELECT 'silver_distritos', 'zona comunal sin códigos INE ni población', NULL, count(*), 0
FROM comunales;
