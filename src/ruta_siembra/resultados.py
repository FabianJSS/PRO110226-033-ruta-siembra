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
    'Resumen_Corrida', 'Validaciones', 'Validacion_Parametros', 'Siembras_Real_Programado',
    'Frente_por_Semana', 'Asignaciones',
    'Validacion_Capacidad', 'Alertas_Insuficiencia', 'Resumen_Invernadero', 'Resultado_Grupos_DiasLuz',
    'Estado_Semanal_Camas', 'Estado_Semanal_Largo', 'Cumplimiento_Restricciones', 'Dias_Entre_Siembras',
    'Llenado_Continuo', 'Alertas_Reasignacion', 'Ajuste_Minoritarias',
]


MAX_FILAS_EXCEL = 1_000_000   # una hoja de Excel admite 1.048.576 filas

COLS_REAL_PROGRAMADO = [
    'Origen', 'Finca', 'Sector', 'Invernadero', 'Cama', 'NroCama', 'Tabla', 'Producto', 'Variedad',
    'idTipoProgramaVariedad', 'ProgramacionSiembraID', 'SiembraID', 'FechaInicioAlistamiento',
    'FechaSiembra', 'AnoSiembra', 'SemSiembra', 'FechaDesbotone', 'FechaDescarte', 'AnoDescarte', 'SemDescarte',
    'Plantas', 'OcupacionM2', 'PorcentajeOcupacionCama',
]


def _ano_sem_iso(fechas):
    """Anio y semana ISO (ej. 1 y 2 de enero de 2027 -> 2026, semana 53)."""
    f = pd.to_datetime(pd.Series(fechas))
    iso = f.dt.isocalendar()
    return iso['year'].astype('Int64').values, iso['week'].astype('Int64').values


def _siembras_real_programado(ins, m, tabla):
    """Una sola tabla para revisar: siembras REAL del sector + PROGRAMADA asignadas por el modelo
    (y las PROGRAMADA que quedaron sin cama, con las plantas faltantes)."""
    from .transformaciones import orden_natural, parse_cama

    sie = ins['InfoSiembras']
    real = sie[sie['Origen'] == 'REAL']
    partes = [pd.DataFrame({
        'Origen': 'REAL', 'Finca': real['Finca'], 'Sector': real.get('Sector', ins['Sector']),
        'Invernadero': real['Invernadero'],
        'Cama': real['Cama'], 'Producto': real['ClaseProducto'], 'Variedad': real['nombreUnico'],
        'idTipoProgramaVariedad': real['idTipoProgramaVariedad'],
        'ProgramacionSiembraID': real.get('ProgramacionSiembraID'), 'SiembraID': real.get('SiembraID'),
        'FechaInicioAlistamiento': pd.NaT, 'FechaSiembra': real['FechaSiembra'],
        'FechaDesbotone': pd.to_datetime(real['fechaDesbotone']) if 'fechaDesbotone' in real else pd.NaT,
        'FechaDescarte': real['fechaDescarte'], 'Plantas': real['numeroPlantasReales'],
        'OcupacionM2': real.get('areaOcupacionPlantas'), 'PorcentajeOcupacionCama': None,
    })]

    producto_por_uid = {i: s.get('ClaseProducto') for i, s in m['siembras_dict'].items()}
    if not tabla.empty:
        partes.append(pd.DataFrame({
            'Origen': 'PROGRAMADA (modelo)', 'Finca': tabla['Finca'], 'Sector': tabla['Sector'],
            'Invernadero': tabla['Invernadero'], 'Cama': tabla['Cama'],
            'Producto': tabla['SiembraUID'].map(producto_por_uid), 'Variedad': tabla['Variedad'],
            'idTipoProgramaVariedad': tabla['idTipoProgramaVariedadProduccion'],
            'ProgramacionSiembraID': tabla['ProgramacionSiembraID'], 'SiembraID': None,
            'FechaInicioAlistamiento': tabla['FechaInicioAlistamiento'], 'FechaSiembra': tabla['FechaSiembra'],
            'FechaDesbotone': pd.NaT, 'FechaDescarte': tabla['FechaFinOcupacion'], 'Plantas': tabla['PlantasAsignadas'],
            'OcupacionM2': tabla['OcupacionM2'], 'PorcentajeOcupacionCama': tabla['PorcentajeOcupacionCama'],
        }))

    sin_cama = [(i, s, d) for i, s in m['siembras_dict'].items()
                for d in [m['deficits_finales'].get(i, s['numeroPlantasReales'])] if d and d > 0.5]
    if sin_cama:
        partes.append(pd.DataFrame([{
            'Origen': 'PROGRAMADA SIN CAMA', 'Finca': ins['Finca'], 'Sector': ins['Sector'],
            'Producto': s.get('ClaseProducto'), 'Variedad': s.get('nombreUnico'),
            'idTipoProgramaVariedad': s.get('idTipoProgramaVariedadProduccion'),
            'ProgramacionSiembraID': s.get('ProgramacionSiembraID'), 'FechaSiembra': s['FechaSiembra'],
            'Plantas': round(d),
        } for i, s, d in sin_cama]))

    df = pd.concat(partes, ignore_index=True).reindex(columns=COLS_REAL_PROGRAMADO)
    for col in ('FechaInicioAlistamiento', 'FechaSiembra', 'FechaDesbotone', 'FechaDescarte'):
        df[col] = pd.to_datetime(df[col])
    df['AnoSiembra'], df['SemSiembra'] = _ano_sem_iso(df['FechaSiembra'])
    df['AnoDescarte'], df['SemDescarte'] = _ano_sem_iso(df['FechaDescarte'])
    partes_cama = df['Cama'].apply(lambda c: parse_cama(c) if pd.notna(c) else (None, None))
    df['NroCama'] = pd.array([x[0] for x in partes_cama], dtype='Int64')
    df['Tabla'] = [x[1] for x in partes_cama]
    df['_inv'] = df['Invernadero'].apply(lambda v: orden_natural(v) if pd.notna(v) else (2, 0, ''))
    df = df.sort_values(['_inv', 'NroCama', 'Tabla', 'FechaSiembra'], kind='stable', na_position='last')
    return df.drop(columns='_inv').reset_index(drop=True)


COLS_ASIGNACIONES_EXCEL = [
    'Origen', 'SiembraUID', 'ProgramacionSiembraID', 'DetalleID', 'SiembraID', 'Finca', 'Sector', 'Invernadero',
    'Cama', 'NroCama', 'Tabla', 'idCamaInvernadero', 'idTipoProgramaVariedadProduccion', 'Producto', 'Variedad',
    'DiasLuz', 'SemanaIdx', 'FechaInicioAlistamiento', 'FechaSiembra', 'AnoSiembra', 'SemanaSiembra',
    'FechaFinOcupacion', 'AnoDescarte', 'SemanaDescarte', 'PlantasAsignadas', 'CapacidadCama',
    'PorcentajeOcupacionCama', 'OcupacionM2', 'LargoCama', 'AnchoCama', 'Area',
]


def _asignaciones_con_real(ins, tabla_excel):
    """Hoja Asignaciones: siembras REAL del sector + asignaciones del modelo con la misma estructura.
    En REAL, PorcentajeOcupacionCama = areaOcupacionPlantas / area de la cama (igual que en el modelo) y
    CapacidadCama = plantas por m2 de la siembra x area de la cama."""
    from .transformaciones import parse_cama

    camas = ins['InfoCamas'][['CamaInvernaderoID', 'Invernadero', 'Cama', 'LargoCama', 'AnchoCama', 'Area']
                             ].drop_duplicates('CamaInvernaderoID')
    sie = ins['InfoSiembras']
    real = sie[sie['Origen'] == 'REAL'].copy()
    if 'idCamaInvernadero' not in real.columns:   # sin id de cama: se cruza por invernadero + cama
        clave = dict(zip(zip(camas['Invernadero'].astype(str), camas['Cama'].astype(str)), camas['CamaInvernaderoID']))
        real['idCamaInvernadero'] = [clave.get((str(i), str(c))) for i, c in zip(real['Invernadero'], real['Cama'])]
    real = real.merge(camas.drop(columns=['Invernadero', 'Cama']), left_on='idCamaInvernadero',
                      right_on='CamaInvernaderoID', how='left')
    area_ocup = pd.to_numeric(real.get('areaOcupacionPlantas', pd.Series(index=real.index, dtype=float)),
                              errors='coerce')
    plantas = pd.to_numeric(real['numeroPlantasReales'], errors='coerce')
    df_real = pd.DataFrame({
        'Origen': 'REAL', 'ProgramacionSiembraID': real.get('ProgramacionSiembraID'),
        'DetalleID': real.get('DetalleID'), 'SiembraID': real.get('SiembraID'), 'Finca': real['Finca'],
        'Sector': real.get('Sector', ins['Sector']), 'Invernadero': real['Invernadero'], 'Cama': real['Cama'],
        'idCamaInvernadero': real['idCamaInvernadero'], 'idTipoProgramaVariedadProduccion': real['idTipoProgramaVariedad'],
        'Producto': real['ClaseProducto'], 'Variedad': real['nombreUnico'], 'FechaSiembra': real['FechaSiembra'],
        'FechaFinOcupacion': real['fechaDescarte'], 'PlantasAsignadas': plantas,
        'CapacidadCama': (plantas / area_ocup * real['Area']).where(area_ocup > 0).round(1),
        'PorcentajeOcupacionCama': (area_ocup / real['Area']).where(real['Area'] > 0).round(3),
        'OcupacionM2': area_ocup.round(2), 'LargoCama': real['LargoCama'], 'AnchoCama': real['AnchoCama'],
        'Area': real['Area'],
    })
    df = pd.concat([df_real, tabla_excel.assign(Origen='PROGRAMADA (modelo)')], ignore_index=True)
    for col in ('FechaInicioAlistamiento', 'FechaSiembra', 'FechaFinOcupacion'):
        df[col] = pd.to_datetime(df[col])
    df['AnoSiembra'], df['SemanaSiembra'] = _ano_sem_iso(df['FechaSiembra'])
    df['AnoDescarte'], df['SemanaDescarte'] = _ano_sem_iso(df['FechaFinOcupacion'])
    partes_cama = df['Cama'].apply(lambda c: parse_cama(c) if pd.notna(c) else (None, None))
    df['NroCama'] = pd.array([x[0] for x in partes_cama], dtype='Int64')
    df['Tabla'] = [x[1] for x in partes_cama]
    return df.reindex(columns=COLS_ASIGNACIONES_EXCEL)


def _alertas_insuficiencia(m):
    filas = []
    for i in m['lista_siembras']:
        s = m['siembras_dict'][i]
        d = m['deficits_finales'].get(i, s['numeroPlantasReales'])
        if d and d > 0.5:
            dens = s.get('densidad')
            filas.append({'SiembraUID': i, 'ProgramacionSiembraID': s['ProgramacionSiembraID'],
                          'SemanaSiembra': s['SemanaISO'], 'Producto': s.get('ClaseProducto'),
                          'Variedad': s['nombreUnico'], 'PlantasSinAsignar': round(d),
                          'CamasDe36m2Faltantes': round((d / dens) / 36, 2) if dens and pd.notna(dens) else None})
    return pd.DataFrame(filas, columns=['SiembraUID', 'ProgramacionSiembraID', 'SemanaSiembra', 'Producto', 'Variedad',
                                        'PlantasSinAsignar', 'CamasDe36m2Faltantes'])


def _lunes(fecha):
    fecha = pd.Timestamp(fecha).normalize()
    return fecha - pd.Timedelta(days=fecha.weekday())


def _reasignar_por_bloque(tabla, m):
    """No vuelve a resolver el MILP: toma el area ya decidida por siembra x invernadero y la empaca
    en el zigzag del invernadero (1A, 1B, 2A, ...) sin dejar camas vacias en medio.

    Orden de llenado dentro del invernadero: semana de siembra -> Dias Luz (mayor primero) -> variedad.
    Cada siembra toma la primera cama disponible. La disponibilidad frente al cultivo anterior
    (HISTORICO/REAL) se mide por semana: una cama que se libera en la misma semana ISO en que empieza
    el alistamiento de la siembra cuenta como disponible (el programa es semanal; el descarte dia a dia
    de cada cama no debe partir el invernadero en mosaico). Se compara contra el inicio del
    alistamiento, no contra la siembra: en perennes el alistamiento es de varias semanas."""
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
    compromisos['_semana'] = compromisos['FechaSiembra'].apply(_lunes)
    compromisos = compromisos.sort_values(['_semana', 'DiasLuz', 'Variedad', 'FechaSiembra', 'SiembraUID'],
                                          ascending=[True, False, True, True, True], kind='stable')

    # Inicio de la ocupacion de cada siembra = inicio del alistamiento (si falta, la siembra).
    compromisos['_ini_ocup'] = compromisos['FechaInicioAlistamiento'].fillna(compromisos['FechaSiembra'])
    compromisos['_semana_ini'] = compromisos['_ini_ocup'].apply(_lunes)
    dia_libre = m.get('dia_libre', pd.Timedelta(days=1))

    cama_nombre = dict(zip(m['InfoCamas_idx']['CamaInvernaderoID'], m['InfoCamas_idx']['Cama']))
    reasignaciones, alertas = [], []
    # RF-15 a RF-18: el reempaque no conoce productos ni variedades. En invernaderos donde conviven varios
    # productos (o con Lily / Matsumoto) se deja la asignacion del MILP, que ya respeta esas reglas.
    fam_cama = m.get('occ_fam_por_cama') if m.get('reglas_mezcla') else None
    mantener_milp = set()
    if fam_cama is not None and not compromisos.empty:
        ini_h, fin_h = compromisos['FechaInicioAlistamiento'].min(), compromisos['FechaFinOcupacion'].max()
        for h in m['invernaderos']:
            fams = {fa for cid in m['camas_por_invernadero'][h]['CamaInvernaderoID']
                    for (a, b, fa, _, _) in fam_cama.get(cid, ()) if a < fin_h and ini_h < b}
            if len(fams) > 1 or fams & {'LILY', 'MATSUMOTO'}:
                mantener_milp.add(h)
        if mantener_milp:
            reasignaciones.extend(tabla[tabla['Invernadero'].isin(mantener_milp)][COLS_ASIGNACION].to_dict('records'))
    for h in m['invernaderos']:
        if h in mantener_milp:
            continue
        camas_df = m['camas_por_invernadero'][h].sort_values('idx_zigzag')
        camas_h = camas_df['CamaInvernaderoID'].tolist()
        areas_h = camas_df.set_index('CamaInvernaderoID')['Area'].to_dict()
        # cama_id -> [(ini, fin, area, semana_de_liberacion)]; semana_de_liberacion solo para HISTORICO/REAL
        ocupacion = defaultdict(list)
        for cid in camas_h:
            for (ini, fin) in m['calendario_camas'].get(m['cama_id_to_key'].get(cid), []):
                ocupacion[cid].append((ini, fin, areas_h[cid], _lunes(fin + dia_libre)))

        for c in compromisos[compromisos['Invernadero'] == h].to_dict('records'):
            densidad = c['PlantasTotales'] / c['AreaNecesaria'] if c['AreaNecesaria'] > 0 else 0
            restante, pos = c['AreaNecesaria'], 0
            while restante > 1e-6 and pos < len(camas_h):
                cid = camas_h[pos]
                area_cama = areas_h[cid]
                ocupado = 0.0
                for (i2, f2, a, sem_lib) in ocupacion[cid]:
                    if i2 >= c['FechaFinOcupacion']:
                        continue
                    # cultivo anterior: bloquea si se libera en una semana posterior a la del inicio del
                    # alistamiento; asignacion del modelo: bloquea si se cruza en fechas (con alistamiento).
                    if (sem_lib > c['_semana_ini']) if sem_lib is not None else (c['_ini_ocup'] < f2):
                        ocupado += a
                libre = max(0.0, area_cama - ocupado)
                if libre <= 1e-6:
                    pos += 1
                    continue
                usar = min(restante, libre)
                ocupacion[cid].append((c['_ini_ocup'], c['FechaFinOcupacion'], usar, None))
                reasignaciones.append({
                    'SiembraUID': c['SiembraUID'], 'ProgramacionSiembraID': c['ProgramacionSiembraID'],
                    'DetalleID': c['DetalleID'], 'Finca': c['Finca'], 'Sector': c['Sector'], 'Invernadero': h,
                    'Cama': cama_nombre[cid], 'idCamaInvernadero': cid,
                    'idTipoProgramaVariedadProduccion': c['idTipoProgramaVariedadProduccion'],
                    'Variedad': c['Variedad'], 'DiasLuz': c['DiasLuz'], 'SemanaIdx': c['SemanaIdx'],
                    'FechaSiembra': c['FechaSiembra'], 'FechaInicioAlistamiento': c['FechaInicioAlistamiento'],
                    'FechaFinOcupacion': c['FechaFinOcupacion'], 'PlantasAsignadas': round(usar * densidad),
                    'CapacidadCama': round(area_cama * densidad, 1),
                    'PorcentajeOcupacionCama': round(usar / area_cama, 3), 'OcupacionM2': round(usar, 2),
                })
                restante -= usar
                if restante > 1e-6:
                    pos += 1
            if restante > 1e-6:
                alertas.append({'SiembraUID': c['SiembraUID'], 'Invernadero': h, 'Variedad': c['Variedad'],
                                'AreaSinReasignar': round(restante, 2)})
    return (pd.DataFrame(reasignaciones, columns=COLS_ASIGNACION),
            pd.DataFrame(alertas, columns=['SiembraUID', 'Invernadero', 'Variedad', 'AreaSinReasignar']))


COLS_AJUSTE_MINORITARIAS = [
    'Invernadero', 'Cama', 'idCamaInvernadero', 'FechaSiembra', 'PlantasCama', 'VariedadRetirada',
    'SiembraUIDRetirada', 'ProgramacionSiembraIDRetirada', 'PlantasRetiradas', 'PorcentajeDeLaCama',
    'VariedadQueCompleta', 'SiembraUIDQueCompleta', 'ProgramacionSiembraIDQueCompleta', 'PlantasAgregadas',
]


def _ajustar_minoritarias(tabla, umbral, m):
    """Despues del motor (no cambia el MILP): en cada cama y semana de siembra, una variedad con `umbral`
    (ej. 0.02) o menos de las plantas de la cama no se siembra ahi; su espacio lo toma la variedad
    mayoritaria de la cama (operativamente no se siembran 2 plantas en una cama de 4.000).
    Las plantas retiradas quedan sin sembrar y la siembra mayoritaria recibe plantas de mas, a su densidad.
    Solo se mezclan variedades del mismo producto. Devuelve (tabla ajustada, detalle)."""
    if not umbral or tabla.empty:
        return tabla, pd.DataFrame(columns=COLS_AJUSTE_MINORITARIAS)
    prod = {i: str(s.get('ClaseProducto', '')).strip() for i, s in m['siembras_dict'].items()}
    t = tabla.reset_index(drop=True).copy()
    t['_prod'] = t['SiembraUID'].map(prod)
    t['_sem'] = t['FechaSiembra'].apply(_lunes)
    quitar, detalle = [], []
    for (cid, _sem, _prod), g in t.groupby(['idCamaInvernadero', '_sem', '_prod'], sort=False):
        if g['Variedad'].nunique() < 2:
            continue
        total = g['PlantasAsignadas'].sum()
        por_var = g.groupby('Variedad')['PlantasAsignadas'].sum().sort_values(ascending=False, kind='stable')
        mayor = por_var.index[0]
        menores = [v for v, n in por_var.items() if v != mayor and total > 0 and n / total <= umbral]
        if not menores:
            continue
        k = g[g['Variedad'] == mayor]['PlantasAsignadas'].idxmax()   # fila de la mayoritaria que recibe
        densidad = t.at[k, 'PlantasAsignadas'] / t.at[k, 'OcupacionM2'] if t.at[k, 'OcupacionM2'] > 0 else 0
        for idx in g.index[g['Variedad'].isin(menores)]:
            r = t.loc[idx]
            agregadas = round(r['OcupacionM2'] * densidad)
            t.at[k, 'OcupacionM2'] = round(t.at[k, 'OcupacionM2'] + r['OcupacionM2'], 2)
            t.at[k, 'PorcentajeOcupacionCama'] = round(t.at[k, 'PorcentajeOcupacionCama'] + r['PorcentajeOcupacionCama'], 3)
            t.at[k, 'PlantasAsignadas'] = t.at[k, 'PlantasAsignadas'] + agregadas
            quitar.append(idx)
            detalle.append({
                'Invernadero': r['Invernadero'], 'Cama': r['Cama'], 'idCamaInvernadero': cid,
                'FechaSiembra': r['FechaSiembra'], 'PlantasCama': int(total), 'VariedadRetirada': r['Variedad'],
                'SiembraUIDRetirada': r['SiembraUID'], 'ProgramacionSiembraIDRetirada': r['ProgramacionSiembraID'],
                'PlantasRetiradas': int(r['PlantasAsignadas']),
                'PorcentajeDeLaCama': round(r['PlantasAsignadas'] / total, 4) if total else None,
                'VariedadQueCompleta': mayor, 'SiembraUIDQueCompleta': t.at[k, 'SiembraUID'],
                'ProgramacionSiembraIDQueCompleta': t.at[k, 'ProgramacionSiembraID'], 'PlantasAgregadas': int(agregadas)})
    t = t.drop(index=quitar).drop(columns=['_prod', '_sem']).reset_index(drop=True)
    return t, pd.DataFrame(detalle, columns=COLS_AJUSTE_MINORITARIAS)


def _llenado_continuo(m, tabla):
    """Revisa el llenado de cada invernadero en zigzag. Devuelve una fila por problema:
    - 'Semana fuera de orden': la cama se siembra en una semana anterior a la de una cama previa.
    - 'Cama vacia en medio': cama sin siembra del modelo, libre de cultivo anterior, antes de la
      ultima cama sembrada del invernadero."""
    cols = ['Invernadero', 'Cama', 'PosicionZigzag', 'Problema', 'Detalle']
    if tabla.empty:
        return pd.DataFrame(columns=cols)
    primera = tabla.assign(_sem=tabla['FechaSiembra'].apply(_lunes)).groupby('idCamaInvernadero')['_sem'].min().to_dict()
    filas = []
    for h in m['invernaderos']:
        camas_df = m['camas_por_invernadero'][h].sort_values('idx_zigzag')
        ids, nombres = camas_df['CamaInvernaderoID'].tolist(), camas_df['Cama'].astype(str).tolist()
        usadas = [k for k, cid in enumerate(ids) if cid in primera]
        if not usadas:
            continue
        ultima_semana = max(primera[ids[k]] for k in usadas)
        max_prev = None
        for k in range(usadas[-1] + 1):
            cid = ids[k]
            if cid in primera:
                if max_prev is not None and primera[cid] < max_prev:
                    filas.append({'Invernadero': h, 'Cama': nombres[k], 'PosicionZigzag': k,
                                  'Problema': 'Semana fuera de orden',
                                  'Detalle': f"semana {primera[cid].date()} despues de una cama de {max_prev.date()}"})
                max_prev = primera[cid] if max_prev is None else max(max_prev, primera[cid])
            else:
                hist = m['calendario_camas'].get(m['cama_id_to_key'].get(cid), [])
                if not any(_lunes(fin) > ultima_semana for (_, fin) in hist):
                    filas.append({'Invernadero': h, 'Cama': nombres[k], 'PosicionZigzag': k,
                                  'Problema': 'Cama vacia en medio',
                                  'Detalle': f"libre de cultivo anterior y sin siembra hasta {ultima_semana.date()}"})
    return pd.DataFrame(filas, columns=cols)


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

    # Camas que se reportan: las de los invernaderos de la corrida (con orden). Si la finca-sector se
    # corre por grupos de productos, solo los invernaderos donde este grupo asigno algo.
    camas_estado = ins['InfoCamas']
    invs_corrida = {str(h) for h in m['invernaderos']}
    if '[' in ins['FincaSector']:
        invs_corrida = set(tabla['Invernadero'].astype(str))
    camas_estado = camas_estado[camas_estado['Invernadero'].astype(str).isin(invs_corrida)]

    registros = []
    for cid, inv, cama in camas_estado[['CamaInvernaderoID', 'Invernadero', 'Cama']].itertuples(index=False):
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


def _cumplimiento_mezcla(m, tabla, p):
    """Revision de RF-15, RF-16 y RF-18 sobre la salida final (cultivo real + asignaciones del modelo)."""
    if not m.get('reglas_mezcla'):
        return [{'Restriccion': 'RF-15/16/17/18', 'Descripcion': 'Mezcla de productos, Matsumoto y lirios',
                 'Cumple': 'NO APLICADA', 'Excepciones': '-', 'Detalle': 'ReglasMezcla = False para esta finca'}]
    fam_de = {k: str(v).strip() for k, v in m['familias_mezcla'].items()}
    familia = lambda prod: fam_de.get(str(prod).strip(), str(prod).strip())  # noqa: E731
    prod_uid = {i: s.get('ClaseProducto') for i, s in m['siembras_dict'].items()}
    occ = defaultdict(list)  # cama -> [(ini, fin, fam, variedad, fecha_siembra, es_modelo)]
    for c, lst in m['occ_fam_inicial'].items():
        occ[c].extend((a, b, fa, v, fs, False) for (a, b, fa, v, fs) in lst)
    for r in tabla.itertuples(index=False):
        occ[r.idCamaInvernadero].append((r.FechaInicioAlistamiento, r.FechaFinOcupacion, familia(prod_uid.get(r.SiembraUID)),
                                           str(r.Variedad), r.FechaSiembra, True))
    pegadas, lirios, matsu = 0, 0, 0
    for h, camas_df in m['camas_por_invernadero'].items():
        ids = camas_df['CamaInvernaderoID'].tolist()
        for k, c in enumerate(ids):
            for (a, b, fa, v, fs, mod) in occ.get(c, ()):
                if not mod:
                    continue
                vecinas = [ids[j] for j in (k - 1, k, k + 1) if 0 <= j < len(ids)]
                if any(a < b2 and a2 < b and fa2 != fa for cv in vecinas for (a2, b2, fa2, *_r) in occ.get(cv, ())):
                    pegadas += 1
                if fa == 'LILY':
                    prev = [(fs2, v2) for (_, _, _, v2, fs2, _m) in occ.get(c, ()) if fs2 < a]
                    if prev and max(prev)[1] == v:
                        lirios += 1
                if fa == 'MATSUMOTO':
                    d = p.matsumoto_camas_separacion
                    lun = pd.Timestamp(fs) - pd.Timedelta(days=pd.Timestamp(fs).weekday())
                    for j in range(max(0, k - d), min(len(ids), k + d + 1)):
                        if any(fa2 == 'MATSUMOTO' and v2 == v and lun - pd.Timedelta(days=7) <= pd.Timestamp(fs2) < lun
                               for (_, _, fa2, v2, fs2, _m) in occ.get(ids[j], ())):
                            matsu += 1
                            break
    fila = lambda r, d, n, det: {'Restriccion': r, 'Descripcion': d, 'Cumple': 'SI' if n == 0 else 'NO',  # noqa: E731
                                 'Excepciones': n, 'Detalle': 'OK' if n == 0 else det}
    return [
        {'Restriccion': 'RF-17', 'Descripcion': 'Un producto no entra a un invernadero reservado por otro producto activo',
         'Cumple': 'EN EL MOTOR', 'Excepciones': 'N/A',
         'Detalle': 'Activo = con siembras programadas en la finca dentro del Ciclo Total mas largo de sus variedades'},
        fila('RF-18', 'Cama vacia entre productos distintos y productos agrupados en el invernadero', pegadas,
             f'{pegadas} camas del modelo junto a (o compartiendo cama con) otro producto al mismo tiempo'),
        fila('RF-15', f'Matsumoto: misma variedad de la semana anterior a mas de {p.matsumoto_camas_separacion} camas',
             matsu, f'{matsu} camas de Matsumoto cerca de la misma variedad de la semana anterior'),
        fila('RF-16', 'Lirio: no repite la variedad de la ultima siembra de la cama', lirios,
             f'{lirios} camas de lirio con la misma variedad que su siembra anterior'),
    ]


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
    lc = _llenado_continuo(m, tabla)
    filas.append({'Restriccion': 'RF-13', 'Descripcion': 'Llenado continuo del invernadero por semana de siembra (sin camas vacias en medio)',
                  'Cumple': 'SI' if lc.empty else 'REVISAR', 'Excepciones': len(lc),
                  'Detalle': 'OK' if lc.empty else '; '.join(f"{k}: {v}" for k, v in lc['Problema'].value_counts().items())
                  + ' (hoja Llenado_Continuo)'})
    invs_usados = {h for h in m['invernaderos'] if any(c in usadas for c in m['camas_por_invernadero'][h]['CamaInvernaderoID'])}
    vf = [(h, hp) for h, hp in m['invernadero_previo_en_frente'].items() if h in invs_usados and hp not in invs_usados]
    filas.append({'Restriccion': 'R9-Frente', 'Descripcion': 'Orden entre invernaderos de un mismo frente',
                  'Cumple': 'SI' if not vf else 'NO', 'Excepciones': len(vf),
                  'Detalle': 'OK' if not vf else f'{len(vf)} invernaderos usados sin el anterior de su frente: {vf}'})
    filas.append({'Restriccion': 'R7/R8', 'Descripcion': 'Racha de producto por cama y ciclos de descanso (RF-06/RF-07)',
                  'Cumple': 'EN EL MOTOR', 'Excepciones': 'N/A',
                  'Detalle': 'Se aplica al elegir camas: ciclos por producto de SM_RTS.ReglasBasicasDetalles '
                             '(variedad sin regla: ERROR en la validacion)'})
    filas.extend(_cumplimiento_mezcla(m, tabla, p))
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
    tabla, ajuste_min = _ajustar_minoritarias(tabla, ins.get('umbral_minoritaria'), m)

    resumen_inv = tabla.groupby('Invernadero').agg(
        n_camas_usadas=('Cama', 'nunique'), plantas_totales=('PlantasAsignadas', 'sum'),
        variedades_distintas=('Variedad', 'nunique')).reset_index()

    largo, pivot = _estado_semanal(ins, m, tabla)
    tabla_excel = tabla.merge(ins['InfoCamas'][['CamaInvernaderoID', 'LargoCama', 'AnchoCama', 'Area']],
                              left_on='idCamaInvernadero', right_on='CamaInvernaderoID', how='left'
                              ).drop(columns=['CamaInvernaderoID'])
    # RF-21: Producto en la salida (la tabla que va a SQL no cambia)
    tabla_excel.insert(tabla_excel.columns.get_loc('Variedad'), 'Producto',
                       tabla_excel['SiembraUID'].map({i: s.get('ClaseProducto') for i, s in m['siembras_dict'].items()}))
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
        'UmbralMinoritaria': ins.get('umbral_minoritaria'),
        'PlantasRetiradasMinoritarias': int(ajuste_min['PlantasRetiradas'].sum()),
        'PlantasAgregadasMayoritaria': int(ajuste_min['PlantasAgregadas'].sum()),
    }
    return {
        'resumen': resumen,
        'tabla_asignacion': tabla,  # la que va a SQL
        # SiembraUID -> SiembraID (el UID no siempre es el DetalleID: hay DetalleID repetidos)
        'siembra_id_por_uid': {i: s.get('SiembraID') for i, s in m['siembras_dict'].items()},
        'Siembras_Real_Programado': _siembras_real_programado(ins, m, tabla),
        'Frente_por_Semana': m['frente_por_semana'],
        'Asignaciones': _ordenar_por_frente(_asignaciones_con_real(ins, tabla_excel), m, ('FechaSiembra',)),
        'Validacion_Capacidad': _ordenar_por_frente(capacidad, m, ('Fecha',)),
        'Alertas_Insuficiencia': alertas,
        'Resumen_Invernadero': _ordenar_por_frente(resumen_inv, m),
        'Resultado_Grupos_DiasLuz': m['resultados_por_grupo'],
        'Estado_Semanal_Camas': _ordenar_por_frente(pivot, m),
        'Estado_Semanal_Largo': _ordenar_por_frente(largo.drop(columns=['idCamaInvernadero', 'SemanaIdx']), m,
                                                    ('AnoSie', 'SemanaSie')),
        'Cumplimiento_Restricciones': cumplimiento,
        'Dias_Entre_Siembras': _ordenar_por_frente(dias, m, ('CicloNuevo_Inicio',)),
        'Llenado_Continuo': _llenado_continuo(m, tabla),
        'Alertas_Reasignacion': alertas_reasig,
        'Ajuste_Minoritarias': _ordenar_por_frente(ajuste_min, m, ('FechaSiembra',)),
    }


def _real_una_vez(df):
    """Una finca-sector corrida en grupos (JARDINES: PERENNES, DIVERSIFICADOS, CRISANTEMOS) trae las
    siembras REAL del sector en cada grupo. En el Excel consolidado quedan una sola vez, con la
    finca-sector sin el grupo."""
    if 'Origen' not in df.columns:
        return df
    es_real = df['Origen'] == 'REAL'
    if not es_real.any():
        return df
    df = df.copy()
    df.loc[es_real, 'FincaSector'] = df.loc[es_real, 'FincaSector'].str.replace(r'\s*\[.*\]$', '', regex=True)
    # Un mismo ID puede venir como entero en un grupo y como decimal en otro (34131 vs 34131.0).
    # Frente y posicion en el zigzag los calcula cada grupo (el sentido de llenado cambia entre perennes y
    # ciclicos): no cuentan para saber si es la misma siembra; queda la del primer grupo.
    cols = [c for c in df.columns if c not in ('Frente', 'OrdenFrente', 'PosicionZigzag')]
    llave = df[cols].apply(lambda s: s.map(lambda v: int(v) if isinstance(v, float) and v.is_integer() else v)).astype(str)
    repetida = es_real & llave.duplicated()
    return df[~repetida].reset_index(drop=True)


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
            hojas[hoja] = _real_una_vez(pd.concat(partes, ignore_index=True))
    with pd.ExcelWriter(ruta, engine='openpyxl') as writer:
        for hoja in HOJAS_EXCEL:
            df = hojas.get(hoja)
            if df is not None and len(df):
                if len(df) > MAX_FILAS_EXCEL:
                    print(f"AVISO: la hoja {hoja} tiene {len(df):,} filas; se exportan las primeras {MAX_FILAS_EXCEL:,}")
                    df = df.head(MAX_FILAS_EXCEL)
                df.to_excel(writer, sheet_name=hoja, index=False)
    return ruta
