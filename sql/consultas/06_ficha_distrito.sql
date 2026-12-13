-- Ficha de un distrito: todas las tablas juntas
-- Ejemplo de la estrella: todo se une por distrito_id. Cambia el nombre del distrito.
SELECT d.distrito_id,
       d.nombre_distrito,
       d.nombre_municipio_mitma,
       d.nombre_gau_mitma,
       d.codigo_provincia,
       round(d.superficie_km2, 2)                       AS superficie_km2,
       p.poblacion,
       round(p.poblacion / d.superficie_km2)            AS habitantes_km2,
       round(e.renta_neta_media_persona_eur)            AS renta_persona_eur,
       m.fecha,
       m.temperatura_media_c,
       m.precipitacion_mm
FROM lake.silver.silver_distritos d
JOIN lake.silver.silver_demografia p   ON p.distrito_id = d.distrito_id
JOIN lake.silver.silver_economia e     ON e.distrito_id = d.distrito_id
JOIN lake.silver.silver_meteorologia m ON m.distrito_id = d.distrito_id
WHERE d.nombre_distrito = 'Madrid distrito 01'
ORDER BY m.fecha
