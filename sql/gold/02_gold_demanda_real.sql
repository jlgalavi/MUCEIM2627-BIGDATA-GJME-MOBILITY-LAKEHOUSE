-- gold.gold_demanda_real
-- Una fila por distrito de origen, distrito de destino y tipo de día: viajes en un día
-- medio de ese tipo. Es la demanda REAL observada por MITMA (pregunta de negocio 2).
-- Fuentes: silver.silver_viajes (viajes por hora), silver.silver_festivos y el calendario.
--
-- Decisiones:
--   * Tipo de día: 'laborable' o 'no_laborable' (sábado, domingo o festivo en la provincia
--     del distrito de origen). La movilidad de un lunes y la de un domingo son muy distintas;
--     si se mezclan, la media no describe ningún día real.
--   * La media divide entre TODOS los días de ese tipo, no solo entre los días en que hubo
--     viajes. Un par con viajes solo un día de cinco tiene una media de 1/5 de ese valor:
--     los días sin viajes cuentan como 0.
--   * Se incluyen los viajes dentro del mismo distrito (origen = destino). El modelo
--     gravitacional los deja fuera, pero son demanda real y sirven para otras preguntas.

-- Días que hay cargados en silver (ahora mismo, la semana del 9 al 15 de marzo de 2023).
CREATE OR REPLACE TEMP TABLE dias AS
SELECT DISTINCT fecha_hora::DATE AS fecha
FROM silver.silver_viajes;

-- Tipo de cada día para cada distrito: el festivo depende de la provincia.
-- isodow: 1 = lunes ... 6 = sábado, 7 = domingo.
CREATE OR REPLACE TEMP TABLE tipo_dia_distrito AS
SELECT d.distrito_id,
       x.fecha,
       CASE WHEN f.distrito_id IS NOT NULL OR isodow(x.fecha) IN (6, 7)
            THEN 'no_laborable' ELSE 'laborable' END AS tipo_dia
FROM silver.silver_distritos d
CROSS JOIN dias x
LEFT JOIN silver.silver_festivos f ON f.distrito_id = d.distrito_id AND f.fecha = x.fecha;

-- Cuántos días de cada tipo tiene cada distrito: es el divisor de la media.
CREATE OR REPLACE TEMP TABLE dias_por_tipo AS
SELECT distrito_id, tipo_dia, count(*) AS dias
FROM tipo_dia_distrito
GROUP BY distrito_id, tipo_dia;

-- Viajes por día y par (se suman las 24 horas).
CREATE OR REPLACE TEMP TABLE viajes_diarios AS
SELECT fecha_hora::DATE AS fecha,
       distrito_origen_id,
       distrito_destino_id,
       sum(num_viajes) AS viajes
FROM silver.silver_viajes
GROUP BY ALL;

CREATE OR REPLACE TABLE gold.gold_demanda_real AS
SELECT v.distrito_origen_id,
       v.distrito_destino_id,
       t.tipo_dia,
       sum(v.viajes) / n.dias AS viajes_dia_medio,
       count(*)::INT          AS dias_con_viajes,
       n.dias::INT            AS dias_del_tipo
FROM viajes_diarios v
JOIN tipo_dia_distrito t ON t.distrito_id = v.distrito_origen_id AND t.fecha = v.fecha
JOIN dias_por_tipo n     ON n.distrito_id = v.distrito_origen_id AND n.tipo_dia = t.tipo_dia
GROUP BY v.distrito_origen_id, v.distrito_destino_id, t.tipo_dia, n.dias
ORDER BY v.distrito_origen_id, v.distrito_destino_id, t.tipo_dia;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE gold.gold_demanda_real IS 'Viajes reales (MITMA) en un día medio laborable o no laborable, por par de distritos';
COMMENT ON COLUMN gold.gold_demanda_real.distrito_origen_id IS 'Distrito de origen (silver_distritos)';
COMMENT ON COLUMN gold.gold_demanda_real.distrito_destino_id IS 'Distrito de destino (silver_distritos)';
COMMENT ON COLUMN gold.gold_demanda_real.tipo_dia IS 'laborable o no_laborable (sábado, domingo o festivo en la provincia de origen)';
COMMENT ON COLUMN gold.gold_demanda_real.viajes_dia_medio IS 'Viajes en un día medio de ese tipo (los días sin viajes cuentan como 0)';
COMMENT ON COLUMN gold.gold_demanda_real.dias_con_viajes IS 'Días de ese tipo en que el par tuvo algún viaje';
COMMENT ON COLUMN gold.gold_demanda_real.dias_del_tipo IS 'Días de ese tipo cargados en silver (el divisor de la media)';

-- Control: deshaciendo la media (media x días) salen los mismos viajes que en silver.
SELECT error('gold_demanda_real no cuadra con silver_viajes')
FROM (SELECT (SELECT sum(viajes_dia_medio * dias_del_tipo) FROM gold.gold_demanda_real) AS en_gold,
             (SELECT sum(num_viajes) FROM silver.silver_viajes) AS en_silver)
WHERE abs(en_gold - en_silver) > 1e-6 * en_silver;
