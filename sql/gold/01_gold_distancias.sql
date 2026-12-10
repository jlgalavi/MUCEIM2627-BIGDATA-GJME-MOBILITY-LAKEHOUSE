-- gold.gold_distancias
-- Una fila por pareja ordenada de distritos (origen, destino): distancia en línea recta
-- entre sus centroides, en metros.
-- Para qué sirve: es la d_ij del modelo gravitacional (pregunta de negocio 2) y permite
-- clasificar los viajes de silver_viajes por distancia.
-- Fuente: silver.silver_distritos (centroide en ETRS89 / UTM 30N, ya en metros).
--
-- Decisiones:
--   * Están las dos direcciones (A->B y B->A, con la misma distancia) para que se pueda
--     cruzar directamente con silver_viajes por (origen, destino) sin pensar en el orden.
--   * No están los viajes dentro del mismo distrito (A->A): su distancia sería 0 y en el
--     modelo gravitacional se divide por la distancia al cuadrado.
--   * Es distancia euclídea en el plano UTM 30N. En la península el error es pequeño;
--     en Canarias (que caen en otro huso UTM) las distancias son aproximadas.

CREATE OR REPLACE TABLE gold.gold_distancias AS
SELECT o.distrito_id                       AS distrito_origen_id,
       d.distrito_id                       AS distrito_destino_id,
       ST_Distance(o.centroide, d.centroide) AS distancia_m
FROM silver.silver_distritos o
JOIN silver.silver_distritos d ON d.distrito_id <> o.distrito_id
ORDER BY distrito_origen_id, distrito_destino_id;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE gold.gold_distancias IS 'Distancia en línea recta (metros) entre los centroides de cada par de distritos distintos';
COMMENT ON COLUMN gold.gold_distancias.distrito_origen_id IS 'Distrito de origen (silver_distritos)';
COMMENT ON COLUMN gold.gold_distancias.distrito_destino_id IS 'Distrito de destino (silver_distritos)';
COMMENT ON COLUMN gold.gold_distancias.distancia_m IS 'Distancia euclídea entre centroides en metros (ETRS89 / UTM 30N)';

-- Control: hay exactamente n·(n-1) filas (todas las parejas, sin la diagonal),
-- ninguna distancia es NULL y todas son mayores que 0
-- (dos distritos distintos con el mismo centroide sería un error de los polígonos).
SELECT error('gold_distancias no tiene una fila por cada pareja de distritos distintos')
FROM (SELECT count(*) AS n FROM silver.silver_distritos)
WHERE (SELECT count(*) FROM gold.gold_distancias) <> n * (n - 1);

SELECT error('gold_distancias tiene distancias vacías o iguales a 0')
FROM gold.gold_distancias
WHERE distancia_m IS NULL OR distancia_m <= 0
HAVING count(*) > 0;
