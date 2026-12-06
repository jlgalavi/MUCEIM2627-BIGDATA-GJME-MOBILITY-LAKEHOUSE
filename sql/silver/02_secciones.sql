-- Tablas de trabajo (temporales, no se guardan en el lake) que usan demografía y economía.
-- El INE da los datos por sección censal; silver los quiere por distrito MITMA.
--   personas_seccion: cuánta gente vive en cada sección en $anio.
--   seccion_distrito: a qué distrito MITMA pertenece cada sección.

-- Personas por sección: total, mujeres y extranjeros.
-- En el INE el punto es separador de miles ('1.390' = 1390), por eso se quita.
-- Los campos vacíos del CSV llegan a bronze como NULL:
--   Total NULL     = sección que todavía no existía ese año: se ignora.
--   Secciones NULL = filas de totales (nacional, provincia, municipio): también fuera.
CREATE OR REPLACE TEMP TABLE personas_seccion AS
SELECT left(Secciones, 10) AS seccion,
       sum(replace(Total, '.', '')::INT) FILTER (WHERE Sexo = 'Total'   AND Nacionalidad = 'Total')      AS poblacion,
       sum(replace(Total, '.', '')::INT) FILTER (WHERE Sexo = 'Mujeres' AND Nacionalidad = 'Total')      AS poblacion_mujeres,
       sum(replace(Total, '.', '')::INT) FILTER (WHERE Sexo = 'Total'   AND Nacionalidad = 'Extranjera') AS poblacion_extranjera
FROM bronze.poblacion_secciones
WHERE Periodo = '$anio' AND Secciones IS NOT NULL AND Total IS NOT NULL
GROUP BY seccion;

-- Relación oficial sección INE -> distrito MITMA (sin las zonas comunales).
CREATE OR REPLACE TEMP TABLE relacion AS
SELECT DISTINCT seccion_ine, distrito_ine, municipio_ine, distrito_mitma
FROM bronze.relacion_ine_mitma
WHERE municipio_ine <> 'NA';

-- Distritos INE que caen enteros dentro de un solo distrito MITMA.
CREATE OR REPLACE TEMP TABLE distrito_ine_entero AS
SELECT distrito_ine, any_value(distrito_mitma) AS distrito_mitma
FROM relacion
GROUP BY distrito_ine
HAVING count(DISTINCT distrito_mitma) = 1;

-- Sección -> distrito MITMA:
--   1º la relación oficial por código de sección;
--   2º si la sección es más nueva que la relación, por su distrito INE (los 7 primeros
--      dígitos), siempre que ese distrito INE caiga entero en un distrito MITMA.
-- Si no hay ninguna de las dos, codigo_distrito_mitma queda NULL (se descarta después).
CREATE OR REPLACE TEMP TABLE seccion_distrito AS
SELECT p.seccion,
       coalesce(r.distrito_mitma, e.distrito_mitma) AS codigo_distrito_mitma
FROM personas_seccion p
LEFT JOIN relacion r            ON r.seccion_ine = p.seccion
LEFT JOIN distrito_ine_entero e ON e.distrito_ine = left(p.seccion, 7);

-- Control: cada sección va a un solo distrito.
SELECT error('Hay secciones censales asignadas a más de un distrito MITMA')
FROM seccion_distrito
GROUP BY seccion
HAVING count(*) > 1;
