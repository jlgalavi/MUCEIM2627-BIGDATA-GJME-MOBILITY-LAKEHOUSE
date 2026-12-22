-- gold.gold_distritos_parecidos
-- Una fila por distrito, tipo de día y cada uno de sus 100 distritos más parecidos.
-- Para qué sirve: enseñar con quién se compara cada distrito en gold_desajuste_distritos.
-- Fuente: la tabla temporal 'parecidos' de 04_gold_desajuste_distritos.sql, que se ejecuta
-- justo antes en la misma conexión. Ahí está explicado cómo se eligen.

CREATE OR REPLACE TABLE gold.gold_distritos_parecidos AS
SELECT distrito_id,
       tipo_dia,
       unnest(parecidos_ids)                                AS parecido_id,
       unnest(generate_series(1, len(parecidos_ids)))::INT  AS puesto
FROM parecidos
ORDER BY distrito_id, tipo_dia, puesto;

COMMENT ON TABLE gold.gold_distritos_parecidos IS 'Los 100 distritos con los que se compara cada distrito, por tipo de día';
COMMENT ON COLUMN gold.gold_distritos_parecidos.puesto IS '1 = el más parecido';

-- Control: nadie se compara consigo mismo ni dos veces con el mismo.
SELECT error('gold_distritos_parecidos tiene parejas repetidas o consigo mismo')
FROM gold.gold_distritos_parecidos
HAVING count(*) <> count(DISTINCT (distrito_id, tipo_dia, parecido_id)) OR bool_or(distrito_id = parecido_id);
