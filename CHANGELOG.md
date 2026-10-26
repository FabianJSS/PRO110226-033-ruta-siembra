# Historial de versiones

## v1 — 2026-10-26 (versión inicial en Git)
- Primera versión versionada del motor de ruta de siembra.
- Parámetros actuales: FINCA = CAMPO VERDE, PRODUCTO = POMPON, 24 semanas,
  TIMELIMIT_POR_GRUPO = 5 s, INCLUIR_R10 = False, DIAS_ALISTAMIENTO_MANUAL = 4.
- Fuente de siembras: PRUEBASF2/SIEMBRAS con rango AnioSemana 202401–202712.
- MILP por (semana, grupo DiasLuz) con reparto fraccionario de camas (`f` continuo).
- Reasignación por bloque de variedad (10b), estado semanal de camas (12),
  export a Excel (13), escritura en ml_models (15) e informe de cumplimiento R1–R12.
