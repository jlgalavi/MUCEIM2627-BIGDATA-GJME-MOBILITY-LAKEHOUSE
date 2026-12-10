-- gold.gold_desajuste_distritos
-- Una fila por distrito y tipo de día: cuánto se mueve su gente de verdad frente a lo que
-- predice el modelo gravitacional, y su puesto en el ranking de peor a mejor servido
-- (pregunta de negocio 2: ¿dónde falta más infraestructura de transporte?).
-- Fuentes: gold.gold_gravedad, silver.silver_demografia, silver.silver_economia y
-- silver.silver_distritos (nombre y municipio, para que el análisis lea solo de gold).
--
-- Cómo se lee:
--   indice_servicio = 1   el distrito se mueve como los distritos parecidos a él (ver abajo).
--   indice_servicio < 1   se mueve MENOS de lo que su población, su renta y sus distancias
--                         harían esperar: candidato a estar mal servido.
--   indice_servicio > 1   se mueve más de lo esperado: bien servido (o es un nodo, como un
--                         aeropuerto o un polígono industrial).
--
-- Decisiones:
--   * Se suman los viajes que salen Y los que llegan a cada distrito: un distrito mal
--     conectado tiene pocos de las dos clases.
--   * Escala logarítmica: ln(real / estimado). Así "la mitad" (-0,69) y "el doble" (+0,69)
--     están a la misma distancia del 0. El +1 evita ln(0) en distritos casi vacíos; en un
--     distrito normal (miles de viajes) no cambia nada.
--   * Cada distrito se compara con la MEDIANA de los distritos PARECIDOS, no con 1 ni con toda
--     España: sus 100 "vecinos más parecidos" en demanda potencial (viajes estimados). Motivo:
--     el modelo P·E/d² exagera la demanda donde hay muchos vecinos grandes y cerca (coronas
--     metropolitanas) y la subestima en zonas aisladas (islas). Sin este ajuste, el ranking
--     solo diría "metrópoli = mal servida, isla = bien servida", que es un sesgo del modelo y
--     no un hueco de infraestructura. Comparando con sus pares, ese sesgo se cancela.
--   * Atípicos con la regla robusta de la MAD (desviación absoluta mediana): un distrito es
--     atípico si se aleja de la mediana más de 3 MAD normalizadas (equivale a 3 desviaciones
--     típicas si los datos fueran normales, pero no se deja arrastrar por los propios
--     atípicos). Los atípicos se quedan en la tabla, marcados, pero fuera del ranking: suelen
--     ser zonas especiales (aeropuertos, polígonos, zonas casi deshabitadas), no huecos de
--     infraestructura.
--   * Ranking ponderado: la puntuación es el desajuste (en log) multiplicado por un peso. Con
--     peso por población, un desajuste pesa más donde vive más gente; con peso económico,
--     donde hay más renta. Puesto 1 = peor servido.

-- Viajes reales y estimados de cada distrito: salientes + entrantes.
CREATE OR REPLACE TEMP TABLE por_distrito AS
SELECT distrito_id,
       tipo_dia,
       sum(viajes_reales)    AS viajes_reales,
       sum(viajes_estimados) AS viajes_estimados
FROM (SELECT distrito_origen_id AS distrito_id, tipo_dia, viajes_reales, viajes_estimados
      FROM gold.gold_gravedad
      UNION ALL
      SELECT distrito_destino_id, tipo_dia, viajes_reales, viajes_estimados
      FROM gold.gold_gravedad)
GROUP BY distrito_id, tipo_dia;

-- Desajuste en log, centrado en la mediana del mismo tipo de día.
CREATE OR REPLACE TEMP TABLE desajuste AS
SELECT *,
       ln((viajes_reales + 1) / (viajes_estimados + 1)) AS log_ratio
FROM por_distrito;

-- Vecinos más parecidos: los 100 distritos con la demanda potencial (viajes estimados) más
-- cercana a la suya, 50 por debajo y 50 por encima, en el mismo tipo de día.
-- Con ellos se calcula la mediana (el "valor normal" para un distrito así) y la MAD.
CREATE OR REPLACE TEMP TABLE centrado AS
SELECT *,
       log_ratio - mediana_vecinos AS desajuste_log,
       -- z robusto: 1,4826 · MAD es la desviación típica si los datos fueran normales.
       -- Si los vecinos son todos iguales (MAD = 0) no hay escala: z = 0.
       CASE WHEN mad_vecinos > 0
            THEN (log_ratio - mediana_vecinos) / (1.4826 * mad_vecinos) ELSE 0 END AS z_robusto
FROM (SELECT *,
             median(log_ratio) OVER vecinos AS mediana_vecinos,
             mad(log_ratio)    OVER vecinos AS mad_vecinos
      FROM desajuste
      WINDOW vecinos AS (PARTITION BY tipo_dia ORDER BY viajes_estimados
                         ROWS BETWEEN 50 PRECEDING AND 50 FOLLOWING));

-- Pesos: población y renta total del distrito, divididos entre la media (1 = distrito medio).
CREATE OR REPLACE TEMP TABLE pesos AS
SELECT p.distrito_id,
       p.poblacion,
       p.poblacion * e.renta_neta_media_persona_eur / 1e6 AS renta_total_meur
FROM silver.silver_demografia p
JOIN silver.silver_economia e ON e.distrito_id = p.distrito_id AND e.anio = p.anio
WHERE p.anio = (SELECT max(anio) FROM silver.silver_demografia);

CREATE OR REPLACE TEMP TABLE puntuado AS
SELECT c.*,
       s.nombre_distrito,
       s.codigo_municipio_mitma,
       s.codigo_provincia,
       w.poblacion,
       w.renta_total_meur,
       abs(c.z_robusto) > 3 AS atipico,
       c.desajuste_log * w.poblacion / avg(w.poblacion) OVER ()               AS puntuacion_poblacion,
       c.desajuste_log * w.renta_total_meur / avg(w.renta_total_meur) OVER () AS puntuacion_economica
FROM centrado c
JOIN pesos w ON w.distrito_id = c.distrito_id
JOIN silver.silver_distritos s ON s.distrito_id = c.distrito_id;

CREATE OR REPLACE TABLE gold.gold_desajuste_distritos AS
SELECT distrito_id,
       nombre_distrito,
       codigo_municipio_mitma,
       codigo_provincia,
       tipo_dia,
       poblacion,
       renta_total_meur,
       viajes_reales,
       viajes_estimados,
       exp(desajuste_log) AS indice_servicio,
       z_robusto,
       atipico,
       puntuacion_poblacion,
       puntuacion_economica,
       CASE WHEN NOT atipico THEN rank() OVER (PARTITION BY tipo_dia, atipico ORDER BY puntuacion_poblacion) END
           AS puesto_peor_servido_poblacion,
       CASE WHEN NOT atipico THEN rank() OVER (PARTITION BY tipo_dia, atipico ORDER BY puntuacion_economica) END
           AS puesto_peor_servido_economia
FROM puntuado
ORDER BY tipo_dia, puesto_peor_servido_poblacion NULLS LAST;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE gold.gold_desajuste_distritos IS 'Viajes reales frente a los del modelo gravitacional por distrito, con ranking de peor a mejor servido ponderado por población y por renta';
COMMENT ON COLUMN gold.gold_desajuste_distritos.distrito_id IS 'Distrito (silver_distritos)';
COMMENT ON COLUMN gold.gold_desajuste_distritos.nombre_distrito IS 'Nombre MITMA del distrito';
COMMENT ON COLUMN gold.gold_desajuste_distritos.codigo_municipio_mitma IS 'Municipio MITMA al que pertenece';
COMMENT ON COLUMN gold.gold_desajuste_distritos.codigo_provincia IS 'Provincia INE';
COMMENT ON COLUMN gold.gold_desajuste_distritos.tipo_dia IS 'laborable o no_laborable';
COMMENT ON COLUMN gold.gold_desajuste_distritos.poblacion IS 'Población del distrito';
COMMENT ON COLUMN gold.gold_desajuste_distritos.renta_total_meur IS 'Renta total del distrito en millones de euros (población x renta media)';
COMMENT ON COLUMN gold.gold_desajuste_distritos.viajes_reales IS 'Viajes reales salientes + entrantes en un día medio (sin los internos)';
COMMENT ON COLUMN gold.gold_desajuste_distritos.viajes_estimados IS 'Viajes salientes + entrantes según el modelo gravitacional';
COMMENT ON COLUMN gold.gold_desajuste_distritos.indice_servicio IS '1 = como sus 100 distritos más parecidos en demanda potencial; <1 se mueve menos de lo esperado; >1 más';
COMMENT ON COLUMN gold.gold_desajuste_distritos.z_robusto IS 'Distancia a la mediana de sus vecinos más parecidos, en MAD normalizadas';
COMMENT ON COLUMN gold.gold_desajuste_distritos.atipico IS 'true si |z_robusto| > 3: se deja fuera del ranking';
COMMENT ON COLUMN gold.gold_desajuste_distritos.puntuacion_poblacion IS 'Desajuste (log) x población / población media. Más negativo = peor servido';
COMMENT ON COLUMN gold.gold_desajuste_distritos.puntuacion_economica IS 'Desajuste (log) x renta total / renta total media. Más negativo = peor servido';
COMMENT ON COLUMN gold.gold_desajuste_distritos.puesto_peor_servido_poblacion IS 'Puesto en el ranking ponderado por población (1 = peor servido). NULL si es atípico';
COMMENT ON COLUMN gold.gold_desajuste_distritos.puesto_peor_servido_economia IS 'Puesto en el ranking ponderado por renta (1 = peor servido). NULL si es atípico';

-- Control: una fila por distrito y tipo de día, y los rankings sin huecos de NULL
-- en distritos que no son atípicos.
SELECT error('gold_desajuste_distritos tiene distritos repetidos')
FROM gold.gold_desajuste_distritos
GROUP BY distrito_id, tipo_dia
HAVING count(*) > 1;

SELECT error('gold_desajuste_distritos tiene distritos normales sin puesto en el ranking')
FROM gold.gold_desajuste_distritos
WHERE NOT atipico AND (puesto_peor_servido_poblacion IS NULL OR puesto_peor_servido_economia IS NULL)
HAVING count(*) > 0;
