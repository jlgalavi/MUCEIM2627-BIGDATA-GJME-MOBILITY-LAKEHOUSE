-- gold.gold_gravedad
-- Una fila por par de distritos distintos y tipo de día: viajes que "deberían" ocurrir
-- según un modelo gravitacional, junto a los que ocurren de verdad (pregunta de negocio 2).
--
--     T_ij = k_s · P_i · E_j / d_ij²
--
--   P_i  población del distrito de origen (silver_demografia).
--   E_j  masa económica del destino: población x renta media por persona, en millones de euros
--        (silver_economia). Es la renta total del distrito: aproxima su actividad económica.
--   d_ij distancia entre centroides en km (gold_distancias).
--   k_s  una constante por SEGMENTO: tipo de día x banda de distancia.
--
-- Decisiones (explicadas también en el README):
--   * Segmentar. Un solo k para toda España supone que los viajes caen exactamente con d².
--     No es así: a 1 km se va andando y a 300 km en tren o avión. Con un k por banda de
--     distancia, el modelo se ajusta por tramos; y con un k por tipo de día, un domingo no
--     se compara con un martes.
--   * Ajuste robusto. k_s es la MEDIANA de (viajes reales / (P_i · E_j / d²)) en los pares del
--     segmento que tienen viajes. Mínimos cuadrados daría casi todo el peso a los pocos pares
--     enormes (Madrid centro, Barcelona...) y a los errores de los datos; la mediana no se
--     mueve aunque el 49 % de los pares sean atípicos.
--   * El modelo se calibra con los pares que tienen viajes, pero se aplica a TODOS los pares:
--     un par sin viajes con mucha "demanda potencial" es justo lo que buscamos.
--   * Fuera: pares de un distrito consigo mismo (d = 0) y zonas sin población ni renta
--     (Francia y Portugal).

-- Bandas de distancia en km. Cambiar aquí los cortes cambia los segmentos.
CREATE OR REPLACE TEMP TABLE bandas AS
SELECT * FROM (VALUES
    ('01: 0-2 km',      0,   2),
    ('02: 2-5 km',      2,   5),
    ('03: 5-10 km',     5,  10),
    ('04: 10-25 km',   10,  25),
    ('05: 25-50 km',   25,  50),
    ('06: 50-100 km',  50, 100),
    ('07: 100-300 km', 100, 300),
    ('08: >300 km',    300, 1e9)) t(banda_distancia, desde_km, hasta_km);

-- Masas de cada distrito: población (origen) y renta total en M€ (destino).
CREATE OR REPLACE TEMP TABLE masas AS
SELECT p.distrito_id,
       p.poblacion::DOUBLE                                   AS poblacion,
       p.poblacion * e.renta_neta_media_persona_eur / 1e6    AS renta_total_meur
FROM silver.silver_demografia p
JOIN silver.silver_economia e ON e.distrito_id = p.distrito_id AND e.anio = p.anio
WHERE p.anio = (SELECT max(anio) FROM silver.silver_demografia)
  AND p.poblacion > 0;

-- Todos los pares con masa, su banda y su "atracción" P_i · E_j / d².
CREATE OR REPLACE TEMP TABLE pares AS
SELECT g.distrito_origen_id,
       g.distrito_destino_id,
       g.distancia_m / 1000 AS distancia_km,
       b.banda_distancia,
       o.poblacion * d.renta_total_meur / (g.distancia_m / 1000) ^ 2 AS atraccion
FROM gold.gold_distancias g
JOIN masas o ON o.distrito_id = g.distrito_origen_id
JOIN masas d ON d.distrito_id = g.distrito_destino_id
JOIN bandas b ON g.distancia_m / 1000 >= b.desde_km AND g.distancia_m / 1000 < b.hasta_km;

-- Pares x tipo de día, con los viajes reales (0 si MITMA no registró ninguno).
CREATE OR REPLACE TEMP TABLE pares_dia AS
SELECT p.*,
       t.tipo_dia,
       coalesce(r.viajes_dia_medio, 0) AS viajes_reales
FROM pares p
-- Solo los tipos de día que hay cargados (con una semana: los dos).
CROSS JOIN (SELECT DISTINCT tipo_dia FROM gold.gold_demanda_real) t
LEFT JOIN gold.gold_demanda_real r
       ON r.distrito_origen_id = p.distrito_origen_id
      AND r.distrito_destino_id = p.distrito_destino_id
      AND r.tipo_dia = t.tipo_dia;

-- k de cada segmento: mediana del cociente real / atracción en los pares con viajes.
CREATE OR REPLACE TEMP TABLE k_segmento AS
SELECT tipo_dia,
       banda_distancia,
       median(viajes_reales / atraccion) AS k,
       count(*) AS pares_calibracion
FROM pares_dia
WHERE viajes_reales > 0
GROUP BY tipo_dia, banda_distancia;

CREATE OR REPLACE TABLE gold.gold_gravedad AS
SELECT p.distrito_origen_id,
       p.distrito_destino_id,
       p.tipo_dia,
       p.banda_distancia,
       p.distancia_km,
       p.viajes_reales,
       k.k * p.atraccion    AS viajes_estimados,
       k.k                  AS k_segmento,
       k.pares_calibracion::INT AS pares_calibracion
FROM pares_dia p
JOIN k_segmento k ON k.tipo_dia = p.tipo_dia AND k.banda_distancia = p.banda_distancia
ORDER BY p.distrito_origen_id, p.distrito_destino_id, p.tipo_dia;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE gold.gold_gravedad IS 'Modelo gravitacional k·P·E/d² con un k robusto (mediana) por tipo de día y banda de distancia, frente a los viajes reales';
COMMENT ON COLUMN gold.gold_gravedad.distrito_origen_id IS 'Distrito de origen (silver_distritos)';
COMMENT ON COLUMN gold.gold_gravedad.distrito_destino_id IS 'Distrito de destino (silver_distritos)';
COMMENT ON COLUMN gold.gold_gravedad.tipo_dia IS 'laborable o no_laborable';
COMMENT ON COLUMN gold.gold_gravedad.banda_distancia IS 'Segmento de distancia; cada banda tiene su propio k';
COMMENT ON COLUMN gold.gold_gravedad.distancia_km IS 'Distancia entre centroides en km';
COMMENT ON COLUMN gold.gold_gravedad.viajes_reales IS 'Viajes en un día medio (gold_demanda_real); 0 si MITMA no registró ninguno';
COMMENT ON COLUMN gold.gold_gravedad.viajes_estimados IS 'Viajes según el modelo: k_segmento · población origen · renta total destino (M€) / km²';
COMMENT ON COLUMN gold.gold_gravedad.k_segmento IS 'Constante del segmento: mediana de real / (P·E/d²) en los pares con viajes';
COMMENT ON COLUMN gold.gold_gravedad.pares_calibracion IS 'Pares con viajes usados para calcular k en este segmento';

-- Control: todos los segmentos tienen k (si una banda no tuviera pares con viajes,
-- sus pares desaparecerían del JOIN sin avisar) y ninguna estimación es NULL o negativa.
SELECT error('gold_gravedad ha perdido pares: algún segmento no tiene k')
WHERE (SELECT count(*) FROM gold.gold_gravedad) <> (SELECT count(*) FROM pares_dia);

SELECT error('gold_gravedad tiene estimaciones vacías o negativas')
FROM gold.gold_gravedad
WHERE viajes_estimados IS NULL OR viajes_estimados < 0
HAVING count(*) > 0;
