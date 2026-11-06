"""Fase 5 -- Resultados: reasignacion por bloque de variedad, estado semanal de camas, validacion de
capacidad, informe de cumplimiento y exportacion a Excel."""
from collections import defaultdict
from datetime import timedelta

import pandas as pd

COLS_ASIGNACION = [
    'SiembraUID', 'ProgramacionSiembraID', 'DetalleID', 'Finca', 'Sector', 'Invernadero', 'Cama',
    'idCamaInvernadero', 'idTipoProgramaVariedadProduccion', 'Variedad', 'DiasLuz', 'SemanaIdx',
    'FechaSiembra', 'FechaInicioAlistamiento', 'FechaFinOcupacion', 'PlantasAsignadas', 'CapacidadCama',
    'PorcentajeOcupacionCama', 'OcupacionM2',
]

HOJAS_EXCEL = [
    'Resumen_Corrida', 'Validaciones', 'Validacion_Parametros', 'Frente_por_Semana', 'Asignaciones',
    'Validacion_Capacidad', 'Alertas_Insuficiencia', 'Resumen_Invernadero', 'Resultado_Grupos_DiasLuz',
    'Estado_Semanal_Camas', 'Estado_Semanal_Largo', 'Cumplimiento_Restricciones', 'Dias_Entre_Siembras',
    'Alertas_Reasignacion',
]


def _alertas_insuficiencia(m):
    filas = []
    for i in m['lista_siembras']:
        s = m['siembras_dict'][i]
        d = m['deficits_finales'].get(i, s['numeroPlantasReales'])
        if d and d > 0.5:
            dens = s.get('densidad')
            filas.append({'SiembraUID': i, 'ProgramacionSiembraID': s['ProgramacionSiembraID'],
                          'SemanaSiembra': s['SemanaISO'], 'Variedad': s['nombreUnico'], 'PlantasSinAsignar': round(d),
                          'CamasDe36m2Faltantes': round((d / dens) / 36, 2) if dens and pd.notna(dens) else None})
    return pd.DataFrame(filas, columns=['SiembraUID', 'ProgramacionSiembraID', 'SemanaSiembra', 'Variedad',
                                        'PlantasSinAsignar', 'CamasDe36m2Faltantes'])


def _reasignar_por_bloque(tabla, m):
    """No vuelve a resolver el MILP: toma el area ya decidida por siembra x invernadero y la empaca en
    zonas contiguas del zigzag (la variedad que aparece primero se queda con el frente), respetando
    la ocupacion HISTORICA real."""
    if tabla.empty:
        return pd.DataFrame(columns=COLS_ASIGNACION), pd.DataFrame(
            columns=['SiembraUID', 'Invernadero', 'Variedad', 'AreaSinReasignar'])
    compromisos = tabla.groupby(['SiembraUID', 'Invernadero']).agg(
        ProgramacionSiembraID=('ProgramacionSiembraID', 'first'), DetalleID=('DetalleID', 'first'),
        Finca=('Finca', 'first'), Sector=('Sector', 'first'), Variedad=('Variedad', 'first'),
        idTipoProgramaVariedadProduccion=('idTipoProgramaVariedadProduccion', 'first'),
        DiasLuz=('DiasLuz', 'first'), SemanaIdx=('SemanaIdx', 'first'), FechaSiembra=('FechaSiembra', 'first'),
        FechaInicioAlistamiento=('FechaInicioAlistamiento', 'first'), FechaFinOcupacion=('FechaFinOcupacion', 'first'),
        AreaNecesaria=('OcupacionM2', 'sum'), PlantasTotales=('PlantasAsignadas', 'sum'),
    ).reset_index()
    orden_var = (compromisos.groupby(['Invernadero', 'Variedad'])
                 .agg(PrimerInicio=('FechaSiembra', 'min'), AreaTotal=('AreaNecesaria', 'sum')).reset_index()
                 .sort_values(['Invernadero', 'PrimerInicio', 'AreaTotal'], ascending=[True, True, False]))

    cama_nombre = dict(zip(m['InfoCamas_idx']['CamaInvernaderoID'], m['InfoCamas_idx']['Cama']))
    reasignaciones, alertas = [], []
    for h in m['invernaderos']:
        camas_df = m['camas_por_invernadero'][h].sort_values('idx_zigzag')
        camas_h = camas_df['CamaInvernaderoID'].tolist()
        areas_h = camas_df.set_index('CamaInvernaderoID')['Area'].to_dict()
        ocupacion = defaultdict(list)  # cama_id -> [(ini, fin, area)]
        for cid in camas_h:
            for (ini, fin) in m['calendario_camas'].get(m['cama_id_to_key'].get(cid), []):
                ocupacion[cid].append((ini, fin, areas_h[cid]))

        for variedad in orden_var.loc[orden_var['Invernadero'] == h, 'Variedad']:
            comp_var = compromisos[(compromisos['Invernadero'] == h) &
                                   (compromisos['Variedad'] == variedad)].sort_values('FechaSiembra')
            for c in comp_var.to_dict('records'):
                densidad = c['PlantasTotales'] / c['AreaNecesaria'] if c['AreaNecesaria'] > 0 else 0
                restante, pos = c['AreaNecesaria'], 0
                while restante > 1e-6 and pos < len(camas_h):
                    cid = camas_h[pos]
                    area_cama = areas_h[cid]
                    ocupado = sum(a for (i2, f2, a) in ocupacion[cid]
                                  if c['FechaSiembra'] < f2 and i2 < c['FechaFinOcupacion'])
                    libre = max(0.0, area_cama - ocupado)
                    if libre <= 1e-6:
                        pos += 1
                        continue
                    usar = min(restante, libre)
                    ocupacion[cid].append((c['FechaSiembra'], c['FechaFinOcupacion'], usar))
                    reasignaciones.append({
                        'SiembraUID': c['SiembraUID'], 'ProgramacionSiembraID': c['ProgramacionSiembraID'],
                        'DetalleID': c['DetalleID'], 'Finca': c['Finca'], 'Sector': c['Sector'], 'Invernadero': h,
                        'Cama': cama_nombre[cid], 'idCamaInvernadero': cid,
                        'idTipoProgramaVariedadProduccion': c['idTipoProgramaVariedadProduccion'],
                        'Variedad': variedad, 'DiasLuz': c['DiasLuz'], 'SemanaIdx': c['SemanaIdx'],
                        'FechaSiembra': c['FechaSiembra'], 'FechaInicioAlistamiento': c['FechaInicioAlistamiento'],
                        'FechaFinOcupacion': c['FechaFinOcupacion'], 'PlantasAsignadas': round(usar * densidad),
                        'CapacidadCama': round(area_cama * densidad, 1),
                        'PorcentajeOcupacionCama': round(usar / area_cama, 3), 'OcupacionM2': round(usar, 2),
                    })
                    restante -= usar
                    if restante > 1e-6:
                        pos += 1
                if restante > 1e-6:
                    alertas.append({'SiembraUID': c['SiembraUID'], 'Invernadero': h, 'Variedad': variedad,
                                    'AreaSinReasignar': round(restante, 2)})
    return (pd.DataFrame(reasignaciones, columns=COLS_ASIGNACION),
            pd.DataFrame(alertas, columns=['SiembraUID', 'Invernadero', 'Variedad', 'AreaSinReasignar']))


def _estado_semanal(ins, m, tabla):
    """Estado de cada cama, semana a semana: CULTIVO_NUEVO:<variedad>, ALISTAMIENTO,
    OCUPADA_HIST_REAL o LIBRE (en ese orden de prioridad)."""
    inicio, H = ins['fecha_inicio_horizonte'], ins['horizonte_semanas']
    semanas = [inicio + timedelta(weeks=w) for w in range(H)]
    alist, cultivo = defaultdict(list), defaultdict(list)
    for r in tabla.itertuples(index=False):
        alist[r.idCamaInvernadero].append((r.FechaInicioAlistamiento, r.FechaSiembra, r.Variedad))
        cultivo[r.idCamaInvernadero].append((r.FechaSiembra, r.FechaFinOcupacion, r.Variedad))

    def activa(intervalos, ini_s, fin_s):
        for (ini, fin, var) in intervalos:
            if ini_s < fin and fin_s > ini:
                return var
        return None

    registros = []
    for cid, inv, cama in ins['InfoCamas'][['CamaInvernaderoID', 'Invernadero', 'Cama']].itertuples(index=False):
        hist = m['calendario_camas'].get((str(inv), str(cama)), [])
        for idx, ini_s in enumerate(semanas):
            fin_s = ini_s + timedelta(weeks=1)
            var = activa(cultivo.get(cid, []), ini_s, fin_s)
            if var is not None:
                estado = f"CULTIVO_NUEVO:{var}"
            elif activa(alist.get(cid, []), ini_s, fin_s) is not None:
                estado = 'ALISTAMIENTO'
            elif any(ini_s < fin and fin_s > ini for (ini, fin) in hist):
                estado = 'OCUPADA_HIST_REAL'
            else:
                estado = 'LIBRE'
            iso = ini_s.isocalendar()
            registros.append({'idCamaInvernadero': cid, 'Invernadero': inv, 'Cama': cama, 'SemanaIdx': idx,
                              'SemanaInicio': ini_s.date(), 'AnoSie': iso[0], 'SemanaSie': iso[1], 'Estado': estado})
    largo = pd.DataFrame(registros, columns=['idCamaInvernadero', 'Invernadero', 'Cama', 'SemanaIdx', 'SemanaInicio',
                                             'AnoSie', 'SemanaSie', 'Estado'])
    pivot = largo.pivot(index=['Invernadero', 'Cama'], columns='SemanaIdx', values='Estado')
    pivot.columns = [str(semanas[c].date()) for c in pivot.columns]
    return largo, pivot.reset_index()


def _validacion_capacidad(tabla):
    """Barrido de linea de tiempo por cama: la ocupacion simultanea no debe pasar del area real."""
    cols = ['idCamaInvernadero', 'Invernadero', 'Cama', 'Fecha', 'AreaCama', 'OcupacionM2Simultanea',
            'ExcesoM2', 'SiembrasSimultaneas']
    eventos = defaultdict(list)
    for r in tabla.itertuples(index=False):
        eventos[r.idCamaInvernadero].append((r.FechaSiembra, 1, r.OcupacionM2, r.SiembraUID))
        eventos[r.idCamaInvernadero].append((r.FechaFinOcupacion, -1, r.OcupacionM2, r.SiembraUID))
    unicas = tabla.drop_duplicates('idCamaInvernadero').set_index('idCamaInvernadero')
    viol = []
    for cid, evs in eventos.items():
        area = unicas.loc[cid, 'Area']
        if pd.isna(area):
            continue
        ocup, activas = 0.0, set()
        for fecha, delta, m2, uid in sorted(evs, key=lambda e: (e[0], e[1])):  # fin antes que inicio el mismo dia
            if delta == 1:
                ocup += m2
                activas.add(uid)
            else:
                ocup -= m2
                activas.discard(uid)
            if ocup > area + 0.01:
                viol.append({'idCamaInvernadero': cid, 'Invernadero': unicas.loc[cid, 'Invernadero'],
                             'Cama': unicas.loc[cid, 'Cama'], 'Fecha': fecha, 'AreaCama': round(area, 2),
                             'OcupacionM2Simultanea': round(ocup, 2), 'ExcesoM2': round(ocup - area, 2),
                             'SiembrasSimultaneas': ','.join(str(s) for s in sorted(activas))})
    df = pd.DataFrame(viol, columns=cols)
    return df.drop_duplicates(subset=['idCamaInvernadero', 'SiembrasSimultaneas']) if not df.empty else df


def _cumplimiento(m, tabla, capacidad, p):
    filas = []
    defs = [d for d in m['deficits_finales'].values() if d and d > 0.5]
    filas.append({'Restriccion': 'R1', 'Descripcion': 'Cobertura de demanda (toda siembra programada queda asignada)',
                  'Cumple': 'SI' if not defs else 'NO', 'Excepciones': len(defs),
                  'Detalle': 'Sin deficit' if not defs else f'{sum(defs):,.0f} plantas sin asignar en {len(defs)} siembras'})
    r2 = tabla[tabla['PlantasAsignadas'] > tabla['CapacidadCama'] + 0.5]
    filas.append({'Restriccion': 'R2', 'Descripcion': 'Plantas asignadas no exceden la capacidad (densidad x area) de la cama',
                  'Cumple': 'SI' if r2.empty else 'NO', 'Excepciones': len(r2),
                  'Detalle': 'OK' if r2.empty else f'{len(r2)} filas exceden su capacidad'})
    filas.append({'Restriccion': 'R6', 'Descripcion': 'Camas compartidas a la vez no exceden el area fisica real',
                  'Cumple': 'SI' if capacidad.empty else 'REVISAR', 'Excepciones': len(capacidad),
                  'Detalle': 'OK' if capacidad.empty else
                  f"Exceso maximo {capacidad['ExcesoM2'].max():.2f} m2 (hoja Validacion_Capacidad)"})

    usadas = set(tabla['idCamaInvernadero'].unique()) | {m['cama_key_to_id'][k] for k in m['calendario_camas']
                                                         if k in m['cama_key_to_id']}
    r9 = [(h, pos) for h, camas_h in m['camas_por_invernadero'].items()
          for ids in [camas_h['CamaInvernaderoID'].tolist()] for pos in range(1, len(ids))
          if ids[pos] in usadas and ids[pos - 1] not in usadas]
    filas.append({'Restriccion': 'R9', 'Descripcion': 'Orden zigzag: no se usa una cama sin haber usado la anterior',
                  'Cumple': 'SI' if not r9 else 'NO', 'Excepciones': len(r9),
                  'Detalle': 'OK' if not r9 else f'{len(r9)} saltos de orden (invernadero, posicion)'})
    invs_usados = {h for h in m['invernaderos'] if any(c in usadas for c in m['camas_por_invernadero'][h]['CamaInvernaderoID'])}
    vf = [(h, hp) for h, hp in m['invernadero_previo_en_frente'].items() if h in invs_usados and hp not in invs_usados]
    filas.append({'Restriccion': 'R9-Frente', 'Descripcion': 'Orden entre invernaderos de un mismo frente',
                  'Cumple': 'SI' if not vf else 'NO', 'Excepciones': len(vf),
                  'Detalle': 'OK' if not vf else f'{len(vf)} invernaderos usados sin el anterior de su frente: {vf}'})
    filas.append({'Restriccion': 'R7/R8', 'Descripcion': 'Racha de variedad por cama y ciclos de descanso',
                  'Cumple': 'NO VALIDABLE', 'Excepciones': 'N/A',
                  'Detalle': f'CiclosConsecutivos={p.ciclos_consecutivos} y CiclosDescanso={p.ciclos_descanso} son PLACEHOLDER'})
    filas.append({'Restriccion': 'R10', 'Descripcion': 'Buffer minimo (RF-18) entre productos distintos en la misma cama',
                  'Cumple': 'NO IMPLEMENTADA', 'Excepciones': '-', 'Detalle': f'incluir_r10={p.incluir_r10}'})
    g = m['grupos_dias_luz']
    ok = g == sorted(g, reverse=True)
    filas.append({'Restriccion': 'RF-14', 'Descripcion': 'Grupos DiasLuz: mayor DiasLuz primero dentro de cada semana',
                  'Cumple': 'SI' if ok else 'NO', 'Excepciones': 0 if ok else 'revisar', 'Detalle': f'Orden procesado: {g}'})
    return pd.DataFrame(filas)


def _dias_entre_siembras(m, tabla, capacidad):
    eventos = defaultdict(list)
    for key, intervalos in m['calendario_camas'].items():
        for (ini, fin) in intervalos:
            eventos[key].append({'FechaSiembra': ini, 'FechaFinOcupacion': fin, 'Origen': 'HISTORICO/REAL', 'Variedad': None})
    for r in tabla.itertuples(index=False):
        eventos[(str(r.Invernadero), str(r.Cama))].append(
            {'FechaSiembra': r.FechaSiembra, 'FechaFinOcupacion': r.FechaFinOcupacion, 'Origen': 'MODELO', 'Variedad': r.Variedad})
    con_violacion = set(capacidad['idCamaInvernadero'])
    filas = []
    for (inv, cama), evs in eventos.items():
        evs = sorted(evs, key=lambda e: e['FechaSiembra'])
        for k in range(1, len(evs)):
            prev, curr = evs[k - 1], evs[k]
            dias = (curr['FechaSiembra'] - prev['FechaFinOcupacion']).days
            filas.append({'Invernadero': inv, 'Cama': cama, 'CicloAnterior_Origen': prev['Origen'],
                          'CicloAnterior_Fin': prev['FechaFinOcupacion'], 'CicloNuevo_Origen': curr['Origen'],
                          'CicloNuevo_Variedad': curr['Variedad'], 'CicloNuevo_Inicio': curr['FechaSiembra'],
                          'DiasLibreEntreCiclos': dias, 'Solapado': dias < 0,
                          'TambienEsViolacionCapacidad': m['cama_key_to_id'].get((inv, cama)) in con_violacion})
    cols = ['Invernadero', 'Cama', 'CicloAnterior_Origen', 'CicloAnterior_Fin', 'CicloNuevo_Origen', 'CicloNuevo_Variedad',
            'CicloNuevo_Inicio', 'DiasLibreEntreCiclos', 'Solapado', 'TambienEsViolacionCapacidad']
    return pd.DataFrame(filas, columns=cols).sort_values(['Invernadero', 'Cama', 'CicloNuevo_Inicio']).reset_index(drop=True)


def _ordenar_por_frente(df, m, extra_orden=()):
    """Agrega Frente / OrdenFrente / PosicionZigzag y ordena por el orden real de llenado."""
    if df is None or len(df) == 0 or 'Invernadero' not in df.columns:
        return df
    orden = m['orden_grupo'].assign(_inv=m['orden_grupo']['Invernadero'].astype(str)).drop_duplicates('_inv').set_index('_inv')
    idx = m['InfoCamas_idx']
    zig = dict(zip(zip(idx['Invernadero'].astype(str), idx['Cama'].astype(str)), idx['idx_zigzag']))
    df = df.drop(columns=[c for c in ('idx_zigzag',) if c in df.columns]).copy()
    inv = df['Invernadero'].astype(str)
    df.insert(0, 'Frente', inv.map(orden['AgrupacionInvernadero']))
    df.insert(1, 'OrdenFrente', inv.map(orden['Orden']))
    claves = ['Frente', 'OrdenFrente']
    if 'Cama' in df.columns:
        df.insert(df.columns.get_loc('Cama') + 1, 'PosicionZigzag',
                  [zig.get((i, str(c))) for i, c in zip(inv, df['Cama'])])
        claves.append('PosicionZigzag')
    claves += [c for c in extra_orden if c in df.columns]
    return df.sort_values(claves, kind='stable', na_position='last').reset_index(drop=True)


def armar_resultados(ins, m, p):
    """Todas las tablas de salida de una finca-sector."""
    tabla_milp = pd.DataFrame(m['asignaciones_finales'], columns=COLS_ASIGNACION)
    alertas = _alertas_insuficiencia(m)
    tabla, alertas_reasig = _reasignar_por_bloque(tabla_milp, m)

    resumen_inv = tabla.groupby('Invernadero').agg(
        n_camas_usadas=('Cama', 'nunique'), plantas_totales=('PlantasAsignadas', 'sum'),
        variedades_distintas=('Variedad', 'nunique')).reset_index()

    largo, pivot = _estado_semanal(ins, m, tabla)
    tabla_excel = tabla.merge(ins['InfoCamas'][['CamaInvernaderoID', 'LargoCama', 'AnchoCama', 'Area']],
                              left_on='idCamaInvernadero', right_on='CamaInvernaderoID', how='left'
                              ).drop(columns=['CamaInvernaderoID'])
    capacidad = _validacion_capacidad(tabla_excel)
    cumplimiento = _cumplimiento(m, tabla, capacidad, p)
    dias = _dias_entre_siembras(m, tabla, capacidad)

    defs = [d for d in m['deficits_finales'].values() if d]
    resumen = {
        'FincaSector': ins['FincaSector'], 'InicioHorizonte': ins['fecha_inicio_horizonte'].date(),
        'FinHorizonte': ins['fecha_fin_horizonte'].date(), 'Semanas': ins['horizonte_semanas'],
        'Siembras': len(m['lista_siembras']), 'PlantasProgramadas': int(m['cola_priorizada']['numeroPlantasReales'].sum()),
        'PlantasAsignadas': int(tabla['PlantasAsignadas'].sum()), 'DeficitPlantas': round(sum(defs)),
        'SiembrasConDeficit': len(alertas), 'AreaSinReasignar_m2': round(alertas_reasig['AreaSinReasignar'].sum(), 1),
        'ViolacionesCapacidad': len(capacidad), 'Invernaderos': len(m['invernaderos']),
        'Camas': len(m['InfoCamas_idx']), 'FuenteOrden': ins['FuenteOrden'],
    }
    return {
        'resumen': resumen,
        'tabla_asignacion': tabla,  # la que va a SQL
        'Frente_por_Semana': m['frente_por_semana'],
        'Asignaciones': _ordenar_por_frente(tabla_excel, m, ('FechaSiembra',)),
        'Validacion_Capacidad': _ordenar_por_frente(capacidad, m, ('Fecha',)),
        'Alertas_Insuficiencia': alertas,
        'Resumen_Invernadero': _ordenar_por_frente(resumen_inv, m),
        'Resultado_Grupos_DiasLuz': m['resultados_por_grupo'],
        'Estado_Semanal_Camas': _ordenar_por_frente(pivot, m),
        'Estado_Semanal_Largo': _ordenar_por_frente(largo.drop(columns=['idCamaInvernadero', 'SemanaIdx']), m,
                                                    ('AnoSie', 'SemanaSie')),
        'Cumplimiento_Restricciones': cumplimiento,
        'Dias_Entre_Siembras': _ordenar_por_frente(dias, m, ('CicloNuevo_Inicio',)),
        'Alertas_Reasignacion': alertas_reasig,
    }


def exportar_excel(ruta, resultados, reporte_validaciones, validacion_parametros):
    """Un solo Excel con todas las fincas: cada hoja lleva la columna FincaSector."""
    hojas = {'Resumen_Corrida': pd.DataFrame([r['resumen'] for r in resultados.values()]),
             'Validaciones': reporte_validaciones, 'Validacion_Parametros': validacion_parametros}
    for hoja in HOJAS_EXCEL:
        if hoja in hojas:
            continue
        partes = [r[hoja].assign(FincaSector=fs)[['FincaSector'] + list(r[hoja].columns)]
                  for fs, r in resultados.items() if r[hoja] is not None and len(r[hoja])]
        if partes:
            hojas[hoja] = pd.concat(partes, ignore_index=True)
    with pd.ExcelWriter(ruta, engine='openpyxl') as writer:
        for hoja in HOJAS_EXCEL:
            df = hojas.get(hoja)
            if df is not None and len(df):
                df.to_excel(writer, sheet_name=hoja, index=False)
    return ruta
