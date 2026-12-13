-- Zonas de Francia y Portugal
-- Están en Silver porque hay viajes hacia ellas.
SELECT left(codigo_distrito_mitma, 2) AS pais,
       count(*)                       AS zonas,
       round(sum(superficie_km2))     AS superficie_km2
FROM lake.silver.silver_distritos
WHERE tipo_zona = 'extranjero'
GROUP BY pais
ORDER BY pais
