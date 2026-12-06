-- Zonas de Francia y Portugal
-- Están en silver porque hay viajes hacia ellas; tienen provincia 0 y su código como nombre.
SELECT left(codigo_distrito_mitma, 2) AS pais,
       count(*)                       AS zonas,
       round(sum(superficie_km2))     AS superficie_km2
FROM lake.silver.silver_distritos
WHERE codigo_provincia = 0
GROUP BY pais
ORDER BY pais
