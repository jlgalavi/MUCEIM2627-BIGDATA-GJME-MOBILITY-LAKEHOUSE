-- gold.gold_demanda_real
-- Una fila por distrito de origen, distrito de destino y tipo de día: viajes en un día
-- medio de ese tipo. Es la demanda REAL observada por MITMA (pregunta de negocio 2).
-- Fuentes: silver.silver_viajes (viajes por hora), silver.silver_festivos y el calendario.
--
-- Decisiones:
--   * Tipo de día: 'laborable' o 'no_laborable' (sábado, domingo o festivo en la provincia
--     del distrito de origen). La movilidad de un lunes y la de un domingo son muy distintas;
--     si se mezclan, la media no describe ningún día real.
--   * La media divide entre TODOS los días de ese tipo con muestra, no solo entre los días en
--     que hubo viajes. Un par con viajes solo un día de cinco tiene una media de 1/5 de ese
--     valor: los días sin viajes cuentan como 0.
--   * Un distrito español sin ningún viaje en todo el día (ni sale, ni llega, ni interno) no
--     tiene muestra de MITMA ese día. No es un 0: ese día no cuenta para sus pares. Si contara,
--     su media saldría más baja de lo real. Francia y Portugal no llevan este control: MITMA
--     no avisa de su falta de muestra y pocos viajes allí es lo normal.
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

-- Viajes por día y par (se suman las 24 horas).
CREATE OR REPLACE TEMP TABLE viajes_diarios AS
SELECT fecha_hora::DATE AS fecha,
       distrito_origen_id,
       distrito_destino_id,
       sum(num_viajes) AS viajes
FROM silver.silver_viajes
GROUP BY ALL;

-- Distritos españoles sin ningún viaje un día: ese día no tienen muestra.
CREATE OR REPLACE TEMP TABLE sin_muestra AS
SELECT d.distrito_id, x.fecha
FROM silver.silver_distritos d
CROSS JOIN dias x
WHERE d.codigo_provincia <> 0
  AND NOT EXISTS (FROM viajes_diarios v WHERE v.fecha = x.fecha AND v.distrito_origen_id = d.distrito_id)
  AND NOT EXISTS (FROM viajes_diarios v WHERE v.fecha = x.fecha AND v.distrito_destino_id = d.distrito_id);

-- El divisor de la media de un par son los días en que origen y destino tienen muestra.
-- Primero, los días de cada tipo en que la tiene el origen...
CREATE OR REPLACE TEMP TABLE dias_origen AS
SELECT t.distrito_id, t.tipo_dia, count(*) AS dias
FROM tipo_dia_distrito t
ANTI JOIN sin_muestra s ON s.distrito_id = t.distrito_id AND s.fecha = t.fecha
GROUP BY t.distrito_id, t.tipo_dia;

-- ...y de esos, los que hay que restar porque no la tiene el destino.
CREATE OR REPLACE TEMP TABLE dias_sin_destino AS
SELECT t.distrito_id AS distrito_origen_id, m.distrito_id AS distrito_destino_id, t.tipo_dia, count(*) AS dias
FROM sin_muestra m
JOIN tipo_dia_distrito t ON t.fecha = m.fecha
ANTI JOIN sin_muestra s ON s.distrito_id = t.distrito_id AND s.fecha = t.fecha
GROUP BY t.distrito_id, m.distrito_id, t.tipo_dia;

CREATE OR REPLACE TABLE gold.gold_demanda_real AS
SELECT v.distrito_origen_id,
       v.distrito_destino_id,
       t.tipo_dia,
       sum(v.viajes) / (n.dias - coalesce(r.dias, 0)) AS viajes_dia_medio,
       count(*)::INT                                  AS dias_con_viajes,
       (n.dias - coalesce(r.dias, 0))::INT            AS dias_del_tipo
FROM viajes_diarios v
JOIN tipo_dia_distrito t ON t.distrito_id = v.distrito_origen_id AND t.fecha = v.fecha
JOIN dias_origen n       ON n.distrito_id = v.distrito_origen_id AND n.tipo_dia = t.tipo_dia
LEFT JOIN dias_sin_destino r ON r.distrito_origen_id = v.distrito_origen_id
                            AND r.distrito_destino_id = v.distrito_destino_id AND r.tipo_dia = t.tipo_dia
GROUP BY v.distrito_origen_id, v.distrito_destino_id, t.tipo_dia, n.dias, r.dias
ORDER BY v.distrito_origen_id, v.distrito_destino_id, t.tipo_dia;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE gold.gold_demanda_real IS 'Viajes reales (MITMA) en un día medio laborable o no laborable, por par de distritos';
COMMENT ON COLUMN gold.gold_demanda_real.distrito_origen_id IS 'Distrito de origen (silver_distritos)';
COMMENT ON COLUMN gold.gold_demanda_real.distrito_destino_id IS 'Distrito de destino (silver_distritos)';
COMMENT ON COLUMN gold.gold_demanda_real.tipo_dia IS 'laborable o no_laborable (sábado, domingo o festivo en la provincia de origen)';
COMMENT ON COLUMN gold.gold_demanda_real.viajes_dia_medio IS 'Viajes en un día medio de ese tipo (los días con muestra y sin viajes cuentan como 0)';
COMMENT ON COLUMN gold.gold_demanda_real.dias_con_viajes IS 'Días de ese tipo en que el par tuvo algún viaje';
COMMENT ON COLUMN gold.gold_demanda_real.dias_del_tipo IS 'Días de ese tipo en que origen y destino tienen muestra (el divisor de la media)';

-- Control: deshaciendo la media (media x días) salen los mismos viajes que en silver.
SELECT error('gold_demanda_real no cuadra con silver_viajes')
FROM (SELECT (SELECT sum(viajes_dia_medio * dias_del_tipo) FROM gold.gold_demanda_real) AS en_gold,
             (SELECT sum(num_viajes) FROM silver.silver_viajes) AS en_silver)
WHERE abs(en_gold - en_silver) > 1e-6 * en_silver;
