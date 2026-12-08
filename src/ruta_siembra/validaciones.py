"""Fase 3 -- Validaciones de los insumos de cada finca-sector antes de correr el motor.

Cada problema queda como una fila con Nivel = ERROR (detiene la corrida) o AVISO (solo informa).
Las siembras con problema se listan en `siembras_con_error` para saber que cargar en las fuentes.
"""
import pandas as pd

from .transformaciones import (FUENTE_DIAS_LUZ_NO_APLICA, FUENTE_DIAS_LUZ_NO_CRISANTEMO, FUENTE_DIAS_LUZ_SINTETICO, FUENTE_PROYECCION,
                               parametros_requeridos)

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
    for aviso in ins.get('provisionales', []):
        filas.append(_fila(ins, 'AVISO', 'PROVISIONAL', '', aviso))

    # --- Siembras programadas ---------------------------------------------------------------
    if sh.empty:
        filas.append(_fila(ins, 'ERROR', 'Siembras programadas', 0,
                           f"No hay siembras PROGRAMADA de {', '.join(ins['Productos'])} desde la semana actual"))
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
    con_programas = set(sh['ClaseProducto'].astype(str).str.strip()) if 'ClaseProducto' in sh.columns else None
    for prod, (dias, fuente) in ins['alistamiento'].items():
        if fuente == 'Manual':  # ciclicos: la tabla debe tener el producto vigente aunque se usen los dias manuales
            if alist[(alist['Producto'] == prod) & (alist['Estado'] == 1)].empty:
                if con_programas is not None and prod not in con_programas:
                    filas.append(_fila(ins, 'AVISO', 'Alistamiento', 0,
                                       f"Falta Alistamiento vigente para {prod} (sin siembras programadas en el "
                                       f"horizonte; se exigira cuando las tenga)"))
                elif ins.get('provisional'):
                    filas.append(_fila(ins, 'AVISO', 'PROVISIONAL', '',
                                       f"Alistamiento: {prod} no esta en pa_ConsultaAlistamientoModeloRutaSiembra; "
                                       f"se usan {dias} dias"))
                else:
                    filas.append(_fila(ins, 'ERROR', 'Alistamiento', 0, f"Falta Alistamiento vigente para {prod}"))
        elif dias is None:
            filas.append(_fila(ins, 'ERROR', 'Alistamiento', 0,
                               f"Falta Alistamiento vigente para {prod} (ni en la tabla ni provisional)"))
        elif fuente == 'Provisional':
            filas.append(_fila(ins, 'AVISO', 'Alistamiento provisional', '',
                               f"{prod}: {dias // 7} semanas provisionales (no esta en "
                               f"pa_ConsultaAlistamientoModeloRutaSiembra)"))

    # --- Orden de invernaderos y camas --------------------------------------------------------
    if ins['Orden'].empty:
        filas.append(_fila(ins, 'ERROR', 'Orden de invernaderos', 0,
                           'SM_RTS.pa_ConsultaOrdenInvernaderoModeloRutaSiembra no trae orden '
                           'de invernaderos para esta finca-sector'))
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
    # Una fila de ERROR por parametro x variedad, con las semanas en que falta (en ningun invernadero).
    con_id = sh.dropna(subset=['idTipoProgramaVariedadProduccion'])
    if not con_id.empty and ins['invernaderos_finca']:
        llaves = list(zip(con_id['idTipoProgramaVariedadProduccion'].astype(int), con_id['SemanaISO'].astype(int)))
        for col, nombre in (('CicloTotal', 'Ciclo Total'), ('Densidad', 'Densidad'), ('DiasLuz', 'Dias Luz')):
            n_inv = (param.dropna(subset=[col])
                     .groupby(['idTipoProgramaVariedadProduccion', 'SemanaISO'])['Invernadero'].nunique())
            sin_param = con_id[[n_inv.get(k, 0) == 0 for k in llaves]]
            if sin_param.empty:
                continue
            for (variedad, id_prod), g in sin_param.groupby(['nombreUnico', 'idTipoProgramaVariedadProduccion']):
                semanas = ', '.join(str(int(s)) for s in sorted(g['SemanaISO'].unique()))
                filas.append(_fila(ins, 'ERROR', f'Sin {nombre}', len(g),
                                   f"{variedad} (ID {int(id_prod)}) no tiene {nombre} en parametros dinamicos "
                                   f"en ningun invernadero. Semanas: {semanas}"))
            siembras_err.append(_siembras(ins, sin_param, f'Sin {nombre}'))

    reglas = ins['reglas']
    ids_regla = set(reglas['idTipoProgramaVariedad'].astype(int))
    sin_regla = con_id[~con_id['idTipoProgramaVariedadProduccion'].astype(int).isin(ids_regla)]
    if not sin_regla.empty:
        filas.append(_fila(ins, 'ERROR', 'Reglas basicas', len(sin_regla),
                           'Siembras de variedades sin reglas de compatibilidad (tipo de invernadero, cama, orillera)'))
        siembras_err.append(_siembras(ins, sin_regla, 'Sin reglas basicas'))

    # RF-06/RF-07: los ciclos consecutivos / de descanso no tienen valor por defecto.
    if 'TieneReglaCiclos' in reglas.columns:
        sin_ciclos_ids = set(reglas.loc[~reglas['TieneReglaCiclos'], 'idTipoProgramaVariedad'].astype(int))
        sin_ciclos = con_id[con_id['idTipoProgramaVariedadProduccion'].astype(int).isin(sin_ciclos_ids)]
        if not sin_ciclos.empty:
            variedades = sorted(sin_ciclos['nombreUnico'].dropna().astype(str).unique())
            filas.append(_fila(ins, 'ERROR', 'Sin ciclos consecutivos / descanso', len(sin_ciclos),
                               f"{len(variedades)} variedades sin regla en SM_RTS.ReglasBasicasDetalles: "
                               f"{', '.join(variedades)}"))
            siembras_err.append(_siembras(ins, sin_ciclos, 'Sin ciclos consecutivos / descanso'))

    # Detalle de los parametros que no salieron exactos (hoja Validacion_Parametros)
    sint = param[param['FuenteDiasLuz'] == FUENTE_DIAS_LUZ_SINTETICO] if 'FuenteDiasLuz' in param else param.iloc[0:0]
    if not sint.empty:
        variedades = sorted(sint['Variedad'].dropna().astype(str).unique())
        filas.append(_fila(ins, 'AVISO', 'Dias Luz sintetico', len(variedades),
                           f"Variedades que requieren luz sin 'Dias Luz' en la base: valor aleatorio "
                           f"{p.dias_luz_min}-{p.dias_luz_max} fijo por variedad: {', '.join(variedades)}"))
    detalle = []
    for nombre, col in parametros_requeridos(p, ins.get('aplica_dias_luz', ins['TipoProducto'] == 1)).items():
        no_ex = param[~param[f'Fuente{col}'].isin(['Exacto', FUENTE_DIAS_LUZ_NO_APLICA, FUENTE_DIAS_LUZ_NO_CRISANTEMO])]
        detalle.append(no_ex.assign(Parametro=nombre, ValorUsado=no_ex[col], Fuente=no_ex[f'Fuente{col}'],
                                    Detalle=no_ex[f'Detalle{col}'])[
            ['Variedad', 'idTipoProgramaVariedadProduccion', 'SemanaISO', 'Invernadero',
             'Parametro', 'ValorUsado', 'Fuente', 'Detalle']])
    validacion_parametros = pd.concat(detalle, ignore_index=True).assign(FincaSector=ins['FincaSector'])
    n_no_exacto = len(validacion_parametros)
    if n_no_exacto and p.parametros_con_respaldo:
        filas.append(_fila(ins, 'AVISO', 'Parametros no exactos', n_no_exacto,
                           'Combinaciones variedad x semana x invernadero que usaron un respaldo (hoja Validacion_Parametros)'))
    elif n_no_exacto:
        filas.append(_fila(ins, 'AVISO', 'Invernaderos sin parametro exacto', n_no_exacto,
                           'Combinaciones variedad x semana x invernadero sin el dato exacto: la siembra no puede ir a '
                           'ese invernadero (hoja Validacion_Parametros)'))

    de_proyeccion = validacion_parametros[validacion_parametros['Fuente'] == FUENTE_PROYECCION]
    if not de_proyeccion.empty:
        variedades = sorted(de_proyeccion['Variedad'].dropna().astype(str).unique())
        filas.append(_fila(ins, 'AVISO', 'Parametros de PROYECCION', len(variedades),
                           'Variedades sin parametros de produccion que usaron los del invernadero PROYECCION '
                           f"({', '.join(sorted(de_proyeccion['Parametro'].unique()))}): {', '.join(variedades)}"))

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


def fincas_a_omitir(reporte, insumos):
    """FincaSector que no deben ir al modelo: las que tienen ERROR y los demas grupos de la misma Finca + Sector.

    Los grupos de una finca-sector (p. ej. JARDINES perennes -> diversificados -> crisantemos) comparten
    camas: si un grupo no corre, sus camas quedarian libres para los siguientes, asi que se omiten todos.
    Las demas fincas corren normal; el ERROR queda en el reporte para que se carguen los datos.
    """
    con_error = set(reporte.loc[reporte['Nivel'] == 'ERROR', 'FincaSector'])
    llaves = {(insumos[fs]['Finca'], insumos[fs]['Sector']) for fs in con_error if fs in insumos}
    return [fs for fs, ins in insumos.items() if fs in con_error or (ins['Finca'], ins['Sector']) in llaves]
