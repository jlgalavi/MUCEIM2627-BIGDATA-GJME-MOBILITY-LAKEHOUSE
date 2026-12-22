-- gold.gold_desajuste_distritos
-- Una fila por distrito y tipo de día: cuánto se mueve su gente de verdad frente a lo que
-- predice el modelo gravitacional, y su puesto en el ranking de peor a mejor servido
-- (pregunta de negocio 2: ¿dónde falta más infraestructura de transporte?).
-- Fuentes: gold.gold_gravedad, silver.silver_demografia, silver.silver_economia y
-- silver.silver_distritos (nombre y municipio, para que el análisis lea solo de gold).
--
-- Cómo se lee:
--   indice_servicio = 1   su gente se mueve como la de los distritos que se le parecen.
--   indice_servicio < 1   se mueve MENOS: candidato a estar mal servido.
--   indice_servicio > 1   se mueve más: bien servido, o un nodo (aeropuerto, polígono...).
--
-- Decisiones:
--   * Se suman los viajes que salen Y los que llegan, sin los internos, y se dividen entre la
--     población. Así se comparan bien distritos grandes y pequeños.
--   * Cada distrito se compara con sus 100 distritos MÁS PARECIDOS en cuatro rasgos: población,
--     renta por persona, densidad y demanda cercana (la que da el modelo gravitacional por
--     habitante: cuánta gente y renta tiene alrededor). Los viajes esperados son la mediana de
--     los parecidos por la población del distrito.
--   * Por qué no basta con real / gravedad: P·E/d² suma cada zona densa cercana sin límite de
--     viajes por persona. En el centro de Madrid daba diez veces los viajes reales y ponía a
--     Madrid y Barcelona como lo peor servido de España. Aquí la gravedad solo ayuda a
--     encontrar distritos parecidos.
--   * Los rasgos van en logaritmo y divididos entre su desviación típica, para que ninguno
--     mande más que otro por sus unidades.
--   * Un distrito con 0 viajes no es un distrito sin transporte: MITMA no tenía muestra. Se
--     marca como atípico, queda fuera del ranking y no se usa para comparar a los demás.
--   * Atípicos con la MAD (desviación absoluta mediana): más de 3 MAD normalizadas de la
--     mediana de sus parecidos. Se quedan en la tabla, marcados, pero fuera del ranking.
--   * Ranking ponderado: ln(índice) por el peso del distrito (población o renta total). Un
--     desajuste pesa más donde vive más gente. Puesto 1 = peor servido.

-- Viajes reales y según la gravedad de cada distrito: salientes + entrantes.
CREATE OR REPLACE TEMP TABLE por_distrito AS
SELECT distrito_id,
       tipo_dia,
       sum(viajes_reales)    AS viajes_reales,
       sum(viajes_estimados) AS viajes_gravedad
FROM (SELECT distrito_origen_id AS distrito_id, tipo_dia, viajes_reales, viajes_estimados
      FROM gold.gold_gravedad
      UNION ALL
      SELECT distrito_destino_id, tipo_dia, viajes_reales, viajes_estimados
      FROM gold.gold_gravedad)
GROUP BY distrito_id, tipo_dia;

-- Datos de cada distrito y sus cuatro rasgos en logaritmo (el +1 evita ln(0)).
CREATE OR REPLACE TEMP TABLE fichas AS
SELECT v.*,
       s.nombre_distrito,
       s.codigo_municipio_mitma,
       s.codigo_provincia,
       p.poblacion,
       p.poblacion * e.renta_neta_media_persona_eur / 1e6 AS renta_total_meur,
       ln(v.viajes_reales / p.poblacion)                  AS log_viajes_persona,
       ln(p.poblacion)                                    AS r_poblacion,
       ln(e.renta_neta_media_persona_eur + 1)             AS r_renta,
       ln(coalesce(p.poblacion / nullif(s.superficie_km2, 0), 0) + 1) AS r_densidad,
       ln(v.viajes_gravedad / p.poblacion + 1)            AS r_demanda
FROM (SELECT * REPLACE (nullif(viajes_reales, 0) AS viajes_reales) FROM por_distrito) v
JOIN silver.silver_distritos s  ON s.distrito_id = v.distrito_id
JOIN silver.silver_demografia p ON p.distrito_id = v.distrito_id
JOIN silver.silver_economia e   ON e.distrito_id = p.distrito_id AND e.anio = p.anio
WHERE p.anio = (SELECT max(anio) FROM silver.silver_demografia);

-- Misma escala para los cuatro. Si un rasgo no varía, no cuenta.
CREATE OR REPLACE TEMP TABLE rasgos AS
SELECT distrito_id, tipo_dia, log_viajes_persona,
       coalesce(r_poblacion / nullif(stddev_pop(r_poblacion) OVER t, 0), 0) AS a,
       coalesce(r_renta     / nullif(stddev_pop(r_renta)     OVER t, 0), 0) AS b,
       coalesce(r_densidad  / nullif(stddev_pop(r_densidad)  OVER t, 0), 0) AS c,
       coalesce(r_demanda   / nullif(stddev_pop(r_demanda)   OVER t, 0), 0) AS d
FROM fichas
WINDOW t AS (PARTITION BY tipo_dia);

-- Los 100 más parecidos (menor distancia entre rasgos) y lo que se mueve su gente.
CREATE OR REPLACE TEMP TABLE parecidos AS
SELECT distrito_id, tipo_dia,
       list_median([v.viajes FOR v IN lista])           AS mediana_parecidos,
       list_aggregate([v.viajes FOR v IN lista], 'mad') AS mad_parecidos,
       [v.id FOR v IN lista]                            AS parecidos_ids  -- del más al menos parecido
FROM (SELECT x.distrito_id, x.tipo_dia,
             min_by({'id': y.distrito_id, 'viajes': y.log_viajes_persona},
                    (x.a - y.a)^2 + (x.b - y.b)^2 + (x.c - y.c)^2 + (x.d - y.d)^2, 100) AS lista
      FROM rasgos x
      JOIN rasgos y ON y.tipo_dia = x.tipo_dia AND y.distrito_id <> x.distrito_id
      WHERE y.log_viajes_persona IS NOT NULL
      GROUP BY x.distrito_id, x.tipo_dia);

CREATE OR REPLACE TEMP TABLE puntuado AS
SELECT f.*,
       exp(p.mediana_parecidos) * f.poblacion                   AS viajes_estimados,
       coalesce(f.log_viajes_persona - p.mediana_parecidos, 0)  AS desajuste_log,
       -- z robusto: 1,4826 · MAD es la desviación típica si los datos fueran normales.
       CASE WHEN p.mad_parecidos > 0
            THEN coalesce((f.log_viajes_persona - p.mediana_parecidos) / (1.4826 * p.mad_parecidos), 0)
            ELSE 0 END                                          AS z_robusto,
       f.viajes_reales IS NULL                                  AS sin_muestra
FROM fichas f
LEFT JOIN parecidos p ON p.distrito_id = f.distrito_id AND p.tipo_dia = f.tipo_dia;

CREATE OR REPLACE TABLE gold.gold_desajuste_distritos AS
SELECT *,
       CASE WHEN NOT atipico THEN rank() OVER (PARTITION BY tipo_dia, atipico ORDER BY puntuacion_poblacion) END
           AS puesto_peor_servido_poblacion,
       CASE WHEN NOT atipico THEN rank() OVER (PARTITION BY tipo_dia, atipico ORDER BY puntuacion_economica) END
           AS puesto_peor_servido_economia
FROM (SELECT distrito_id,
             nombre_distrito,
             codigo_municipio_mitma,
             codigo_provincia,
             tipo_dia,
             poblacion,
             renta_total_meur,
             coalesce(viajes_reales, 0) AS viajes_reales,
             viajes_estimados,
             CASE WHEN sin_muestra THEN 0 ELSE exp(desajuste_log) END AS indice_servicio,
             z_robusto,
             sin_muestra OR abs(z_robusto) > 3 AS atipico,
             desajuste_log * poblacion / avg(poblacion) OVER ()               AS puntuacion_poblacion,
             desajuste_log * renta_total_meur / avg(renta_total_meur) OVER () AS puntuacion_economica
      FROM puntuado)
ORDER BY tipo_dia, puesto_peor_servido_poblacion NULLS LAST;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE gold.gold_desajuste_distritos IS 'Viajes reales de cada distrito frente a los de sus 100 distritos más parecidos, con ranking de peor a mejor servido';
COMMENT ON COLUMN gold.gold_desajuste_distritos.distrito_id IS 'Distrito (silver_distritos)';
COMMENT ON COLUMN gold.gold_desajuste_distritos.nombre_distrito IS 'Nombre MITMA del distrito';
COMMENT ON COLUMN gold.gold_desajuste_distritos.codigo_municipio_mitma IS 'Municipio MITMA al que pertenece';
COMMENT ON COLUMN gold.gold_desajuste_distritos.codigo_provincia IS 'Provincia INE';
COMMENT ON COLUMN gold.gold_desajuste_distritos.tipo_dia IS 'laborable o no_laborable';
COMMENT ON COLUMN gold.gold_desajuste_distritos.poblacion IS 'Población del distrito';
COMMENT ON COLUMN gold.gold_desajuste_distritos.renta_total_meur IS 'Renta total del distrito en millones de euros (población x renta media)';
COMMENT ON COLUMN gold.gold_desajuste_distritos.viajes_reales IS 'Viajes reales salientes + entrantes en un día medio (sin los internos)';
COMMENT ON COLUMN gold.gold_desajuste_distritos.viajes_estimados IS 'Viajes esperados: mediana de viajes por persona de sus 100 distritos más parecidos x su población';
COMMENT ON COLUMN gold.gold_desajuste_distritos.indice_servicio IS 'Reales / estimados: 1 = como sus 100 distritos más parecidos; <1 se mueve menos; >1 más. 0 = sin muestra';
COMMENT ON COLUMN gold.gold_desajuste_distritos.z_robusto IS 'Distancia a la mediana de sus distritos más parecidos, en MAD normalizadas';
COMMENT ON COLUMN gold.gold_desajuste_distritos.atipico IS 'true si |z_robusto| > 3 o no hay muestra: se deja fuera del ranking';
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
