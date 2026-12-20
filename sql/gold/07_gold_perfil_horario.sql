-- gold.gold_perfil_horario
-- Una fila por provincia de origen, día y hora: cuántos viajes empiezan.
-- Para qué sirve: es la entrada del k-means de la pregunta 1 (días típicos) y la curva que se
-- dibuja. Sumando las provincias sale el perfil de toda España.
-- Fuente: silver_viajes.
--
-- Decisiones:
--   * Están las 24 horas de cada día. Si en una hora no hay viajes publicados, vale 0.
--   * La provincia 0 reúne los viajes que empiezan en Francia o Portugal.
--   * tipo_dia es nacional: solo son 'festivo' las fiestas nacionales no sustituibles
--     (marca_boe = '*'). NO entra en el k-means: sirve para comprobar los grupos después.

CREATE OR REPLACE TEMP TABLE ph_dias AS
SELECT DISTINCT fecha_hora::DATE AS fecha
FROM silver.silver_viajes;

CREATE OR REPLACE TEMP TABLE ph_viajes AS
SELECT d.codigo_provincia,
       v.fecha_hora::DATE AS fecha,
       hour(v.fecha_hora) AS hora,
       sum(v.num_viajes)  AS viajes
FROM silver.silver_viajes v
JOIN silver.silver_distritos d ON d.distrito_id = v.distrito_origen_id
GROUP BY 1, 2, 3;

CREATE OR REPLACE TABLE gold.gold_perfil_horario AS
SELECT p.codigo_provincia,
       x.fecha,
       h.hora::INT AS hora,
       CASE WHEN n.fecha_id IS NOT NULL THEN 'festivo'
            WHEN isodow(x.fecha) >= 6   THEN 'fin_de_semana'
            ELSE 'laborable' END AS tipo_dia,
       coalesce(v.viajes, 0) AS viajes
FROM (SELECT DISTINCT codigo_provincia FROM silver.silver_distritos) p
CROSS JOIN ph_dias x
CROSS JOIN range(24) h(hora)
LEFT JOIN ph_viajes v ON v.codigo_provincia = p.codigo_provincia AND v.fecha = x.fecha AND v.hora = h.hora
LEFT JOIN (SELECT DISTINCT fecha_id FROM bronze.calendario_festivos WHERE marca_boe = '*') n
       ON n.fecha_id = strftime(x.fecha, '%Y%m%d')
ORDER BY x.fecha, p.codigo_provincia, h.hora;

COMMENT ON TABLE gold.gold_perfil_horario IS 'Viajes que empiezan en cada hora, por día y provincia de origen (0 = extranjero)';
COMMENT ON COLUMN gold.gold_perfil_horario.tipo_dia IS 'laborable, fin_de_semana o festivo nacional. No entra en el k-means';

-- Control: suma lo mismo que silver.
SELECT error('gold_perfil_horario no cuadra con silver_viajes')
FROM (SELECT (SELECT sum(viajes) FROM gold.gold_perfil_horario) AS en_gold,
             (SELECT sum(num_viajes) FROM silver.silver_viajes) AS en_silver)
WHERE abs(en_gold - en_silver) > 1e-6 * en_silver;
