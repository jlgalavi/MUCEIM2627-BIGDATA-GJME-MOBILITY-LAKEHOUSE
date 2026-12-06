-- silver.silver_festivos
-- Una fila por distrito y día festivo. Un día que no está aquí no es festivo.
-- El calendario va por provincia: cada festivo se copia a todos los distritos de esa provincia.

CREATE OR REPLACE TABLE silver.silver_festivos AS
SELECT d.distrito_id,
       strptime(c.fecha_id, '%Y%m%d')::DATE AS fecha,
       CASE c.tipo_dia
           WHEN 'Festivo Nacional'   THEN 'nacional'
           WHEN 'Festivo Autonómico' THEN 'autonomico'
       END AS tipo_festivo
FROM bronze.calendario_festivos c
JOIN silver.silver_distritos d ON d.codigo_provincia = c.codigo_provincia::INT
WHERE c.tipo_dia IN ('Festivo Nacional', 'Festivo Autonómico')
ORDER BY d.distrito_id, fecha;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE silver.silver_festivos IS 'Días festivos de cada distrito. Un día que no está aquí no es festivo';
COMMENT ON COLUMN silver.silver_festivos.distrito_id IS 'Distrito (silver_distritos)';
COMMENT ON COLUMN silver.silver_festivos.fecha IS 'Día festivo';
COMMENT ON COLUMN silver.silver_festivos.tipo_festivo IS 'nacional o autonomico';
