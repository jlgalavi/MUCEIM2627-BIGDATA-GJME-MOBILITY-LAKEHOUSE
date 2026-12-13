-- silver.silver_viajes  (tabla de hechos)
-- Una fila por hora, distrito de origen y distrito de destino: número de viajes.
-- Se carga día a día ($dia): volver a cargar un día lo sustituye y no lo duplica.
--
-- En bronze cada par origen-destino viene partido por perfil del viajero (edad, sexo,
-- renta, actividad...). Silver suma esos perfiles: viajes por hora y par de distritos.

-- Los viajes del día, ya con tipos: fecha + periodo (la hora, 00-23) -> TIMESTAMP.
-- En MITMA el punto de 'viajes' es decimal ('2.562' = 2,562 viajes): el cast directo es correcto.
CREATE OR REPLACE TEMP TABLE viajes_dia AS
SELECT strptime(fecha || periodo, '%Y%m%d%H') AS fecha_hora,
       origen,
       destino,
       viajes::DOUBLE AS viajes
FROM bronze.viajes_distritos
WHERE fecha = '$dia_mitma';

SELECT error('Viajes del día $dia con hora, zonas o cantidad inválida')
FROM viajes_dia
WHERE fecha_hora IS NULL OR fecha_hora::DATE <> DATE '$dia' OR origen IS NULL OR destino IS NULL
   OR viajes IS NULL OR NOT isfinite(viajes) OR viajes < 0 LIMIT 1;

-- Control: todas las zonas del día existen en silver_distritos, salvo 'externo'.
SELECT error('El día $dia tiene viajes con zonas que no están en silver_distritos')
FROM (SELECT origen AS codigo FROM viajes_dia
      UNION
      SELECT destino FROM viajes_dia)
WHERE codigo <> 'externo'
  AND codigo NOT IN (SELECT codigo_distrito_mitma FROM silver.silver_distritos)
HAVING count(*) > 0;

CREATE TABLE IF NOT EXISTS silver.silver_viajes (
    fecha_hora          TIMESTAMP,
    distrito_origen_id  INT,
    distrito_destino_id INT,
    num_viajes          DOUBLE
);

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE silver.silver_viajes IS 'Tabla de hechos: viajes por hora entre dos distritos (sumados todos los perfiles de viajero)';
COMMENT ON COLUMN silver.silver_viajes.fecha_hora IS 'Día y hora de inicio del viaje';
COMMENT ON COLUMN silver.silver_viajes.distrito_origen_id IS 'Distrito de origen (silver_distritos)';
COMMENT ON COLUMN silver.silver_viajes.distrito_destino_id IS 'Distrito de destino (silver_distritos)';
COMMENT ON COLUMN silver.silver_viajes.num_viajes IS 'Número de viajes (MITMA lo da con decimales porque es una estimación)';

-- Ficheros Parquet en carpetas por año / mes / día.
ALTER TABLE silver.silver_viajes
SET PARTITIONED BY (year(fecha_hora), month(fecha_hora), day(fecha_hora));

DELETE FROM silver.silver_viajes WHERE fecha_hora::DATE = DATE '$dia';

-- El JOIN con silver_distritos cambia códigos por distrito_id y deja fuera 'externo'.
INSERT INTO silver.silver_viajes
SELECT v.fecha_hora,
       o.distrito_id,
       d.distrito_id,
       sum(v.viajes)
FROM viajes_dia v
JOIN silver.silver_distritos o ON o.codigo_distrito_mitma = v.origen
JOIN silver.silver_distritos d ON d.codigo_distrito_mitma = v.destino
GROUP BY v.fecha_hora, o.distrito_id, d.distrito_id;

-- Descartes: viajes desde o hacia 'externo' (fuera del área de estudio, sin polígono).
DELETE FROM control.descartes WHERE tabla = 'silver_viajes' AND dia = DATE '$dia';
INSERT INTO control.descartes
SELECT 'silver_viajes', 'origen o destino ''externo''', DATE '$dia', count(*), coalesce(sum(viajes), 0)
FROM viajes_dia
WHERE origen = 'externo' OR destino = 'externo';

-- Control: viajes en silver + viajes descartados = viajes en bronze.
-- Se deja un margen mínimo porque sumar decimales en otro orden cambia los últimos dígitos.
SELECT error('Los viajes del día $dia no cuadran con bronze')
FROM (SELECT
        (SELECT coalesce(sum(viajes), 0) FROM viajes_dia) AS en_bronze,
        (SELECT coalesce(sum(num_viajes), 0) FROM silver.silver_viajes
         WHERE fecha_hora::DATE = DATE '$dia') AS en_silver,
        (SELECT cantidad FROM control.descartes
         WHERE tabla = 'silver_viajes' AND dia = DATE '$dia') AS descartados)
WHERE abs(en_bronze - en_silver - descartados) > 1e-6 * en_bronze;
