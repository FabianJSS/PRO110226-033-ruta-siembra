# Historial de versiones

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
