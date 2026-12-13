CREATE OR REPLACE TABLE bronze.calendario_festivos AS
SELECT fecha_id, codigo_provincia, es_fin_de_semana::BOOLEAN AS es_fin_de_semana,
       es_festivo_base::BOOLEAN AS es_festivo_base, marca_boe,
       requiere_territorio::BOOLEAN AS requiere_territorio
FROM read_csv('$datos/calendario/boe_2023/base_provincial.csv',
              delim = ';', header = true, all_varchar = true);

-- Cobertura completa y una sola fila por provincia y día.
SELECT error('El calendario BOE debe tener una fila por provincia y día de 2023')
FROM bronze.calendario_festivos
HAVING count(*) <> 52 * 365
    OR count(DISTINCT (fecha_id, codigo_provincia)) <> count(*);

SELECT error('El calendario BOE tiene una fecha, provincia o indicador inválido')
FROM bronze.calendario_festivos
WHERE NOT coalesce(regexp_full_match(fecha_id, '2023[0-9]{4}'), false)
   OR NOT coalesce(regexp_full_match(codigo_provincia, '0[1-9]|[1-4][0-9]|5[0-2]'), false)
   OR es_fin_de_semana IS DISTINCT FROM (isodow(strptime(fecha_id, '%Y%m%d')) >= 6)
   OR es_festivo_base IS DISTINCT FROM (marca_boe IS NOT NULL)
   OR marca_boe NOT IN ('*', '**', '***')
   OR requiere_territorio IS NULL
LIMIT 1;

COMMENT ON TABLE bronze.calendario_festivos IS 'Calendario provincial BOE 2023; requiere_territorio marca fiestas de ámbito local pendiente de asignar';
