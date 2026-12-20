-- gold.gold_efecto_lluvia
-- Una fila por provincia, tipo de día y si llueve o no: viajes medios y cambio frente a los
-- días secos (pregunta 3: ¿nos movemos menos cuando llueve?).
-- Fuente: gold_dia_distrito.
--
-- Decisiones:
--   * viajes_medios es la media simple de salidas por distrito y día, para describir el grupo.
--   * variacion_pct NO compara esas dos medias. Un día puede llover solo en los distritos
--     grandes de la provincia, y parecería que la lluvia aumenta los viajes. Por eso se usan
--     solo distritos que tienen días de lluvia Y días secos, y cada uno se compara consigo mismo.
--   * Se guardan las dos sumas de la comparación para poder juntar provincias bien:
--     se suman primero y se divide después.
--   * Es una asociación, no una causa. Con una semana solo prueba que el código funciona.

CREATE OR REPLACE TEMP TABLE ll_base AS
SELECT codigo_provincia, tipo_dia, distrito_id, fecha, llueve, viajes_salida
FROM gold.gold_dia_distrito
WHERE llueve IS NOT NULL AND viajes_salida IS NOT NULL AND tipo_dia <> 'indeterminado';

-- Media de cada distrito en sus días de lluvia y en sus días secos.
CREATE OR REPLACE TEMP TABLE ll_distrito AS
SELECT codigo_provincia, tipo_dia, distrito_id,
       avg(CASE WHEN llueve THEN viajes_salida END)     AS media_lluvia,
       avg(CASE WHEN NOT llueve THEN viajes_salida END) AS media_seco
FROM ll_base
GROUP BY 1, 2, 3;

CREATE OR REPLACE TEMP TABLE ll_comparable AS
SELECT codigo_provincia, tipo_dia,
       count(*)          AS distritos_comparables,
       sum(media_lluvia) AS viajes_comparables_lluvia,
       sum(media_seco)   AS viajes_comparables_seco
FROM ll_distrito
WHERE media_lluvia IS NOT NULL AND media_seco IS NOT NULL
GROUP BY 1, 2;

CREATE OR REPLACE TABLE gold.gold_efecto_lluvia AS
SELECT b.codigo_provincia,
       b.tipo_dia,
       b.llueve,
       count(*)                      AS distrito_dias,
       count(DISTINCT b.distrito_id) AS distritos,
       count(DISTINCT b.fecha)       AS dias,
       avg(b.viajes_salida)          AS viajes_medios,
       coalesce(max(c.distritos_comparables), 0) AS distritos_comparables,
       max(c.viajes_comparables_lluvia)          AS viajes_comparables_lluvia,
       max(c.viajes_comparables_seco)            AS viajes_comparables_seco,
       CASE WHEN b.llueve AND max(c.viajes_comparables_seco) > 0
            THEN 100.0 * (max(c.viajes_comparables_lluvia) / max(c.viajes_comparables_seco) - 1)
       END                           AS variacion_pct,
       min(b.fecha)                  AS periodo_inicio,
       max(b.fecha)                  AS periodo_fin
FROM ll_base b
LEFT JOIN ll_comparable c ON c.codigo_provincia = b.codigo_provincia AND c.tipo_dia = b.tipo_dia
GROUP BY b.codigo_provincia, b.tipo_dia, b.llueve
ORDER BY b.codigo_provincia, b.tipo_dia, b.llueve;

COMMENT ON TABLE gold.gold_efecto_lluvia IS 'Viajes en días de lluvia (1 mm o más) frente a días secos, por provincia y tipo de día';
COMMENT ON COLUMN gold.gold_efecto_lluvia.variacion_pct IS 'Cambio en % con lluvia, comparando cada distrito consigo mismo. NULL en la fila seca o sin comparación posible';
COMMENT ON COLUMN gold.gold_efecto_lluvia.distrito_dias IS 'Tamaño de la muestra: distritos x días del grupo';
COMMENT ON COLUMN gold.gold_efecto_lluvia.distritos_comparables IS 'Distritos con días de lluvia y días secos de ese tipo';

-- Control: no se pierde ningún distrito-día de la base.
SELECT error('gold_efecto_lluvia no cuadra con gold_dia_distrito')
WHERE (SELECT coalesce(sum(distrito_dias), 0) FROM gold.gold_efecto_lluvia) <> (SELECT count(*) FROM ll_base);
