-- gold.gold_dia_distrito
-- Una fila por distrito español y día: viajes que salen y que llegan, tiempo y tipo de día.
-- Para qué sirve: es la base de la pregunta 3 (lluvia) y del latido de la ciudad.
-- Fuentes: silver_viajes, silver_meteorologia, silver_festivos y el calendario de Bronze.
--
-- Decisiones:
--   * Salidas y llegadas incluyen los viajes internos del distrito y los que van o vienen
--     de Francia y Portugal. Los internos se guardan también aparte.
--   * llueve = 1 mm o más. Si AEMET no midió, queda NULL: no es lo mismo que "no llovió".
--   * tipo_dia: primero festivo, después fin de semana. Si el festivo solo afecta a parte de
--     la provincia y no se sabe a cuál, el día queda 'indeterminado'.
--   * Un distrito sin viajes publicados un día queda NULL, no 0: puede ser falta de muestra.

CREATE OR REPLACE TEMP TABLE dd_dias AS
SELECT DISTINCT fecha_hora::DATE AS fecha
FROM silver.silver_viajes;

CREATE OR REPLACE TEMP TABLE dd_salidas AS
SELECT fecha_hora::DATE AS fecha,
       distrito_origen_id AS distrito_id,
       sum(num_viajes) AS viajes_salida,
       sum(CASE WHEN distrito_origen_id = distrito_destino_id THEN num_viajes ELSE 0 END) AS viajes_internos
FROM silver.silver_viajes
GROUP BY 1, 2;

CREATE OR REPLACE TEMP TABLE dd_llegadas AS
SELECT fecha_hora::DATE AS fecha,
       distrito_destino_id AS distrito_id,
       sum(num_viajes) AS viajes_llegada
FROM silver.silver_viajes
GROUP BY 1, 2;

CREATE OR REPLACE TABLE gold.gold_dia_distrito AS
SELECT d.distrito_id,
       x.fecha,
       d.codigo_provincia,
       CASE WHEN f.distrito_id IS NOT NULL THEN 'festivo'
            WHEN isodow(x.fecha) >= 6      THEN 'fin_de_semana'
            WHEN c.requiere_territorio     THEN 'indeterminado'
            ELSE 'laborable' END AS tipo_dia,
       s.viajes_salida,
       l.viajes_llegada,
       s.viajes_internos,
       m.temperatura_media_c,
       m.precipitacion_mm,
       m.precipitacion_mm >= 1 AS llueve
FROM silver.silver_distritos d
CROSS JOIN dd_dias x
LEFT JOIN dd_salidas s                 ON s.distrito_id = d.distrito_id AND s.fecha = x.fecha
LEFT JOIN dd_llegadas l                ON l.distrito_id = d.distrito_id AND l.fecha = x.fecha
LEFT JOIN silver.silver_meteorologia m ON m.distrito_id = d.distrito_id AND m.fecha = x.fecha
LEFT JOIN silver.silver_festivos f     ON f.distrito_id = d.distrito_id AND f.fecha = x.fecha
LEFT JOIN bronze.calendario_festivos c ON c.codigo_provincia::INT = d.codigo_provincia
                                      AND c.fecha_id = strftime(x.fecha, '%Y%m%d')
WHERE d.codigo_provincia <> 0
ORDER BY x.fecha, d.distrito_id;

COMMENT ON TABLE gold.gold_dia_distrito IS 'Viajes, tiempo y tipo de día de cada distrito español y fecha';
COMMENT ON COLUMN gold.gold_dia_distrito.tipo_dia IS 'laborable, fin_de_semana, festivo o indeterminado (festivo de ámbito local sin asignar)';
COMMENT ON COLUMN gold.gold_dia_distrito.llueve IS 'true si la precipitación del día es de 1 mm o más; NULL si no hay medición';

-- Control: una fila por distrito y día.
SELECT error('gold_dia_distrito tiene filas repetidas')
FROM gold.gold_dia_distrito
HAVING count(*) <> count(DISTINCT (distrito_id, fecha));

-- Control: las salidas cuadran con silver, sin contar los viajes que empiezan en el extranjero.
SELECT error('Las salidas de gold_dia_distrito no cuadran con silver_viajes')
FROM (SELECT (SELECT coalesce(sum(viajes_salida), 0) FROM gold.gold_dia_distrito) AS en_gold,
             (SELECT coalesce(sum(v.num_viajes), 0)
              FROM silver.silver_viajes v
              JOIN silver.silver_distritos d ON d.distrito_id = v.distrito_origen_id
              WHERE d.codigo_provincia <> 0) AS en_silver)
WHERE abs(en_gold - en_silver) > 1e-6 * en_silver;
