-- ¿Cuadran los viajes con bronze, día a día?
-- Viajes en bronze = viajes en silver + viajes con 'externo' (descartados).
-- La diferencia final no es exactamente 0 por sumar decimales en distinto orden.
WITH en_bronze AS (
    SELECT strptime(fecha, '%Y%m%d')::DATE AS dia, sum(viajes::DOUBLE) AS viajes
    FROM lake.bronze.viajes_distritos
    GROUP BY dia
),
en_silver AS (
    SELECT fecha_hora::DATE AS dia, sum(num_viajes) AS viajes
    FROM lake.silver.silver_viajes
    GROUP BY dia
),
descartados AS (
    SELECT dia, cantidad AS viajes
    FROM lake.control.descartes
    WHERE tabla = 'silver_viajes'
)
SELECT b.dia,
       round(b.viajes)                       AS viajes_bronze,
       round(s.viajes)                       AS viajes_silver,
       round(d.viajes)                       AS viajes_externo,
       round(b.viajes - s.viajes - d.viajes, 3) AS diferencia
FROM en_bronze b
JOIN en_silver s USING (dia)
JOIN descartados d USING (dia)
ORDER BY b.dia
