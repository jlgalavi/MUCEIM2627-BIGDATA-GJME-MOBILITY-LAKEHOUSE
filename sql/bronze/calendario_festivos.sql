-- bronze.calendario_festivos
-- Fuente: calendario laboral 2023 por provincia construido por el grupo a partir del BOE
-- (BOE-A-2022-16755). Una fila por día y provincia; tipo_dia dice si es laborable,
-- fin de semana, festivo nacional o festivo autonómico.
CREATE OR REPLACE TABLE bronze.calendario_festivos AS
SELECT *
FROM read_csv('$datos/calendario/calendario_provincias_2023.csv',
              delim = ';', header = true, all_varchar = true);
