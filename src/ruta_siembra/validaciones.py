"""Fase 3 -- Validaciones de los insumos de cada finca-sector antes de correr el motor.

Cada problema queda como una fila con Nivel = ERROR (detiene la corrida) o AVISO (solo informa).
Las siembras con problema se listan en `siembras_con_error` para saber que cargar en las fuentes.
"""
import pandas as pd

from .transformaciones import FUENTE_DIAS_LUZ

_COLS_SIEMBRA = ['ProgramacionSiembraID', 'DetalleID', 'idTipoProgramaVariedad',
                 'idTipoProgramaVariedadProduccion', 'nombreUnico', 'FechaSiembra', 'SemanaISO']


def _fila(ins, nivel, validacion, cantidad, detalle=''):
    return {'FincaSector': ins['FincaSector'], 'Nivel': nivel, 'Validacion': validacion,
            'Cantidad': cantidad, 'Detalle': detalle}


def _siembras(ins, df, problema):
    cols = [c for c in _COLS_SIEMBRA if c in df.columns]
    return df[cols].assign(FincaSector=ins['FincaSector'], Problema=problema)


def validar_finca(ins, p):
    """Devuelve (filas_reporte, siembras_con_error, validacion_parametros)."""
    filas, siembras_err = [], []
    sh = ins['siembras_horizonte']
    camas = ins['InfoCamas']
    param = ins['parametros_resueltos']

    for aviso in ins['avisos']:
        filas.append(_fila(ins, 'AVISO', 'Transformacion', '', aviso))

    # --- Siembras programadas ---------------------------------------------------------------
    if sh.empty:
        filas.append(_fila(ins, 'ERROR', 'Siembras programadas', 0,
                           f"No hay siembras PROGRAMADA de {p.producto} desde la semana actual"))
    sin_id = sh[sh['idTipoProgramaVariedadProduccion'].isna()]
    if not sin_id.empty:
        filas.append(_fila(ins, 'ERROR', 'ID de produccion (crosswalk)', len(sin_id),
                           'Siembras cuyo ID de proyeccion no tiene variedad de PRODUCCION en VW_TipoProgramaVariedad'))
        siembras_err.append(_siembras(ins, sin_id, 'Sin ID de produccion'))
    plantas_malas = sh[pd.to_numeric(sh['numeroPlantasReales'], errors='coerce').fillna(0) <= 0]
    if not plantas_malas.empty:
        filas.append(_fila(ins, 'ERROR', 'Numero de plantas', len(plantas_malas),
                           'Siembras programadas con numeroPlantasReales vacio o en cero'))
        siembras_err.append(_siembras(ins, plantas_malas, 'Sin numero de plantas'))

    # --- Alistamiento (RNF-01) ----------------------------------------------------------------
    alist = ins['Alistamiento']
    vigente = alist[(alist['Producto'] == p.producto) & (alist['Estado'] == 1)]
    if vigente.empty:
        filas.append(_fila(ins, 'ERROR', 'Alistamiento', 0, f"Falta Alistamiento vigente para {p.producto}"))

    # --- Orden de invernaderos y camas --------------------------------------------------------
    if ins['Orden'].empty:
        filas.append(_fila(ins, 'ERROR', 'Orden de invernaderos', 0,
                           'Ninguna fuente trae orden de invernaderos para esta finca-sector'))
    if camas.empty:
        filas.append(_fila(ins, 'ERROR', 'Camas', 0, 'No hay camas para esta finca-sector en InfoCamas'))
    elif not ins['Orden'].empty and not ins['invernaderos_finca']:
        filas.append(_fila(ins, 'ERROR', 'Orden de invernaderos', 0,
                           'Ningun invernadero del orden coincide con los invernaderos de las camas'))
    camas_sin_area = camas[camas['Area'].isna() | (camas['Area'] <= 0)]
    if not camas_sin_area.empty:
        filas.append(_fila(ins, 'ERROR', 'Dimensiones de cama', len(camas_sin_area),
                           'Camas sin LargoCama/AnchoCama: ' + ', '.join(
                               f"{i}-{c}" for i, c in camas_sin_area[['Invernadero', 'Cama']].head(15).values)))
    camas_nombre_malo = camas[camas['NumeroCama'].isna()]
    if not camas_nombre_malo.empty:
        filas.append(_fila(ins, 'ERROR', 'Nombre de cama', len(camas_nombre_malo),
                           'Camas que no tienen el formato numero + A/B: ' + ', '.join(
                               f"{i}-{c}" for i, c in camas_nombre_malo[['Invernadero', 'Cama']].head(15).values)))
    if ins['invernaderos_sin_orden']:
        filas.append(_fila(ins, 'AVISO', 'Invernaderos sin orden', len(ins['invernaderos_sin_orden']),
                           f"Tienen camas pero no orden, no entran a la corrida: {ins['invernaderos_sin_orden']}"))
    if ins['invernaderos_orden_sin_camas']:
        filas.append(_fila(ins, 'AVISO', 'Invernaderos sin camas', len(ins['invernaderos_orden_sin_camas']),
                           f"Estan en el orden pero sin camas de produccion: {ins['invernaderos_orden_sin_camas']}"))

    # --- Parametros: Ciclo Total, Densidad, Dias Luz y reglas por variedad --------------------
    con_id = sh.dropna(subset=['idTipoProgramaVariedadProduccion'])
    if not con_id.empty and ins['invernaderos_finca']:
        n_inv = (param.dropna(subset=['CicloTotal', 'Densidad'])
                 .groupby(['idTipoProgramaVariedadProduccion', 'SemanaISO'])['Invernadero'].nunique())
        llaves = list(zip(con_id['idTipoProgramaVariedadProduccion'].astype(int), con_id['SemanaISO'].astype(int)))
        sin_param = con_id[[n_inv.get(k, 0) == 0 for k in llaves]]
        if not sin_param.empty:
            falt = sin_param.groupby(['nombreUnico', 'idTipoProgramaVariedadProduccion']).size()
            filas.append(_fila(ins, 'ERROR', 'Ciclo Total / Densidad', len(sin_param),
                               'Sin Ciclo Total o Densidad de produccion en ningun invernadero: ' + ', '.join(
                                   f"{n} (ID {int(i)})" for n, i in falt.index)))
            siembras_err.append(_siembras(ins, sin_param, 'Sin Ciclo Total o Densidad'))

    reglas = ins['reglas']
    ids_regla = set(reglas['idTipoProgramaVariedad'].astype(int))
    sin_regla = con_id[~con_id['idTipoProgramaVariedadProduccion'].astype(int).isin(ids_regla)]
    if not sin_regla.empty:
        filas.append(_fila(ins, 'ERROR', 'Reglas basicas', len(sin_regla),
                           'Siembras de variedades sin reglas de compatibilidad (tipo de invernadero, cama, orillera)'))
        siembras_err.append(_siembras(ins, sin_regla, 'Sin reglas basicas'))
    sin_dl = con_id[con_id['idTipoProgramaVariedadProduccion'].astype(int).map(
        dict(zip(reglas['idTipoProgramaVariedad'].astype(int), reglas['DiasLuz']))).isna()]
    if not sin_dl.empty:
        filas.append(_fila(ins, 'ERROR', 'Dias Luz', len(sin_dl), 'Siembras de variedades sin Dias Luz'))
        siembras_err.append(_siembras(ins, sin_dl, 'Sin Dias Luz'))
    if not param.empty and (param['FuenteDiasLuz'] == FUENTE_DIAS_LUZ).all():
        filas.append(_fila(ins, 'AVISO', 'Dias Luz', '', 'Sin fuente real: se usa el valor sintetico por variedad'))

    # Detalle de los parametros que no salieron exactos (hoja Validacion_Parametros)
    detalle = []
    for col, nombre in (('CicloTotal', 'Ciclo Total'), ('Densidad', 'Densidad')):
        no_ex = param[param[f'Fuente{col}'] != 'Exacto']
        detalle.append(no_ex.assign(Parametro=nombre, ValorUsado=no_ex[col], Fuente=no_ex[f'Fuente{col}'],
                                    Detalle=no_ex[f'Detalle{col}'])[
            ['Variedad', 'idTipoProgramaVariedadProduccion', 'SemanaISO', 'Invernadero',
             'Parametro', 'ValorUsado', 'Fuente', 'Detalle']])
    validacion_parametros = pd.concat(detalle, ignore_index=True).assign(FincaSector=ins['FincaSector'])
    n_no_exacto = len(validacion_parametros)
    if n_no_exacto:
        filas.append(_fila(ins, 'AVISO', 'Parametros no exactos', n_no_exacto,
                           'Combinaciones variedad x semana x invernadero que usaron un respaldo (hoja Validacion_Parametros)'))

    siembras_err = pd.concat(siembras_err, ignore_index=True) if siembras_err else pd.DataFrame()
    return filas, siembras_err, validacion_parametros


def validar_todas(insumos, p):
    """Valida todas las fincas. Devuelve (reporte, siembras_con_error, validacion_parametros)."""
    filas, errs, vps = [], [], []
    for ins in insumos.values():
        f, e, v = validar_finca(ins, p)
        filas += f
        errs.append(e)
        vps.append(v)
    reporte = pd.DataFrame(filas, columns=['FincaSector', 'Nivel', 'Validacion', 'Cantidad', 'Detalle'])
    reporte = reporte.sort_values(['FincaSector', 'Nivel'], ascending=[True, False],  # ERROR antes que AVISO
                                  kind='stable').reset_index(drop=True)
    errs = [e for e in errs if not e.empty]
    return (reporte, pd.concat(errs, ignore_index=True) if errs else pd.DataFrame(),
            pd.concat(vps, ignore_index=True) if vps else pd.DataFrame())
