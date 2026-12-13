-- ID conserva la codificación MITMA y name el nombre publicado, ambos como texto.
-- El índice sin nombre del CSV de municipios queda en el original.
CREATE OR REPLACE TABLE bronze.nombres_zonas AS
SELECT 'distrito' AS nivel, ID AS codigo_mitma, name AS nombre
FROM read_csv('$distrito', delim = '|', header = true, all_varchar = true)
UNION ALL
SELECT 'municipio', ID, name
FROM read_csv('$municipio', delim = '|', header = true, all_varchar = true)
UNION ALL
SELECT 'gau', ID, name
FROM read_csv('$gau', delim = '|', header = true, all_varchar = true);

SELECT error('Hay un nivel de nombres MITMA sin filas')
FROM bronze.nombres_zonas
HAVING count(DISTINCT nivel) <> 3;

SELECT error('Código o nombre vacío en nombres_zonas (' || nivel || ')')
FROM bronze.nombres_zonas
WHERE codigo_mitma IS NULL OR trim(codigo_mitma) = '' OR nombre IS NULL OR trim(nombre) = ''
LIMIT 1;

SELECT error('Código MITMA duplicado en nombres_zonas (' || nivel || ': ' || codigo_mitma || ')')
FROM bronze.nombres_zonas GROUP BY nivel, codigo_mitma HAVING count(*) > 1 LIMIT 1;

COMMENT ON TABLE bronze.nombres_zonas IS 'MITMA: códigos y nombres publicados por nivel de zonificación';
