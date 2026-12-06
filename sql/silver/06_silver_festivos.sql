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
