# Bronze

Bronze guarda los datos de las fuentes públicas en DuckLake. Los archivos
originales se conservan en `DATA`. Silver lee las tablas del catálogo.

| Tabla | Fuente y grano | Campos o reglas |
|---|---|---|
| `viajes_distritos` | MITMA, fichero diario de viajes desglosados por hora, par de distritos y perfil | `fecha`, `periodo`, `origen`, `destino`, `viajes`, `viajes_km` y atributos de perfil. Se carga por fecha. Conserva el código `externo`. |
| `relacion_ine_mitma` | Correspondencia oficial de secciones INE y zonas MITMA | `seccion_ine`, `distrito_ine`, `municipio_ine`, `distrito_mitma`, `municipio_mitma`, `gau_mitma`. Los códigos se conservan como texto. |
| `zonificacion_distritos` | Shapefile MITMA, una fila por distrito | `ID` y `geometria` en WKT (EPSG:25830). Incluye zonas comunales y extranjeras. |
| `nombres_zonas` | Tres CSV MITMA, un catálogo por nivel | Clave lógica `(nivel, codigo_mitma)`. `nivel` toma los valores `distrito`, `municipio` o `gau`. `nombre` conserva el valor publicado. Los tres archivos se cargan juntos. |
| `distritos_descartados` | MITMA, avisos de falta de muestra por día y zona | `(fecha, zona)`. Un archivo de calidad válido sin filas indica cero avisos para ese día. |
| `poblacion_secciones` | INE 65032, población por sección, año, sexo y nacionalidad | Conserva los desgloses y totales publicados. Silver selecciona 2023. |
| `renta_secciones` | INE 30824, indicadores por sección, distrito INE o municipio y año | Conserva los seis indicadores. Silver selecciona la renta neta media por persona de 2023. |
| `estaciones_aemet` | Inventario AEMET, una fila por indicativo | Coordenadas originales, nombre, provincia y altitud. |
| `observaciones_aemet` | AEMET, una fila por día e indicativo | Temperatura, precipitación y demás observaciones publicadas. Una ampliación conserva los archivos previos y rechaza duplicados por fecha e indicativo. |
| `calendario_festivos` | Base provincial generada a partir del BOE, una fila por provincia y día de 2023 | `fecha_id` y `codigo_provincia` como texto, `es_fin_de_semana` y `es_festivo_base` booleanos, `marca_boe` y `requiere_territorio` booleano. |

Los CSV inspeccionados son UTF-8. La carga acepta el BOM cuando está presente.
Los JSON AEMET de la semana se recodificaron desde Latin-1. Bronze conserva los
valores como texto en la mayoría de las tablas y tipa los indicadores del calendario.

## Carga local

Las rutas y el intervalo se configuran en `config/lake.toml`. El README recoge
la estructura de `DATA`. En Ubuntu o WSL2, activa `.venv` y ejecuta:

```bash
python scripts/lake.py bronze
python scripts/lake.py cobertura
```

La carga omite un lote con la misma huella si su tabla o partición sigue
vigente. Al añadir datos, cada lote se confirma por separado. Un archivo
modificado o un lote antiguo sin huella exige `--recargar`. Selecciona la tabla
con `--fuente` y, para limitar viajes o avisos, indica el intervalo en un TOML
separado con `--config`. Por ejemplo:

```bash
python scripts/lake.py bronze --fuente calendario_festivos --recargar
```

`control.cargas_bronze` registra destino, lote, estado, recuento y manifiesto de
archivos con SHA-256. La fecha de descarga figura cuando existe evidencia.
`cobertura --verificar-huellas` permite comprobar si los originales locales
coinciden con el último éxito registrado. Silver se actualiza por separado.

## Calendario de 2023

La única fuente del calendario cargado es el generado a partir de
[BOE-A-2022-16755](https://www.boe.es/buscar/doc.php?id=BOE-A-2022-16755).
El directorio generado contiene la base provincial, las notas territoriales
y el manifiesto con la procedencia. Bronze carga la base provincial y conserva
`requiere_territorio` para los días afectados por las notas. Genera el directorio
una vez si todavía no existe:

```bash
curl -fsSL 'https://www.boe.es/buscar/doc.php?id=BOE-A-2022-16755' -o /tmp/boe-2023.html
python scripts/calendario_2023.py /tmp/boe-2023.html ../DATA/calendario/boe_2023
```

## Actualización de la página BRONCE del draw.io

- Renombra `zonificacion_mitma` a `zonificacion_distritos`. Conserva `ID` y `geometria` WKT.
- En `nombres_zonas`, cambia `ID` y `name` por `codigo_mitma` y `nombre`.
  Añade `nivel` y marca la clave compuesta. Dibuja los tres CSV MITMA como orígenes.
- Sustituye el calendario manual por los seis campos del calendario BOE de la
  tabla de arriba. Dibuja la cadena BOE → generador → `calendario_festivos`.
- Conserva `viajes_distritos` como única matriz cargada. Retira
  `viajes_municipios` y `viajes_gau` del flujo productivo. Los agregados salen
  de los viajes de distrito y la jerarquía Silver.
- Retira `poblacion_zonas`, `pib_provincial` y empleo y desempleo provincial
  del esquema implementado. Puedes dejarlos en un recuadro de fuentes opcionales.
- Mantén `distritos_descartados` como fuente de consulta, con su clave
  `(fecha, zona)`. Dibuja `control.cargas_bronze` fuera del esquema Bronze
  si quieres mostrar cómo se registra la carga.

Consulta [Silver](silver.md) para ver cómo se integran estas tablas.
