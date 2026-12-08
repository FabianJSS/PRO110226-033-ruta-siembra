# PRO110226-033 — Ruta de siembra (Rule Engine + MILP)

Motor de asignación de siembras programadas a camas, por finca-sector, semana y grupo de Días Luz,
con optimización lineal (PuLP). Producto POMPON.

## Estructura

```
notebooks/PRO110226-033_PoC.ipynb   notebook principal: parámetros, SQL y los 7 pasos en orden
src/ruta_siembra/
    parametros.py                   parámetros de la corrida (valores por defecto)
    transformaciones.py             paso 3: filtros, crosswalk, reglas, orillera, horizonte, parámetros
    validaciones.py                 paso 4: errores que detienen la corrida y avisos
    motor.py                        paso 5: cola de prioridad, frentes y MILP
    corrida.py                      pasos 5-6 de todas las fincas en orden (grupos sobre las mismas camas)
    resultados.py                   paso 6: reasignación, estado semanal, cumplimiento, Excel
    salida_sql.py                   paso 7: tablas ml_models.SiembraEjecucionModelo / Detalle
tests/prueba_sintetica.py           prueba de punta a punta con datos inventados (sin base de datos)
tests/prueba_reempaque.py           reempaque en el invernadero frente al alistamiento (caso VALMAR)
salidas/                            Excel de cada corrida (no se versiona)
```

## Cómo correrlo

1. Instalar dependencias: `pip install -r requirements.txt`
2. Necesita **ODBC Driver 17 for SQL Server** y acceso con autenticación de Windows a
   PRODUCCIONS (todas las lecturas del modelo) y PRODUCCION06 (solo escritura de la salida en
   `ml_models`).
3. En la celda **1. Parámetros** del notebook, ajustar `FINCAS` (Finca + Sector) y las banderas.
4. Ejecutar todas las celdas. Si una validación falla, la corrida se detiene y deja
   `salidas/Validacion_<fecha>.xlsx` con lo que falta cargar.
5. Para escribir en el servidor, poner `ESCRIBIR_EN_SERVIDOR = True` (reemplaza todo el contenido de
   las tablas `ml_models` con las fincas de la corrida).

Después de cambiar algo en `src/`, correr `python tests/prueba_sintetica.py`, `python tests/prueba_reempaque.py` y
`python tests/prueba_minoritarias.py` para revisar que el
proceso sigue funcionando.

## Supuestos pendientes de validar con negocio

- Desde 2026-12-07 no se usan datos sintéticos en Ciclo Total y Densidad (solo el valor exacto de la
  variedad × semana × invernadero; en perennes, si el invernadero no lo tiene, el del invernadero PROYECCION de la finca) ni en
  ciclos consecutivos / de descanso (`SM_RTS.ReglasBasicasDetalles`). Lo que falte sale como ERROR en la
  validación y esa finca-sector no corre; las demás sí.
- Días Luz (RF-14): solo crisantemos y variedades con `Luz` en `ReglasBasicasDetalles`. Parámetro dinámico
  `Dias Luz`; si no está en la base, sintético 15–19 fijo por variedad, con AVISO.
- Siguen como PLACEHOLDER en las fincas sin `ReglasSMRTS`: `RequiereLuz` = True para los cíclicos,
  tipo de invernadero `ALTO` y variedades no orilleras (`SOLEADO`).

## Versionamiento

- Las salidas de las celdas se limpian solas antes de cada commit (`nbstripout`).
- Un commit por cambio, con un mensaje que diga qué cambió; versiones importantes con `git tag`.
- Ver `CHANGELOG.md` para el historial.
