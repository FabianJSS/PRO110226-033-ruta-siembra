# Historial de versiones

## 2026-11-10 — Perennes: CALAFATE PRODUCCION PERENNES y VALMAR (rama perennes-valmar-calafate)
- Por finca: `TipoProducto` (1 cíclicos, 2 perennes) y `Productos` (ClaseProducto de las PROGRAMADA).
- Parámetros de perennes con `pa_ConsultaParametroDinamicoModeloRutaSiembra @prmTipoProducto=2`;
  `Ciclo Total Semana` se pasa a días (×7). Los cíclicos se piden con `@prmTipoProducto=1`.
- El producto solo filtra las PROGRAMADA: las HISTORICO/REAL de todo el sector ocupan camas.
- Alistamiento de perennes: tabla si tiene Semanas > 0; si no, provisional (ALSTROEMERIA y
  CHARMELIA 5 semanas, ROSE y SPRAY ROSE 7) con AVISO. Cíclicos siguen con los 4 días manuales.
- Perennes: sin exigencia de luz, sin agrupación por Días Luz (RF-14 es solo crisantemos) y el
  frente recorre el orden buscando camas libres (sin la regla de no saltar ni el 25% libre).
- Parámetros: nuevo respaldo provisional "Invernadero de la finca sin orden" (antes de "Sin dato").

## 2026-11-10 — Orden de invernaderos solo desde PRODUCCIONS
- El orden de invernaderos se toma únicamente de `SM_RTS.pa_ConsultaOrdenInvernaderoModeloRutaSiembra`
  en `SERVIDOR_SM_RTS` (PRODUCCIONS). Se quitaron los respaldos PRUEBASF2 y
  `ml_models.OrdenInvernaderoCompleto` (PRODUCCION06). La llave en `raw` pasa a ser `OrdenInvernadero`.
- Si la finca-sector no tiene orden en PRODUCCIONS, la validación da ERROR (ya no cae a un respaldo).
- Todas las lecturas vienen de PRODUCCIONS. Se eliminó `scripts/validar_fuentes.py` (comparaba con
  PRUEBASF2). PRODUCCION06 queda solo para escribir la salida en `ml_models`.

## 2026-11-06 — Días Luz configurable y siembras del sector PROYECCION
- Nuevo parámetro `fuente_dias_luz`: `'sintetico'` (por defecto; aleatorio 15–19 fijo por
  variedad, mismos valores que v3) o `'parametros'` (parámetro dinámico `Dias Luz`, con la misma
  jerarquía de respaldos que Ciclo Total y Densidad). En modo sintético la hoja Validaciones
  muestra un AVISO.
- El motor toma Días Luz de los parámetros resueltos (mediana entre invernaderos por variedad ×
  semana) para armar los grupos RF-14.
- Las siembras PROGRAMADA del sector `PROYECCION` de la finca entran a la corrida y se les asigna
  el sector de la corrida (`SectorOrigen` guarda el original). Ojo: si se corren dos sectores de
  la misma finca a la vez, esas siembras entrarían en ambos.
- Validaciones: un ERROR por parámetro faltante (Ciclo Total, Densidad, Días Luz) y variedad,
  con las semanas afectadas en el detalle.
- `tests/prueba_sintetica.py` prueba los dos modos de Días Luz.

## v3 — 2026-10-30 (entrega CAMPO VERDE)
- Sin cambios de código respecto a v2: la salida de CAMPO VERDE se generó con la misma versión.
- Validado con CAMPO VERDE: 686/686 siembras (92 variedades), 16.005.143 plantas, déficit 0,
  0 violaciones de capacidad (`RutaSiembra_CAMPOVERDE_POMPON_2026-10-28_1346.xlsx`).
- Frente A desde PRODUCCIONS (30 invernaderos); los invernaderos 32, 33 y 34 no tienen orden y
  no se tienen en cuenta.
- Parámetros: 854 combinaciones variedad × semana × invernadero usan el valor de la misma semana
  en otros invernaderos de la finca. Días Luz sigue sintético (sin fuente real).

## v2 — 2026-10-28 (entrega CALAFATE)
- Notebook organizado por fases: 0 Parámetros, 1 Extracción, 2 Transformación,
  3 Validaciones, 4 Motor, 5 Resultados.
- Fuente de los procedimientos SM_RTS: PRODUCCIONS/Siembras (`SERVIDOR_SM_RTS`, sección 0).
- Orden de invernaderos: solo el sector de las camas de la finca (CALAFATE: PRODUCCION
  CICLICOS) y detalles activos. Los invernaderos sin orden no se tienen en cuenta.
- Parámetros (Ciclo Total, Densidad) resueltos con el ID de producción, por semana de siembra e
  invernadero. Nueva validación 3.2 y hoja `Validacion_Parametros`. La corrida se detiene (3.4)
  si alguna siembra no tiene parámetros de producción.
- Frentes: reparto semanal por frente (`CAMAS_SEMANA_POR_FRENTE`, CALAFATE A 155 / B 85),
  sin saltos ni retrocesos, y mínimo 25% de camas libres para abrir el siguiente invernadero.
- `scripts/correr_fincas.py`: corre una o varias fincas y deja el Excel en `salidas/` sin
  escribir en ml_models. `scripts/validar_fuentes.py`: compara PRODUCCIONS vs PRUEBASF2.
- Validado con CALAFATE: 85/85 siembras, déficit 0
  (`RutaSiembra_CALAFATE_POMPON_2026-10-28_1342.xlsx`).

## v1 — 2026-10-26 (versión inicial en Git)
- Primera versión versionada del motor de ruta de siembra.
- Parámetros actuales: FINCA = CAMPO VERDE, PRODUCTO = POMPON, 24 semanas,
  TIMELIMIT_POR_GRUPO = 5 s, INCLUIR_R10 = False, DIAS_ALISTAMIENTO_MANUAL = 4.
- Fuente de siembras: PRUEBASF2/SIEMBRAS con rango AnioSemana 202401–202712.
- MILP por (semana, grupo DiasLuz) con reparto fraccionario de camas (`f` continuo).
- Reasignación por bloque de variedad (10b), estado semanal de camas (12),
  export a Excel (13), escritura en ml_models (15) e informe de cumplimiento R1–R12.
