-- Lo que silver ha dejado fuera
-- Cada transformación apunta aquí lo que descarta: motivo, filas y cuánto suponen
-- (personas, viajes...). Así se puede justificar cada número que falta.
SELECT tabla,
       motivo,
       count(dia)              AS dias,
       sum(filas)              AS filas,
       round(sum(cantidad))    AS cantidad
FROM lake.control.descartes
GROUP BY tabla, motivo
ORDER BY tabla, motivo
