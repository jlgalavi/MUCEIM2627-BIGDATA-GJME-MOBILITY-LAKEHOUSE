-- Festivos confirmados para todo el ámbito de la provincia.
CREATE OR REPLACE TABLE silver.silver_festivos AS
SELECT d.distrito_id,
       strptime(c.fecha_id, '%Y%m%d')::DATE AS fecha,
       CASE WHEN c.marca_boe = '***' THEN 'autonomico' ELSE 'nacional' END AS tipo_festivo
FROM bronze.calendario_festivos c
JOIN silver.silver_distritos d ON d.codigo_provincia = c.codigo_provincia::INT
WHERE c.es_festivo_base AND NOT c.requiere_territorio;

COMMENT ON TABLE silver.silver_festivos IS 'Festivos BOE confirmados por distrito y fecha';

-- Retira el calendario provincial Silver de la versión anterior.
DROP TABLE IF EXISTS silver.silver_calendario;
