# Historial de versiones

## 2026-12-08 — Una finca con ERROR no detiene las demás y PROYECCION en perennes
- **Un ERROR ya no detiene todas las fincas:** la finca-sector con ERROR (y los demás grupos de la misma
  finca-sector, porque comparten camas) no va al modelo y las demás corren normal
  (`validaciones.fincas_a_omitir`). El notebook muestra los errores, guarda `salidas/Validacion_<fecha>.xlsx`
  y dice qué fincas no corrieron. Nueva prueba `tests/prueba_omitir.py`.
- **Perennes vuelven a usar el invernadero PROYECCION** (acuerdo con el usuario, CALAFATE y JARDINES perennes,
  VALMAR): si el invernadero de producción no tiene Ciclo Total o Densidad exactos para la variedad × semana,
  se toma el del invernadero PROYECCION de la misma finca (AVISO "Parametros de PROYECCION"). Cíclicos siguen
  solo con el dato exacto. CALAFATE no tiene PROYECCION en la base: sus perennes siguen con ERROR hasta que se
  carguen los parámetros.

## 2026-12-07 — Solo datos reales y ajuste de variedades minoritarias
- **Sin datos sintéticos** (acuerdo con negocio, las 5 fincas-sector), salvo Días Luz:
  - Días Luz (RF-14): solo en los grupos de crisantemos (POMPON, DISBUD; según el discovery), y ahí solo
    para variedades con `Luz` en `SM_RTS.ReglasBasicasDetalles`. Se toma el parámetro dinámico `Dias Luz`;
    un 0 cargado en una variedad que requiere luz se trata como sin dato; si la variedad no lo tiene en la
    base (o solo en 0), sintético 15–19 fijo por variedad (misma semilla de antes), con
    AVISO "Dias Luz sintetico" (confirmado por negocio). Diversificados y perennes no se agrupan por Días
    Luz. Se quitó `fuente_dias_luz`.
  - Ciclo Total y Densidad: solo el valor exacto de la variedad × semana × invernadero. Sin el dato, la
    siembra no va a ese invernadero (AVISO "Invernaderos sin parametro exacto" y hoja Validacion_Parametros);
    si ningún invernadero lo tiene, ERROR. Ya no se usan la mediana de otros invernaderos, otra semana, el
    invernadero PROYECCION (perennes) ni la densidad del catálogo. `parametros_con_respaldo=True` los
    vuelve a activar.
  - Ciclos consecutivos / de descanso (RF-06/RF-07): siempre de `SM_RTS.ReglasBasicasDetalles` (0 = sin
    límite). Se quitaron los valores 3 / 2; una variedad programada sin regla da ERROR.
- **Variedades minoritarias en la cama** (CALAFATE cíclicos y CAMPO VERDE POMPON, llave de finca
  `UmbralMinoritaria: 0.02`): después del motor, si una variedad queda con 2% o menos de las plantas de una
  cama (misma semana de siembra), no se siembra ahí y la variedad mayoritaria completa ese espacio a su
  densidad. Hoja `Ajuste_Minoritarias` y en el resumen `PlantasRetiradasMinoritarias` /
  `PlantasAgregadasMayoritaria`. El MILP no cambia. Nueva prueba `tests/prueba_minoritarias.py`.

## 2026-12-02 — Reempaque respeta el alistamiento
- El reempaque dentro del invernadero (`_reasignar_por_bloque`) comparaba la semana del descarte real con
  la semana de **siembra**. En perennes (5 semanas de alistamiento) podia alistar camas que aun tenian
  cultivo real. Caso: VALMAR invernadero 17, semana 30-2027, camas 1A-2B con ATOMIC hasta el 28-jun y
  alistamiento desde el 21-jun; las camas libres eran 115A y 115B.
- Ahora compara contra la semana de inicio del **alistamiento** (se mantiene la tolerancia semanal) y usa
  el mismo dia de liberacion que el motor (`AlistarMismoDiaDescarte`). Las asignaciones del modelo
  ocupan la cama desde el alistamiento, no desde la siembra.
- Nueva prueba `tests/prueba_reempaque.py` con el caso de VALMAR.

## 2026-12-02 — Llenado frenteado desde la 1A (RF-13)
- `sentido_llenado` pasa a `'ascendente'` por defecto: todos los invernaderos se llenan 1A, 1B, 2A, 2B, ...
  como dice RF-13 del discovery (confirmado con el usuario). `'historico'` queda como opcion.
- Calafate Produccion Perennes: 20 de 29 invernaderos tienen camas de un solo lado (confirmado como real);
  en esos el llenado es 1A, 2A, 3A, ... (o 1B, 2B, ...).

## 2026-11-26 — Mezcla de productos en el invernadero (RF-15 a RF-18)
- **RF-17.** Un producto nuevo no entra a un invernadero donde hay otro producto activo, es decir, con
  siembras programadas en la finca dentro de su horizonte. El horizonte es el Ciclo Total más largo de
  sus variedades; en perennes se topa en 40 semanas. Si el otro producto ya no tiene programas (ej.
  marigold por estacionalidad), pueden compartir el invernadero.
- **RF-18.** Al compartir, cada producto queda en un solo bloque de camas, con al menos una cama vacía
  entre productos distintos y sin compartir cama. Se aplica también dentro del MILP (binarias por cama
  y producto; a lo sumo un producto nuevo por invernadero y semana).
- **RF-15.** Matsumoto no se siembra a 4 camas o menos de la misma variedad sembrada la semana anterior
  en el invernadero. **RF-16.** Lirio no repite la variedad de la última siembra de la cama.
- Productos que se pueden revolver (`familias_mezcla`): KALE / KALE SPRAY y ROSE / SPRAY ROSE. DISBUD /
  POMPON y ALSTROEMERIA / ALSTROEMERIA CHARMELIA son productos distintos (confirmado por negocio).
- El reempaque final deja la asignación del MILP en invernaderos con varios productos o con Lily /
  Matsumoto. `Cumplimiento_Restricciones` cuenta excepciones de RF-15, RF-16 y RF-18.
- Las camas que tomó un grupo anterior (RF-11) ahora llevan su producto (antes la racha R7/R8 las
  veía sin producto).
- Se apaga por finca con `'ReglasMezcla': False`.
- Excel consolidado: las siembras REAL de una finca-sector corrida en grupos (JARDINES) salen una sola
  vez (antes se repetian una vez por grupo), con la finca-sector sin el grupo.

## 2026-11-12 — Llenado continuo, JARDINES provisional y corrida por grupos
- **Llenado continuo del invernadero (cíclicos).** El empaque final ya no arma bloques por variedad:
  dentro de cada invernadero llena cama por cama por semana de siembra → Días Luz (mayor primero) →
  variedad, sin dejar camas vacías en medio. La disponibilidad frente al cultivo anterior se mide por
  semana (una cama que se descarta en la misma semana ISO de la siembra cuenta como disponible).
- **Sentido de llenado por invernadero** (`sentido_llenado='historico'`): cada invernadero se llena en
  el mismo sentido de sus siembras reales (1A hacia arriba, o de la última cama hacia la 1A). En
  CALAFATE 16 de 17 invernaderos van de la última cama hacia la 1A. `'ascendente'` vuelve a RF-13 literal.
- Nueva verificación **RF-13** en `Cumplimiento_Restricciones` y hoja `Llenado_Continuo` (semanas fuera
  de orden y camas vacías en medio). CALAFATE cíclicos y CAMPO VERDE: 0 casos, sin déficit.
- **JARDINES** (provisional): tres grupos sobre las mismas camas en el orden de RF-11 — PERENNES →
  DIVERSIFICADOS → CRISANTEMOS (POMPON y DISBUD). `corrida.ejecutar_todas` corre las fincas en orden
  y cada grupo respeta las camas que ya tomó el anterior (`Grupo` en la configuración de la finca).
- **Modo `Provisional`** por finca: mientras falten datos, se usan reemplazos temporales que salen
  como AVISO `PROVISIONAL` en la validación. Al quitar la llave se vuelven a exigir los datos reales.
  - Orden de invernaderos: si no hay, un frente por rotación (primero los sembrados hace más tiempo).
  - Zonas por producto: cada producto solo va a invernaderos donde ya se ha sembrado.
  - Reglas básicas: no se exige tipo de invernadero ni luz; no se aplican ciclos consecutivos / descanso.
  - Alistamiento: cíclicos 4 días; perennes 5 semanas (`alistamiento_semanas_perennes_default`).
  - Parámetros: si la variedad no tiene de producción, los del invernadero PROYECCION.
- `DiasLuz: False` por finca/grupo: sin agrupación por Días Luz (diversificados).
- La hoja de estado semanal solo trae los invernaderos de la corrida (del grupo, si hay grupos).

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
- Perennes (acuerdo con el usuario, 2026-11-11): si la variedad no tiene parámetros de producción,
  se toman los del invernadero PROYECCION (con el ID de proyección de la variedad). Queda AVISO
  "Parametros de PROYECCION" con las variedades y en la hoja Validacion_Parametros.
- Nueva hoja `Siembras_Real_Programado`: siembras REAL del sector + PROGRAMADA asignadas por el
  modelo + PROGRAMADA SIN CAMA (plantas faltantes). Columnas de año/semana ISO de siembra y de
  descarte (`AnoSiembra`, `SemSiembra`, `AnoDescarte`, `SemDescarte`), `FechaDesbotone` (REAL) y la
  cama separada en `NroCama` y `Tabla` (A/B). Asignaciones y la salida a SQL no cambian.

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
