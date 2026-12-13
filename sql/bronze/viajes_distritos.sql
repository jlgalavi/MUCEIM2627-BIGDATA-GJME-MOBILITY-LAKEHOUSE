-- bronze.viajes_distritos
-- Fuente: MITMA, estudios básicos de movilidad por distritos, un fichero por día ($dia).
-- Una fila por hora, origen, destino y perfil del viajero (edad, sexo, renta, actividad...).
-- Se carga día a día: volver a cargar un día lo sustituye y no lo duplica.
CREATE OR REPLACE TEMP VIEW fichero_del_dia AS
SELECT *
FROM read_csv('$datos/mitma/viajes/${dia}_Viajes_distritos.csv.gz',
              delim = '|', header = true, all_varchar = true);

-- Control: el fichero solo puede traer filas del día que dice su nombre.
SELECT CASE WHEN count(*) = 0 THEN error('El fichero de viajes del día $dia está vacío')
            WHEN count(*) FILTER (WHERE fecha IS DISTINCT FROM '$dia') > 0
                THEN error('El fichero del día $dia trae filas de otras fechas')
       END
FROM fichero_del_dia
HAVING count(*) = 0 OR count(*) FILTER (WHERE fecha IS DISTINCT FROM '$dia') > 0;

CREATE TABLE IF NOT EXISTS bronze.viajes_distritos AS
SELECT * FROM fichero_del_dia LIMIT 0;

-- Cada día se guarda en su propia carpeta de ficheros Parquet (fecha=20230309/...).
ALTER TABLE bronze.viajes_distritos SET PARTITIONED BY (fecha);

DELETE FROM bronze.viajes_distritos WHERE fecha = '$dia';

INSERT INTO bronze.viajes_distritos BY NAME
SELECT * FROM fichero_del_dia;

-- Descripción de la tabla: se ve en la web y en cualquier cliente SQL.
COMMENT ON TABLE bronze.viajes_distritos IS 'MITMA: viajes por hora entre distritos, partidos por perfil del viajero (todo texto, tal cual)';
