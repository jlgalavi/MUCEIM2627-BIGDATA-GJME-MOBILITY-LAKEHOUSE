-- La clave existente se conserva. Los códigos nuevos reciben identificadores al final.
SELECT error('Código vacío o duplicado en la zonificación MITMA')
FROM bronze.zonificacion_distritos GROUP BY ID
HAVING ID IS NULL OR trim(ID) = '' OR count(*) > 1 LIMIT 1;

SELECT error('La dimensión previa tiene códigos o identificadores duplicados o vacíos')
FROM distritos_previos
HAVING count(*) <> count(DISTINCT distrito_id) OR count(*) <> count(DISTINCT codigo_distrito_mitma);

SELECT error('Hay distritos con jerarquía MITMA incompleta o ambigua')
FROM bronze.relacion_ine_mitma
WHERE municipio_ine <> 'NA'
GROUP BY distrito_mitma
HAVING count(DISTINCT municipio_mitma) <> 1 OR count(DISTINCT gau_mitma) <> 1
    OR count(DISTINCT left(municipio_ine, 2)) <> 1
    OR count(*) FILTER (WHERE NOT regexp_full_match(municipio_ine, '[0-9]{5}')
         OR distrito_mitma IS NULL OR municipio_mitma IS NULL OR gau_mitma IS NULL) > 0;

CREATE OR REPLACE TEMP TABLE jerarquia AS
SELECT distrito_mitma AS codigo, min(municipio_mitma) AS municipio, min(gau_mitma) AS gau,
       min(left(municipio_ine, 2))::INT AS provincia
FROM bronze.relacion_ine_mitma
WHERE municipio_ine <> 'NA'
GROUP BY distrito_mitma;

CREATE OR REPLACE TEMP TABLE comunales AS
SELECT DISTINCT distrito_mitma AS codigo
FROM bronze.relacion_ine_mitma
WHERE municipio_ine = 'NA';

SELECT error('Hay códigos MITMA definidos simultáneamente como comunales y con jerarquía INE')
FROM comunales JOIN jerarquia USING (codigo) LIMIT 1;

-- Centroide y área a partir del polígono válido en EPSG:25830.
CREATE OR REPLACE TEMP TABLE geometria_distrito AS
WITH originales AS (
    SELECT coalesce(z.ID, j.codigo) AS codigo,
           TRY(ST_GeomFromText(z.geometria)) AS original
    FROM bronze.zonificacion_distritos z FULL JOIN jerarquia j ON z.ID = j.codigo
), reparadas AS (
    SELECT codigo, TRY(ST_CollectionExtract(
               CASE WHEN ST_IsValid(original) THEN original ELSE ST_MakeValid(original) END,
               3
           )) AS poligono
    FROM originales
), utilizables AS (
    SELECT codigo, CASE WHEN NOT ST_IsEmpty(poligono) AND ST_IsValid(poligono) THEN poligono END AS poligono
    FROM reparadas
)
SELECT codigo, ST_Centroid(poligono) AS centroide, ST_Area(poligono) / 1e6 AS superficie_km2
FROM utilizables;

CREATE OR REPLACE TEMP TABLE distritos_candidatos AS
SELECT g.codigo AS codigo_distrito_mitma, coalesce(nullif(trim(n.nombre), ''), g.codigo) AS nombre_distrito,
       coalesce(j.municipio, g.codigo) AS codigo_municipio_mitma,
       coalesce(nullif(trim(nm.nombre), ''), j.municipio, g.codigo) AS nombre_municipio_mitma,
       coalesce(j.gau, g.codigo) AS codigo_gau_mitma,
       coalesce(nullif(trim(ng.nombre), ''), j.gau, g.codigo) AS nombre_gau_mitma,
       coalesce(j.provincia, 0) AS codigo_provincia, g.centroide, g.superficie_km2,
       CASE WHEN j.codigo IS NOT NULL THEN 'relacion_ine'
            WHEN regexp_full_match(g.codigo, '(FR|PT)[0-9A-Za-z_]+') THEN 'extranjero'
            ELSE 'sin_relacion' END AS tipo_zona
FROM geometria_distrito g
LEFT JOIN jerarquia j ON j.codigo = g.codigo
LEFT JOIN bronze.nombres_zonas n ON n.nivel = 'distrito' AND n.codigo_mitma = g.codigo
LEFT JOIN bronze.nombres_zonas nm ON nm.nivel = 'municipio' AND nm.codigo_mitma = j.municipio
LEFT JOIN bronze.nombres_zonas ng ON ng.nivel = 'gau' AND ng.codigo_mitma = j.gau
ANTI JOIN comunales c ON c.codigo = g.codigo;

SELECT error('La actualización cambia o elimina distritos existentes. Migra la dimensión y los hechos en una copia')
FROM distritos_previos p LEFT JOIN distritos_candidatos d USING (codigo_distrito_mitma)
WHERE d.codigo_distrito_mitma IS NULL OR p.codigo_provincia IS DISTINCT FROM d.codigo_provincia
   OR p.codigo_municipio_mitma IS DISTINCT FROM d.codigo_municipio_mitma
   OR p.codigo_gau_mitma IS DISTINCT FROM d.codigo_gau_mitma
LIMIT 1;

CREATE OR REPLACE TABLE silver.silver_distritos AS
SELECT coalesce(p.distrito_id, (SELECT coalesce(max(distrito_id), 0) FROM distritos_previos)
                + row_number() OVER (PARTITION BY p.distrito_id IS NULL ORDER BY d.codigo_distrito_mitma))::INT AS distrito_id,
       d.*
FROM distritos_candidatos d LEFT JOIN distritos_previos p USING (codigo_distrito_mitma)
ORDER BY distrito_id;

COMMENT ON TABLE silver.silver_distritos IS 'Una fila por distrito MITMA incluido en los hechos; identificadores persistentes por código';
COMMENT ON COLUMN silver.silver_distritos.codigo_provincia IS 'Provincia INE; 0 indica falta de asignación INE';
COMMENT ON COLUMN silver.silver_distritos.centroide IS 'Centroide en EPSG:25830, en metros';
COMMENT ON COLUMN silver.silver_distritos.superficie_km2 IS 'Área plana en EPSG:25830, aproximada fuera del huso 30';

DELETE FROM control.descartes WHERE tabla = 'silver_distritos';
INSERT INTO control.descartes
SELECT 'silver_distritos', 'zona comunal sin códigos INE ni población', NULL, count(*), 0 FROM comunales;
