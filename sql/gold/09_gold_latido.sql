-- gold.gold_latido
-- Una fila por distrito español, tipo de día y hora: viajes que entran y que salen en un día
-- medio, y cuánta gente ha ganado o perdido el distrito desde medianoche.
-- Para qué sirve: enseña qué zonas se llenan (trabajo, estudio) y cuáles se vacían (dormitorio).
-- Fuentes: silver_viajes, gold_dia_distrito y gold_zonas.
--
-- Decisiones:
--   * Sin viajes internos: no cambian cuánta gente hay en el distrito.
--   * La media divide entre todos los días de ese tipo, no solo entre los que tienen viajes.
--   * 'no_laborable' junta fin de semana y festivo, igual que gold_demanda_real.
--   * Es un saldo de VIAJES contados por su hora de salida. No es la población exacta de cada hora.

CREATE OR REPLACE TEMP TABLE lt_tipo AS
SELECT distrito_id, fecha,
       CASE WHEN tipo_dia = 'laborable' THEN 'laborable' ELSE 'no_laborable' END AS tipo_dia
FROM gold.gold_dia_distrito
WHERE tipo_dia <> 'indeterminado';

CREATE OR REPLACE TEMP TABLE lt_dias AS
SELECT distrito_id, tipo_dia, count(*) AS dias
FROM lt_tipo
GROUP BY 1, 2;

CREATE OR REPLACE TEMP TABLE lt_movimientos AS
SELECT distrito_id, fecha, hora, sum(entradas) AS entradas, sum(salidas) AS salidas
FROM (SELECT distrito_origen_id AS distrito_id, fecha_hora::DATE AS fecha, hour(fecha_hora) AS hora,
             0.0 AS entradas, num_viajes AS salidas
      FROM silver.silver_viajes
      WHERE distrito_origen_id <> distrito_destino_id
      UNION ALL
      SELECT distrito_destino_id, fecha_hora::DATE, hour(fecha_hora), num_viajes, 0.0
      FROM silver.silver_viajes
      WHERE distrito_origen_id <> distrito_destino_id) m
GROUP BY 1, 2, 3;

CREATE OR REPLACE TEMP TABLE lt_sumas AS
SELECT m.distrito_id, t.tipo_dia, m.hora, sum(m.entradas) AS entradas, sum(m.salidas) AS salidas
FROM lt_movimientos m
JOIN lt_tipo t ON t.distrito_id = m.distrito_id AND t.fecha = m.fecha
GROUP BY 1, 2, 3;

CREATE OR REPLACE TEMP TABLE lt_medias AS
SELECT n.distrito_id, n.tipo_dia, h.hora::INT AS hora, n.dias,
       coalesce(s.entradas, 0) / n.dias AS entradas,
       coalesce(s.salidas, 0) / n.dias  AS salidas
FROM lt_dias n
CROSS JOIN range(24) h(hora)
LEFT JOIN lt_sumas s ON s.distrito_id = n.distrito_id AND s.tipo_dia = n.tipo_dia AND s.hora = h.hora;

CREATE OR REPLACE TABLE gold.gold_latido AS
SELECT a.distrito_id, a.tipo_dia, a.hora, a.dias, a.entradas, a.salidas, a.saldo_acumulado,
       CASE WHEN z.poblacion > 0 THEN 1000.0 * a.saldo_acumulado / z.poblacion END AS saldo_por_1000_hab
FROM (SELECT *, sum(entradas - salidas) OVER (PARTITION BY distrito_id, tipo_dia ORDER BY hora) AS saldo_acumulado
      FROM lt_medias) a
JOIN gold.gold_zonas z ON z.distrito_id = a.distrito_id
ORDER BY a.distrito_id, a.tipo_dia, a.hora;

COMMENT ON TABLE gold.gold_latido IS 'Entradas, salidas y saldo acumulado de cada distrito por hora, en un día medio laborable o no laborable';
COMMENT ON COLUMN gold.gold_latido.saldo_acumulado IS 'Entradas menos salidas sumadas desde las 00 h hasta esa hora';
COMMENT ON COLUMN gold.gold_latido.saldo_por_1000_hab IS 'Saldo acumulado por cada 1.000 habitantes del distrito';

-- Control: 24 horas por distrito y tipo de día.
SELECT error('gold_latido no tiene 24 horas por distrito y tipo de día')
WHERE (SELECT count(*) FROM gold.gold_latido) <> 24 * (SELECT count(*) FROM lt_dias);
