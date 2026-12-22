-- gold.gold_renta_movilidad
-- Una fila por distrito español y tipo de día: viajes por habitante, grupo de renta y grupo de
-- densidad. Pregunta: ¿se mueve más la gente donde hay más renta?
-- Fuentes: gold_dia_distrito y gold_zonas.
--
-- Decisiones:
--   * Viajes que salen del distrito, incluidos los internos, en el día mediano de cada tipo.
--   * grupo_renta: cinco grupos con el mismo número de distritos (1 = menos renta).
--   * grupo_densidad: tres grupos (1 = menos densidad). Sirve para comprobar que el resultado no
--     se debe solo a que en las ciudades haya más renta y más viajes.
--   * Fuera los distritos sin viajes publicados: es falta de muestra, no que nadie se mueva.

CREATE OR REPLACE TABLE gold.gold_renta_movilidad AS
SELECT distrito_id, tipo_dia, renta_eur, habitantes_km2, viajes_habitante,
       ntile(5) OVER (PARTITION BY tipo_dia ORDER BY renta_eur, distrito_id)::INT      AS grupo_renta,
       ntile(3) OVER (PARTITION BY tipo_dia ORDER BY habitantes_km2, distrito_id)::INT AS grupo_densidad
FROM (SELECT z.distrito_id,
             CASE WHEN d.tipo_dia = 'laborable' THEN 'laborable' ELSE 'no_laborable' END AS tipo_dia,
             z.renta_neta_media_persona_eur AS renta_eur,
             z.habitantes_km2,
             median(d.viajes_salida) / any_value(z.poblacion) AS viajes_habitante
      FROM gold.gold_dia_distrito d
      JOIN gold.gold_zonas z ON z.distrito_id = d.distrito_id
      WHERE d.viajes_salida > 0 AND d.tipo_dia <> 'indeterminado'
        AND z.poblacion > 0 AND z.renta_neta_media_persona_eur IS NOT NULL
      GROUP BY ALL)
ORDER BY tipo_dia, distrito_id;

COMMENT ON TABLE gold.gold_renta_movilidad IS 'Viajes por habitante de cada distrito, con su grupo de renta y de densidad';
COMMENT ON COLUMN gold.gold_renta_movilidad.viajes_habitante IS 'Viajes que salen (con los internos) en el día mediano, entre la población. Incluye viajes de gente que no vive allí';
COMMENT ON COLUMN gold.gold_renta_movilidad.grupo_renta IS 'De 1 (menos renta por persona) a 5 (más renta)';
COMMENT ON COLUMN gold.gold_renta_movilidad.grupo_densidad IS 'De 1 (menos habitantes por km2) a 3 (más)';

-- Control: una fila por distrito y tipo de día.
SELECT error('gold_renta_movilidad tiene filas repetidas')
FROM gold.gold_renta_movilidad
HAVING count(*) <> count(DISTINCT (distrito_id, tipo_dia));
