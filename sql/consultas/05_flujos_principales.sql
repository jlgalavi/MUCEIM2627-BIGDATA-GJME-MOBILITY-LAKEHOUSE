-- Los 20 pares de distritos con más viajes
-- Viajes de toda la semana entre dos distritos distintos, con sus nombres.
SELECT o.nombre_distrito  AS origen,
       d.nombre_distrito  AS destino,
       round(sum(v.num_viajes)) AS viajes
FROM lake.silver.silver_viajes v
JOIN lake.silver.silver_distritos o ON o.distrito_id = v.distrito_origen_id
JOIN lake.silver.silver_distritos d ON d.distrito_id = v.distrito_destino_id
WHERE v.distrito_origen_id <> v.distrito_destino_id
GROUP BY o.nombre_distrito, d.nombre_distrito
ORDER BY viajes DESC
LIMIT 20
