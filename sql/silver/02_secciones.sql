-- Prepara la población y el enlace territorial por sección para demografía y renta.
SELECT error('Población INE duplicada por sección, sexo y nacionalidad en $anio')
FROM bronze.poblacion_secciones
WHERE Periodo = '$anio' AND Secciones IS NOT NULL AND Total IS NOT NULL
  AND ((Sexo IN ('Total', 'Mujeres') AND Nacionalidad = 'Total') OR (Sexo = 'Total' AND Nacionalidad = 'Extranjera'))
GROUP BY left(Secciones, 10), Sexo, Nacionalidad HAVING count(*) > 1 LIMIT 1;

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
SELECT DISTINCT seccion_ine, distrito_ine, distrito_mitma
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
LEFT JOIN (SELECT DISTINCT seccion_ine, distrito_mitma FROM relacion) r ON r.seccion_ine = p.seccion
LEFT JOIN distrito_ine_entero e ON e.distrito_ine = left(p.seccion, 7);

-- Control: cada sección va a un solo distrito.
SELECT error('Hay secciones censales asignadas a más de un distrito MITMA')
FROM seccion_distrito
GROUP BY seccion
HAVING count(*) > 1;

SELECT error('Población INE sin total o con subtotales incoherentes')
FROM personas_seccion
WHERE poblacion IS NULL OR poblacion < 0 OR poblacion_mujeres NOT BETWEEN 0 AND poblacion
   OR poblacion_extranjera NOT BETWEEN 0 AND poblacion LIMIT 1;
