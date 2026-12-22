-- gold.gold_lluvia_mismo_dia
-- Una fila por fecha: cuánto se mueven ese día los distritos donde llueve y donde no.
-- Pregunta 3: ¿nos movemos menos cuando llueve?
-- Fuente: gold_dia_distrito.
--
-- Decisiones:
--   * Se compara dentro del MISMO día. Así no se mezcla la lluvia con el día de la semana: en
--     gold_efecto_lluvia, el sábado llovió más que el domingo y parecía que la lluvia animaba a salir.
--   * Cada distrito se mide contra sí mismo: viajes del día entre su mediana en días del mismo tipo.
--     Así no importa que llueva en distritos grandes o pequeños.
--   * De cada lado se toma la mediana de los distritos.
--   * Es una asociación: la lluvia cae por regiones, y ese día podía pasar otra cosa allí.

CREATE OR REPLACE TABLE gold.gold_lluvia_mismo_dia AS
SELECT fecha,
       min(tipo_dia)                                AS tipo_dia,
       count(*) FILTER (llueve)                     AS distritos_lluvia,
       count(*) FILTER (NOT llueve)                 AS distritos_seco,
       100 * (median(relativo) FILTER (llueve) - 1)     AS lluvia_pct,
       100 * (median(relativo) FILTER (NOT llueve) - 1) AS seco_pct,
       lluvia_pct - seco_pct                        AS diferencia_puntos
FROM (SELECT fecha, tipo_dia, llueve,
             viajes_salida / median(viajes_salida) OVER (PARTITION BY distrito_id, tipo_dia) AS relativo
      FROM gold.gold_dia_distrito
      WHERE viajes_salida > 0 AND llueve IS NOT NULL AND tipo_dia <> 'indeterminado')
GROUP BY fecha
ORDER BY fecha;

COMMENT ON TABLE gold.gold_lluvia_mismo_dia IS 'Por fecha: viajes respecto a lo normal en los distritos con lluvia y en los secos';
COMMENT ON COLUMN gold.gold_lluvia_mismo_dia.lluvia_pct IS 'Distritos con lluvia: % de viajes por encima o debajo de su día normal (mediana)';
COMMENT ON COLUMN gold.gold_lluvia_mismo_dia.seco_pct IS 'Lo mismo en los distritos secos ese día';
COMMENT ON COLUMN gold.gold_lluvia_mismo_dia.diferencia_puntos IS 'lluvia_pct - seco_pct. Negativo: menos viajes donde llovió. NULL si falta uno de los dos grupos';
