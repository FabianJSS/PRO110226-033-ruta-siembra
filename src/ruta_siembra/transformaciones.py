"""Fase 2 -- Transformacion: de las tablas crudas de SQL a los insumos del motor, por finca-sector.

No consulta ninguna base de datos. Todo lo que se calcula aqui queda en un diccionario `ins`
(insumos de la finca) que despues usan las validaciones, el motor y los resultados.
"""
import re
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd

SECTOR_PROGRAMADAS = 'PROYECCION'  # sector en el que InfoSiembras trae las siembras PROGRAMADA
PARAMETROS_REQUERIDOS = {'Ciclo Total': 'CicloTotal', 'Densidad': 'Densidad'}
PARAMETRO_DIAS_LUZ = {'Dias Luz': 'DiasLuz'}   # RF-14, variedades que requieren luz
FUENTE_DIAS_LUZ_NO_APLICA = 'No aplica (la variedad no requiere luz)'
FUENTE_DIAS_LUZ_NO_CRISANTEMO = 'No aplica (RF-14: solo crisantemos)'
FUENTE_DIAS_LUZ_SINTETICO = 'Sintetico (no esta en la base)'
INVERNADERO_PROYECCION = 'PROYECCION'
FUENTE_PROYECCION = 'Invernadero PROYECCION'

# pa_ConsultaParametroDinamicoModeloRutaSiembra @prmTipoProducto: 1 = ciclicos, 2 = perennes.
TIPO_CICLICO, TIPO_PERENNE = 1, 2
# Los perennes traen el ciclo en semanas con otro nombre; se lleva a 'Ciclo Total' en dias (x7).
PERENNES_SEMANAS_A_DIAS = {'Ciclo Total Semana': 'Ciclo Total'}


def parametros_requeridos(p, dias_luz=True):
    """Parametros dinamicos que se resuelven por variedad x semana x invernadero segun la corrida.
    Dias Luz solo si la finca/grupo agrupa por Dias Luz (RF-14)."""
    if dias_luz:
        return {**PARAMETROS_REQUERIDOS, **PARAMETRO_DIAS_LUZ}
    return dict(PARAMETROS_REQUERIDOS)

# ----------------------------------------------------------------------------------------------
# Utilidades de semanas y camas
# ----------------------------------------------------------------------------------------------
def semana_iso(fecha):
    """Fecha -> AAAASS (semana ISO)."""
    iso = fecha.isocalendar()
    return int(f"{iso[0]}{iso[1]:02d}")


def lunes_de_semana(fecha):
    fecha = pd.Timestamp(fecha).normalize()
    return fecha - pd.Timedelta(days=fecha.weekday())


def _semana_a_fecha(semana):  # AAAASS -> lunes de esa semana ISO
    anio, sem = divmod(int(semana), 100)
    try:
        return date.fromisocalendar(anio, sem, 1)
    except ValueError:  # semana 53 en un anio que solo tiene 52
        return date.fromisocalendar(anio, 52, 1) + timedelta(weeks=sem - 52)


def _distancia_semanas(s1, s2):
    return abs((_semana_a_fecha(s1) - _semana_a_fecha(s2)).days) // 7


def orden_natural(valor):
    valor = str(valor)
    return (0, int(valor), '') if valor.isdigit() else (1, 0, valor)


def parse_cama(nombre_cama):
    """'12A' -> (12, 'A'). Devuelve (None, None) si el nombre no tiene ese formato."""
    m = re.match(r'(\d+)([AB])', str(nombre_cama))
    return (int(m.group(1)), m.group(2)) if m else (None, None)


def indice_zigzag(numero, lado, numero_max=None):
    """Posicion de la cama en el llenado del invernadero. Con numero_max el llenado es descendente
    (de la ultima cama hacia la 1): 90A, 90B, 89A, ..."""
    paso = (numero - 1) if numero_max is None else (numero_max - numero)
    return paso * 2 + (0 if lado == 'A' else 1)


def _sentido_invernaderos(siembras, p, tipo):
    """Invernadero -> 'ASC' (1A hacia arriba) o 'DESC' (ultima cama hacia la 1A), segun el ultimo pase
    de siembras HISTORICO/REAL de ese invernadero. Sin historia suficiente, perennes o
    sentido_llenado='ascendente': 'ASC'."""
    if p.sentido_llenado != 'historico' or tipo != TIPO_CICLICO:
        return {}
    h = siembras[siembras['Origen'].isin(['HISTORICO', 'REAL'])][['Invernadero', 'Cama', 'FechaSiembra']].copy()
    h['n'] = [parse_cama(c)[0] for c in h['Cama']]
    h = h.dropna(subset=['n', 'FechaSiembra'])
    sentido = {}
    for inv, g in h.groupby('Invernadero'):
        g = g.sort_values('FechaSiembra')
        pase = (g['FechaSiembra'].diff().dt.days > 30).cumsum()   # un pase = siembras sin pausas de mas de 30 dias
        for _, gg in reversed(list(g.groupby(pase))):
            if gg['n'].nunique() >= 10 and gg['FechaSiembra'].nunique() > 1:
                corr = gg['n'].astype(float).corr(gg['FechaSiembra'].rank(), method='spearman')
                if pd.notna(corr) and abs(corr) >= 0.3:
                    sentido[str(inv)] = 'DESC' if corr < 0 else 'ASC'
                    break
    return sentido


# ----------------------------------------------------------------------------------------------
# 2.0 Limpieza general (todas las fincas)
# ----------------------------------------------------------------------------------------------
def preparar_fuentes(raw):
    """Normaliza las tablas crudas una sola vez. Devuelve (raw_limpio, avisos)."""
    raw = dict(raw)
    avisos = []

    # Parametros de ciclicos (tipo 1) y perennes (tipo 2) en una sola tabla con columna TipoProducto.
    partes = [raw['ParametrosDinamicos'].assign(TipoProducto=TIPO_CICLICO)]
    if raw.get('ParametrosDinamicosPerennes') is not None and not raw['ParametrosDinamicosPerennes'].empty:
        per = raw['ParametrosDinamicosPerennes'].copy()
        en_semanas = per['ParametroDinamico'].isin(PERENNES_SEMANAS_A_DIAS)
        per.loc[en_semanas, 'Valor'] = pd.to_numeric(per.loc[en_semanas, 'Valor'], errors='coerce') * 7
        per['ParametroDinamico'] = per['ParametroDinamico'].replace(PERENNES_SEMANAS_A_DIAS)
        partes.append(per.assign(TipoProducto=TIPO_PERENNE))
    pdyn = pd.concat(partes, ignore_index=True)
    s_ini = pd.to_numeric(pdyn['SemanaInicial'], errors='coerce')
    s_fin = pd.to_numeric(pdyn['SemanaFinal'], errors='coerce')
    n_malas = int((s_ini.isna() | s_fin.isna()).sum())
    if n_malas:
        avisos.append(f"{n_malas} filas de ParametrosDinamicos con SemanaInicial/SemanaFinal no numerica (se ignoran)")
    pdyn['SemanaInicial'] = s_ini.astype('Int64')
    pdyn['SemanaFinal'] = s_fin.astype('Int64')
    pdyn['Producto'] = pdyn['Producto'].astype(str).str.strip()
    pdyn['Invernadero'] = pdyn['Invernadero'].astype(str).str.strip()
    raw['ParametrosDinamicos'] = pdyn

    sie = raw['InfoSiembras'].copy()
    for col in ('FechaSiembra', 'fechaDescarte'):
        if col in sie.columns:
            sie[col] = pd.to_datetime(sie[col])
    raw['InfoSiembras'] = sie

    # Sector de cada fila del orden de invernaderos (via UbicacionInvernaderoID).
    raw['_sector_por_ubicacion_inv'] = (
        raw['UbicacionInvernadero']
        .merge(raw['Ubicacion'], left_on='idUbicacion', right_on='id', suffixes=('', '_ubic'))
        .set_index('id')['Sector'].to_dict()
    )
    return raw, avisos


# ----------------------------------------------------------------------------------------------
# 2.1 - 2.7 Insumos de una finca-sector
# ----------------------------------------------------------------------------------------------
FUENTE_ORDEN = 'SM_RTS (pa_ConsultaOrdenInvernaderoModeloRutaSiembra)'


def _orden_vigente(df, finca, sector, sector_por_ubicacion_inv):
    # La tabla de orden trae varias fincas/sectores y ordenes activos e inactivos. Se deja solo el
    # sector de la finca, los detalles activos y, si un invernadero quedo en mas de un frente, el
    # del orden activo y el mas reciente.
    if 'Finca' not in df.columns:
        return pd.DataFrame()
    df = df[df['Finca'] == finca].copy()
    if 'UbicacionInvernaderoID' in df.columns:
        df['Sector'] = df['UbicacionInvernaderoID'].map(sector_por_ubicacion_inv)
        df = df[df['Sector'] == sector]
    if df.empty or 'OrdenInvernaderoDetalleEstado' not in df.columns:
        return df
    df = df[df['OrdenInvernaderoDetalleEstado'].astype(bool)]
    prioridad = [c for c in ('OrdenInvernaderoEstado', 'OrdenInvernaderoFechaRegistro') if c in df.columns]
    if prioridad:
        df = df.sort_values(prioridad, ascending=False, kind='stable')
    return df.assign(_inv=df['Invernadero'].astype(str)).drop_duplicates('_inv').drop(columns='_inv')


def _orden_con_agregados(orden, raw, finca_cfg, ins):
    """PROVISIONAL: invernaderos que la finca pidio agregar al orden mientras se valida el cargue en SM_RTS.
    finca_cfg['OrdenProvisional'] = [{'Invernadero': '20', 'Frente': 'C', 'DespuesDe': '135'}]. Si el
    invernadero ya esta activo en el orden cargado, no se toca (el cargue ya quedo)."""
    agregados = finca_cfg.get('OrdenProvisional') or []
    if not agregados or orden.empty:
        return orden
    orden = orden.copy()
    for a in agregados:
        inv, frente, despues = str(a['Invernadero']), a['Frente'], str(a['DespuesDe'])
        if inv in set(orden['Invernadero'].astype(str)):
            continue
        en_frente = orden['AgrupacionInvernadero'] == frente
        ref = orden[en_frente & (orden['Invernadero'].astype(str) == despues)]
        if ref.empty:
            ins['avisos'].append(f"OrdenProvisional: {despues} no esta en el frente {frente}; no se agrega {inv}")
            continue
        pos = ref['Orden'].iloc[0]
        orden.loc[en_frente & (orden['Orden'] > pos), 'Orden'] += 1
        nueva = ref.iloc[[0]].copy()
        nueva['Invernadero'], nueva['Orden'] = type(ref['Invernadero'].iloc[0])(inv), pos + 1
        if 'OrdenInvernaderoDetalleID' in nueva.columns:
            nueva['OrdenInvernaderoDetalleID'] = None
        orden = pd.concat([orden, nueva], ignore_index=True)
        ins['provisionales'].append(f"Orden de invernaderos: se agrega el invernadero {inv} al frente {frente} "
                                    f"despues del {despues} (en validacion del cargue en SM_RTS)")
    return orden


def _crosswalk(siembras, tipo_programa_variedad):
    """PROYECCION -> PRODUCCION: las PROGRAMADA traen el ID de proyeccion; los parametros estan en
    el ID de produccion de la misma variedad."""
    ids_proy = siembras.loc[siembras['Origen'] == 'PROGRAMADA', 'idTipoProgramaVariedad'].dropna().unique()
    tpv = tipo_programa_variedad
    variedades = tpv.loc[tpv['id'].isin(ids_proy), 'idVariedad'].unique()
    tpv = tpv[tpv['idVariedad'].isin(variedades)]
    proy = tpv[tpv['tipoPrograma'] == 'PROYECCION'][['id', 'idVariedad']].rename(columns={'id': 'idTipoProgramaVariedad'})
    prod = tpv[tpv['tipoPrograma'] == 'PRODUCCION'][['idVariedad', 'id', 'densidad', 'nombreUnico', 'ClaseProducto']].rename(
        columns={'id': 'idTipoProgramaVariedadProduccion'})
    return proy.merge(prod, on='idVariedad', how='left')


def _reglas_basicas(crosswalk, camas, p, tipo=TIPO_CICLICO, zonas=None, reglas_tabla=None, ciclos_tabla=None):
    """Compatibilidad por variedad (ID de produccion).

    Ciclos consecutivos y de descanso (RF-06/RF-07): siempre de `ciclos_tabla` (SM_RTS.ReglasBasicasDetalles,
    id variedad -> regla). Un ciclo en 0 = sin limite; una variedad sin regla queda con TieneReglaCiclos
    False y la validacion da ERROR (no hay valor por defecto).
    Sin `zonas` ni `reglas_tabla`: luz y tipo de invernadero sinteticos (PLACEHOLDER) -- ver supuestos.
    Con `zonas`: cada producto solo puede ir a los invernaderos de zonas[producto] (tabla
    SM_RTS.ProductoInvernaderoDetalle o, en fincas 'Provisional', donde ya se ha sembrado); no se exige
    tipo de invernadero (la zona ya lo implica).
    Con `reglas_tabla` (id variedad -> {'Luz', 'CiclosConsecutivos', 'CiclosDescanso'} de
    SM_RTS.ReglasBasicasDetalles): luz y ciclos por variedad; un ciclo en 0 = sin restriccion."""
    reglas = (crosswalk[['idTipoProgramaVariedadProduccion', 'nombreUnico', 'ClaseProducto']]
              .dropna(subset=['idTipoProgramaVariedadProduccion', 'nombreUnico'])
              .drop_duplicates('idTipoProgramaVariedadProduccion')
              .rename(columns={'idTipoProgramaVariedadProduccion': 'idTipoProgramaVariedad'}).copy())
    reglas['idTipoProgramaVariedad'] = reglas['idTipoProgramaVariedad'].astype(int)
    con_zonas = zonas is not None
    reglas['TipoInvernadero'] = None if con_zonas else p.tipo_invernadero_requerido
    tipos_cama = tuple(camas['TipoCama'].dropna().unique())  # cualquier tipo de cama de la finca
    reglas['TipoCama'] = [tipos_cama] * len(reglas)
    reglas['Invernaderos'] = [zonas.get(prod) if con_zonas else None for prod in reglas['ClaseProducto']]
    no_orillera = {v.upper() for v in p.variedades_no_orillera}
    reglas['NoOrillera'] = reglas['nombreUnico'].str.upper().isin(no_orillera).astype(int)
    if reglas_tabla is not None:
        fila = [reglas_tabla.get(v, {}) for v in reglas['idTipoProgramaVariedad']]
        reglas['Luz'] = [int(bool(f.get('Luz', False))) for f in fila]
        reglas['ReglaSMRTS'] = [bool(f) for f in fila]
        # RF-05 esc. 7: solo camas del tipo que pide la regla ('Todas' = cualquiera). Una cama marcada
        # 'Todas' en InfoCamas sirve para cualquier requerimiento.
        reglas['TipoCama'] = [tipos_cama if f.get('TipoCama', 'Todas') == 'Todas' else (f['TipoCama'], 'Todas')
                              for f in fila]
    elif con_zonas:  # finca 'Provisional' sin zonas cargadas
        reglas['Luz'] = 0
    else:
        reglas['Luz'] = 1 if tipo == TIPO_CICLICO else 0                 # PLACEHOLDER: perennes sin luz
    ciclos_tabla = ciclos_tabla or {}
    fila = [ciclos_tabla.get(v) for v in reglas['idTipoProgramaVariedad']]
    reglas['TieneReglaCiclos'] = [f is not None for f in fila]
    reglas['CiclosConsecutivos'] = [f['CiclosConsecutivos'] if f and f.get('CiclosConsecutivos') else None for f in fila]
    reglas['CiclosDescanso'] = [f['CiclosDescanso'] if f and f.get('CiclosConsecutivos') else None for f in fila]
    return reglas.reset_index(drop=True)


TIPOS_CAMA = pd.Series({1: 'Todas', 2: 'Contenida', 3: 'Semicontenida', 4: 'Suelo', 5: 'Hidroponica'})


def _zonas_por_tabla(raw, finca, sector, camas):
    """Producto -> invernaderos (texto) de SM_RTS.ProductoInvernaderoDetalle para la finca-sector (RF-17)."""
    pid = raw.get('ProductoInvernaderoDetalle')
    if pid is None or pid.empty:
        return {}
    pid = pid[pid['Estado'].astype(bool)]
    ui = raw['UbicacionInvernadero'].set_index('id')
    ubi = raw['Ubicacion'].set_index('id')
    id_ubic = pid['UbicacionInvernaderoID'].map(ui['idUbicacion'])
    pid = pid[(id_ubic.map(ubi['Finca']) == finca) & (id_ubic.map(ubi['Sector']) == sector)]  # solo esta finca-sector
    nombre = camas.drop_duplicates('InvernaderoID').set_index('InvernaderoID')['Invernadero'].astype(str)
    inv = pid['UbicacionInvernaderoID'].map(ui['idInvernadero']).map(nombre)
    prod = pid['TipoProgramaVariedadID'].map(
        raw['TipoProgramaVariedad'].drop_duplicates('id').set_index('id')['ClaseProducto']).astype(str).str.strip()
    t = pd.DataFrame({'Producto': prod, 'Invernadero': inv}).dropna()
    return {p_: frozenset(g) for p_, g in t.groupby('Producto')['Invernadero']}


def _reglas_por_variedad(raw):
    """id variedad (PRODUCCION) -> Luz y ciclos de SM_RTS.ReglasBasicasDetalles (Ciclo de los catalogos)."""
    rbd = raw.get('ReglasBasicasDetalles')
    if rbd is None or rbd.empty:
        return {}
    rbd = rbd[rbd['estado'].astype(bool)]
    cons = raw['CiclosConsecutivos'].set_index('id')['Ciclo']
    desc = raw['CiclosDescanso'].set_index('id')['Ciclo']
    tipo_cama = raw['TipoCama'].set_index('id')['nombre'] if raw.get('TipoCama') is not None else TIPOS_CAMA
    return {int(r.TipoProgramaVariedadID): {'Luz': bool(r.Luz),
                                           'TipoCama': str(tipo_cama.get(r.TipoCamaID, 'Todas')).strip(),
                                           'CiclosConsecutivos': int(cons.get(r.CiclosConsecutivosID, 0) or 0),
                                           'CiclosDescanso': int(desc.get(r.CiclosDescansoID, 0) or 0)}
            for r in rbd.itertuples(index=False)}


def _zonas_por_historia(siembras):
    """Producto -> invernaderos (texto) donde tiene siembras HISTORICO/REAL. PROVISIONAL: reemplaza
    la asignacion de productos a invernaderos (RF-17) mientras no este cargada."""
    h = siembras[siembras['Origen'].isin(['HISTORICO', 'REAL'])]
    return {prod: frozenset(g.astype(str)) for prod, g in h.groupby('ClaseProducto')['Invernadero']}


def _orden_provisional(siembras, camas, finca):
    """Orden de invernaderos PROVISIONAL (finca sin orden cargado): un solo frente, por rotacion --
    primero los invernaderos sembrados hace mas tiempo; al final los que no tienen siembras."""
    h = siembras[siembras['Origen'].isin(['HISTORICO', 'REAL'])]
    ultima = h.groupby(h['Invernadero'].astype(str))['FechaSiembra'].max().to_dict()
    invs = list(pd.unique(camas['Invernadero']))
    invs.sort(key=lambda i: (ultima.get(str(i)) is None, ultima.get(str(i), pd.Timestamp.max), orden_natural(i)))
    return pd.DataFrame({'Finca': finca, 'Invernadero': invs, 'AgrupacionInvernadero': 'PROVISIONAL',
                         'Orden': range(1, len(invs) + 1), 'OrdenInvernaderoDetalleEstado': True,
                         'OrdenInvernaderoEstado': True})


def _marcar_orillera(camas):
    """Orillera = primera y ultima cama de cada lado de cada invernadero (min/max reales por lado,
    porque los invernaderos tipo muela no empiezan en la cama 1 ni terminan igual en A y B)."""
    partes = camas['Cama'].apply(parse_cama)
    camas['NumeroCama'] = [p[0] for p in partes]
    camas['Lado'] = [p[1] for p in partes]
    validas = camas['NumeroCama'].notna()
    bordes = (camas[validas].groupby(['Invernadero', 'Lado'])['NumeroCama'].agg(['min', 'max'])
              .rename(columns={'min': 'NumeroMinCamaLado', 'max': 'NumeroMaxCamaLado'}).reset_index())
    camas = camas.merge(bordes, on=['Invernadero', 'Lado'], how='left')
    camas['Orillera'] = ((camas['NumeroCama'] == camas['NumeroMinCamaLado']) |
                         (camas['NumeroCama'] == camas['NumeroMaxCamaLado'])).astype(int)
    return camas


def _dias_luz_sintetico(id_prod, p):
    """Dias Luz inventado, fijo por variedad (mismo valor en todas las fincas y corridas). Solo para variedades
    que requieren luz y no tienen el parametro en la base."""
    return int(np.random.default_rng([p.semilla, int(id_prod)]).integers(p.dias_luz_min, p.dias_luz_max + 1))


def _resolver_parametros(combinaciones, pdyn, invernaderos_finca, crosswalk, p, tipo=TIPO_CICLICO,
                         dias_luz=None, usar_proyeccion=None, requiere_dias_luz=None):
    """Ciclo Total, Densidad y Dias Luz para cada variedad x semana x invernadero con orden.

    Todos salen de los parametros dinamicos. Por defecto solo el dato exacto (1.); en perennes, si el invernadero
    no lo tiene, el del invernadero PROYECCION de la finca (6., acuerdo con el usuario); sin el, 'Sin dato' y la siembra no va a ese
    invernadero. Con p.parametros_con_respaldo, jerarquia de respaldos (se usa la
    primera con dato y queda anotada en Fuente...):
    1. Exacto  2. Misma semana, otro invernadero (mediana)  3. Mismo invernadero, otra semana
    4. Otro invernadero, otra semana  5. Invernadero de la finca sin orden (provisional)
    6. Solo perennes: invernadero PROYECCION  7. Solo Densidad: catalogo de variedades.
    """
    rangos = defaultdict(list)  # (id_prod, invernadero, parametro) -> [(s_ini, s_fin, valor)]
    dias_luz = (tipo == TIPO_CICLICO) if dias_luz is None else dias_luz
    usar_proyeccion = (tipo != TIPO_CICLICO) if usar_proyeccion is None else usar_proyeccion
    requeridos = parametros_requeridos(p, dias_luz)
    sel =pdyn[pdyn['ParametroDinamico'].isin(requeridos)]
    for idp, inv, prm, s_ini, s_fin, valor in sel[['idTipoProgramaVariedad', 'Invernadero', 'ParametroDinamico',
                                                    'SemanaInicial', 'SemanaFinal', 'Valor']].itertuples(index=False):
        if pd.isna(idp) or pd.isna(s_ini) or pd.isna(s_fin) or pd.isna(valor):
            continue
        rangos[(int(idp), str(inv), prm)].append((int(s_ini), int(s_fin), float(valor)))

    cat = crosswalk.dropna(subset=['idTipoProgramaVariedadProduccion', 'densidad']).drop_duplicates(
        'idTipoProgramaVariedadProduccion')
    densidad_catalogo = dict(zip(cat['idTipoProgramaVariedadProduccion'].astype(int), cat['densidad']))
    proy_por_prod = defaultdict(list)  # ID de produccion -> IDs de proyeccion de la misma variedad
    for id_proy, id_prod in crosswalk[['idTipoProgramaVariedad', 'idTipoProgramaVariedadProduccion']].dropna().itertuples(index=False):
        proy_por_prod[int(id_prod)].append(int(id_proy))

    def en_semana(rs, semana):
        for s_ini, s_fin, valor in rs:
            if s_ini <= semana <= s_fin:
                return valor
        return None

    def mas_cercano(rs, semana):
        mejor = None
        for s_ini, s_fin, valor in rs:
            dist = 0 if s_ini <= semana <= s_fin else min(_distancia_semanas(semana, s_ini),
                                                          _distancia_semanas(semana, s_fin))
            if mejor is None or dist < mejor[0]:
                mejor = (dist, valor)
        return mejor

    def de_proyeccion(id_prod, semana, prm):
        # Invernadero PROYECCION; ahi los parametros vienen con el ID de proyeccion de la variedad.
        for id_p in proy_por_prod.get(id_prod, []) + [id_prod]:
            rs = rangos.get((id_p, INVERNADERO_PROYECCION, prm), [])
            v = en_semana(rs, semana)
            if v is not None:
                return v, FUENTE_PROYECCION, f'ID {id_p}, misma semana'
            cerca = mas_cercano(rs, semana)
            if cerca:
                return cerca[1], FUENTE_PROYECCION, f'ID {id_p}, a {cerca[0]} semanas'
        return None

    def resolver(id_prod, semana, inv, prm):
        exacto = en_semana(rangos.get((id_prod, inv, prm), []), semana)
        if exacto is not None:
            return exacto, 'Exacto', ''
        if not p.parametros_con_respaldo:
            # Perennes: si este invernadero de produccion no tiene el dato, se toma el de PROYECCION de la finca
            # (acuerdo con el usuario), aunque otros invernaderos si lo tengan. Ciclicos: solo el exacto.
            if tipo != TIPO_CICLICO:
                proy = de_proyeccion(id_prod, semana, prm)
                if proy:
                    return proy
            return None, 'Sin dato', ''
        misma = [v for otro in invernaderos_finca if otro != inv
                 for v in [en_semana(rangos.get((id_prod, otro, prm), []), semana)] if v is not None]
        if misma:
            return float(np.median(misma)), 'Misma semana, otro invernadero', f'mediana de {len(misma)} invernaderos'
        cerca = mas_cercano(rangos.get((id_prod, inv, prm), []), semana)
        if cerca:
            return cerca[1], 'Mismo invernadero, otra semana', f'a {cerca[0]} semanas'
        otros = [(c[0], orden_natural(o), c[1], o) for o in invernaderos_finca
                 for c in [mas_cercano(rangos.get((id_prod, o, prm), []), semana)] if c]
        if otros:
            dist, _, valor, o = min(otros)
            return valor, 'Otro invernadero, otra semana', f'invernadero {o}, a {dist} semanas'
        # 5. Misma variedad en invernaderos de la finca que no estan en el orden (provisional).
        fuera = [o for (i_, o, prm_) in rangos if i_ == id_prod and prm_ == prm
                 and o not in invernaderos_finca and o != INVERNADERO_PROYECCION]
        misma_fuera = [v for o in fuera for v in [en_semana(rangos[(id_prod, o, prm)], semana)] if v is not None]
        if misma_fuera:
            return (float(np.median(misma_fuera)), 'Invernadero de la finca sin orden',
                    f'mediana de {len(misma_fuera)} invernaderos, misma semana')
        cerca_fuera = [c for o in fuera for c in [mas_cercano(rangos[(id_prod, o, prm)], semana)] if c]
        if cerca_fuera:
            dist = min(c[0] for c in cerca_fuera)
            vals = [c[1] for c in cerca_fuera if c[0] == dist]
            return (float(np.median(vals)), 'Invernadero de la finca sin orden',
                    f'mediana de {len(vals)} invernaderos, a {dist} semanas')
        # 6. Sin parametros de produccion: invernadero PROYECCION (perennes, acuerdo con el usuario; y
        #    fincas 'Provisional'). Ahi los parametros vienen con el ID de proyeccion de la variedad.
        if usar_proyeccion:
            proy = de_proyeccion(id_prod, semana, prm)
            if proy:
                return proy
        if prm == 'Densidad' and id_prod in densidad_catalogo:
            return float(densidad_catalogo[id_prod]), 'Catalogo de variedades', 'VW_TipoProgramaVariedad'
        return None, 'Sin dato', ''

    filas = []
    for id_prod, nombre, semana in combinaciones.itertuples(index=False):
        for inv in invernaderos_finca:
            fila = {'idTipoProgramaVariedadProduccion': int(id_prod), 'Variedad': nombre,
                    'SemanaISO': int(semana), 'Invernadero': inv}
            for prm, col in requeridos.items():
                fila[col], fila[f'Fuente{col}'], fila[f'Detalle{col}'] = resolver(int(id_prod), int(semana), inv, prm)
            filas.append(fila)
    cols = (['idTipoProgramaVariedadProduccion', 'Variedad', 'SemanaISO', 'Invernadero'] +
            [f'{x}{c}' for c in requeridos.values() for x in ('', 'Fuente', 'Detalle')])
    res = pd.DataFrame(filas, columns=cols)

    if not dias_luz:  # finca/grupo sin agrupacion por Dias Luz -> un solo grupo
        res['DiasLuz'] = 0.0
        res['FuenteDiasLuz'] = FUENTE_DIAS_LUZ_NO_CRISANTEMO
        res['DetalleDiasLuz'] = ''
        return res
    # RF-14: solo las variedades que requieren luz. Las demas van en un solo grupo (Dias Luz 0).
    req = res['idTipoProgramaVariedadProduccion'].isin(requiere_dias_luz or set())
    res['DiasLuz'] = res['DiasLuz'].astype(float)
    res.loc[~req, 'DiasLuz'] = 0.0
    res.loc[~req, 'FuenteDiasLuz'] = FUENTE_DIAS_LUZ_NO_APLICA
    res.loc[~req, 'DetalleDiasLuz'] = ''
    # Un 0 cargado en una variedad que requiere luz no es un dato valido: se trata como sin dato.
    cero = req & (res['DiasLuz'] == 0)
    res.loc[cero, 'DiasLuz'] = np.nan
    res.loc[cero, 'FuenteDiasLuz'] = 'Sin dato'
    res.loc[cero, 'DetalleDiasLuz'] = 'cargado en 0 en la base'
    # Variedad x semana sin 'Dias Luz' en ningun invernadero: sintetico (excepcion acordada con negocio).
    con_dato = res[req].dropna(subset=['DiasLuz']).groupby(['idTipoProgramaVariedadProduccion', 'SemanaISO']).size()
    llave = list(zip(res['idTipoProgramaVariedadProduccion'], res['SemanaISO']))
    sin = req & pd.Series([k not in con_dato.index for k in llave], index=res.index)
    res.loc[sin, 'DiasLuz'] = [float(_dias_luz_sintetico(i, p)) for i in res.loc[sin, 'idTipoProgramaVariedadProduccion']]
    res.loc[sin, 'FuenteDiasLuz'] = FUENTE_DIAS_LUZ_SINTETICO
    res.loc[sin, 'DetalleDiasLuz'] = f'aleatorio {p.dias_luz_min}-{p.dias_luz_max}, semilla {p.semilla}'
    return res


def _alistamiento_por_producto(alistamiento, productos, tipo, p, provisional=False):
    """Producto -> (dias de alistamiento antes de la siembra, fuente). dias = None si no hay dato.

    Ciclicos: dias_alistamiento_manual (pedido por negocio; la tabla solo se exige vigente).
    Perennes: Semanas de pa_ConsultaAlistamientoModeloRutaSiembra si es distinto de 0; si no,
    alistamiento_semanas_provisional (PLACEHOLDER mientras los usuarios llenan la tabla).
    La tabla trae las semanas en negativo (-5 = 5 semanas antes de la siembra): se usa el valor absoluto.
    """
    vigente = alistamiento[alistamiento['Estado'] == 1]
    semanas_tabla = dict(zip(vigente['Producto'].astype(str).str.strip(),
                             pd.to_numeric(vigente['Semanas'], errors='coerce').abs()))
    res = {}
    for prod in productos:
        if tipo == TIPO_CICLICO:
            res[prod] = (p.dias_alistamiento_manual, 'Manual')
        elif pd.notna(semanas_tabla.get(prod)) and semanas_tabla[prod] > 0:
            res[prod] = (int(semanas_tabla[prod] * 7), 'Tabla Alistamiento')
        elif prod in p.alistamiento_semanas_provisional:
            res[prod] = (int(p.alistamiento_semanas_provisional[prod] * 7), 'Provisional')
        elif provisional:
            res[prod] = (int(p.alistamiento_semanas_perennes_default * 7), 'Provisional')
        else:
            res[prod] = (None, 'Sin dato')
    return res


def preparar_finca(raw, finca_cfg, p):
    """Construye todos los insumos de una finca-sector. No valida: solo transforma y anota avisos."""
    finca, sector = finca_cfg['Finca'], finca_cfg['Sector']
    productos, tipo = p.productos(finca_cfg), p.tipo_producto(finca_cfg)
    provisional = bool(finca_cfg.get('Provisional', False))
    aplica_dias_luz = bool(finca_cfg.get('DiasLuz', tipo == TIPO_CICLICO))   # RF-14: solo crisantemos
    ins = {'Finca': finca, 'Sector': sector, 'FincaSector': p.etiqueta(finca_cfg),
           'Productos': productos, 'TipoProducto': tipo, 'provisional': provisional,
           'aplica_dias_luz': aplica_dias_luz,
           # FrenteSinSaltos=False: el frente puede saltar invernaderos ocupados (fincas con zonas de varios productos)
           'frente_sin_saltos': finca_cfg.get('FrenteSinSaltos', tipo == TIPO_CICLICO and not provisional),
           'camas_semana_por_frente': finca_cfg.get('CamasSemanaPorFrente', {}), 'avisos': [],
           'umbral_minoritaria': finca_cfg.get('UmbralMinoritaria'),   # ajuste despues del motor (resultados)
           'provisionales': []}   # datos temporales usados (salen como AVISO 'PROVISIONAL')

    # 2.1 Filtro de finca-sector y producto. El producto solo filtra las PROGRAMADA: las HISTORICO/REAL
    # de cualquier producto del sector se dejan porque ocupan camas (en perennes, por anios).
    sie = raw['InfoSiembras']
    sie = sie[(sie['Finca'] == finca) &
              ((sie['Origen'] != 'PROGRAMADA') | sie['ClaseProducto'].isin(productos))].copy()
    if 'Sector' in sie.columns:
        # Las siembras PROGRAMADA quedan en el sector PROYECCION de la finca (aun no tienen sector de
        # produccion): se incluyen y se les asigna el sector de la corrida. SectorOrigen guarda el original.
        sector_sie = sie['Sector'].astype(str).str.strip().str.upper()
        es_programada_proy = (sie['Origen'] == 'PROGRAMADA') & (sector_sie == SECTOR_PROGRAMADAS)
        sie = sie[(sie['Sector'] == sector) | es_programada_proy].copy()
        sie['SectorOrigen'] = sie['Sector']
        n_proy = int(es_programada_proy.loc[sie.index].sum())
        sie.loc[es_programada_proy.loc[sie.index], 'Sector'] = sector
        if n_proy:
            ins['avisos'].append(f"{n_proy} siembras PROGRAMADA del sector {SECTOR_PROGRAMADAS} se asignan a {sector}")
    else:
        ins['avisos'].append('InfoSiembras no trae columna Sector: las siembras se filtran solo por Finca')

    camas = raw['InfoCamas']
    camas = camas[(camas['Finca'] == finca) & (camas['InvernaderoVirtual'] == 0) &
                  (camas['Sector'] == sector)].copy()
    camas['Area'] = camas['LargoCama'] * camas['AnchoCama']

    pdyn = raw['ParametrosDinamicos']
    pdyn = pdyn[(pdyn['Finca'] == finca) & pdyn['Producto'].isin(productos) & (pdyn['TipoProducto'] == tipo)].copy()

    ins['alistamiento'] = _alistamiento_por_producto(raw['Alistamiento'], productos, tipo, p, provisional)

    # Orden de invernaderos: solo SM_RTS.pa_ConsultaOrdenInvernaderoModeloRutaSiembra (SERVIDOR_SM_RTS),
    # sin respaldos. Si la finca-sector no tiene orden ahi, la validacion lo reporta como ERROR.
    orden = _orden_vigente(raw['OrdenInvernadero'], finca, sector, raw['_sector_por_ubicacion_inv'])
    fuente_orden = None if orden.empty else FUENTE_ORDEN
    if orden.empty and provisional and not camas.empty:
        hist_sector = sie[sie['Sector'] == sector] if 'Sector' in sie.columns else sie
        orden, fuente_orden = _orden_provisional(hist_sector, camas, finca), 'PROVISIONAL (rotacion por ultima siembra)'
        ins['provisionales'].append(
            f"Orden de invernaderos: no hay orden cargado; se usa un frente provisional con {len(orden)} "
            f"invernaderos por rotacion (primero los sembrados hace mas tiempo)")
    orden = _orden_con_agregados(orden, raw, finca_cfg, ins)
    ins.update(Orden=orden, FuenteOrden=fuente_orden)
    if finca_cfg.get('AlistarMismoDiaDescarte'):
        ins['alistar_mismo_dia_descarte'] = True
        ins['provisionales'].append('Alistamiento: una cama con descarte real se puede alistar desde el mismo '
                                    'dia del descarte (pendiente confirmar con la finca)')

    # 2.2 Crosswalk PROYECCION -> PRODUCCION
    crosswalk = _crosswalk(sie, raw['TipoProgramaVariedad'])
    sie = sie.merge(crosswalk[['idTipoProgramaVariedad', 'idTipoProgramaVariedadProduccion', 'densidad', 'nombreUnico']],
                    on='idTipoProgramaVariedad', how='left')
    # Nombre de variedad tambien para HISTORICO/REAL (el crosswalk solo cubre las PROGRAMADA).
    nombre_por_id = raw['TipoProgramaVariedad'].drop_duplicates('id').set_index('id')['nombreUnico']
    sie['nombreUnico'] = sie['nombreUnico'].fillna(sie['idTipoProgramaVariedad'].map(nombre_por_id))

    # 2.3 Reglas basicas por variedad y 2.4 orillera
    zonas, reglas_tabla = None, None
    if finca_cfg.get('ReglasSMRTS'):
        # Zonas (SM_RTS.ProductoInvernaderoDetalle) y luz / ciclos (SM_RTS.ReglasBasicasDetalles).
        zonas = _zonas_por_tabla(raw, finca, sector, camas)
        hist_sector = sie[sie['Sector'] == sector] if 'Sector' in sie.columns else sie
        historia = _zonas_por_historia(hist_sector)
        con_prog = set(sie.loc[sie['Origen'] == 'PROGRAMADA', 'ClaseProducto'].astype(str).str.strip())
        sin_tabla = sorted(x for x in productos if x not in zonas and x in con_prog)
        for x in sin_tabla:
            if x in historia:
                zonas[x] = historia[x]
        if sin_tabla:
            ins['provisionales'].append(
                f"Producto-invernadero: {sin_tabla} no estan en SM_RTS.ProductoInvernaderoDetalle; se usan los "
                f"invernaderos donde ya se han sembrado: "
                + '; '.join(f"{x} -> {sorted(zonas.get(x, []), key=orden_natural)}" for x in sin_tabla))
        reglas_tabla = _reglas_por_variedad(raw)
        ins['avisos'].append('Reglas desde SM_RTS: zonas por producto (ProductoInvernaderoDetalle), luz y ciclos '
                             'consecutivos / descanso por variedad (ReglasBasicasDetalles). No se aplican TipoInvernadero '
                             'ni TipoCama de la tabla (no coinciden con las camas de las zonas, en validacion)')
    elif provisional:
        hist_sector = sie[sie['Sector'] == sector] if 'Sector' in sie.columns else sie
        zonas = _zonas_por_historia(hist_sector)
        sin_zona = [x for x in productos if x not in zonas]
        ins['provisionales'].append(
            'Zonas por producto: sin asignacion de productos a invernaderos cargada; cada producto solo va a '
            'invernaderos donde ya se ha sembrado' + (f". Sin historia (cualquier invernadero): {sin_zona}" if sin_zona else ''))
        ins['provisionales'].append('Reglas basicas: no se exige tipo de invernadero ni luz (sin zonas cargadas)')
    # RF-06/RF-07: ciclos consecutivos y de descanso del administrador de reglas basicas (0 = sin limite).
    reglas = _reglas_basicas(crosswalk, camas, p, tipo, zonas, reglas_tabla, ciclos_tabla=_reglas_por_variedad(raw))
    ins['avisos'].append('Ciclos consecutivos / de descanso por variedad desde SM_RTS.ReglasBasicasDetalles')
    if reglas_tabla is not None and 'ReglaSMRTS' in reglas.columns and not reglas['ReglaSMRTS'].all():
        sin = sorted(reglas.loc[~reglas['ReglaSMRTS'], 'nombreUnico'].astype(str))
        ins['avisos'].append(f"{len(sin)} variedades sin regla en ReglasBasicasDetalles (sin luz ni ciclos): {sin[:15]}")
    camas = _marcar_orillera(camas)

    # Sentido de llenado de cada invernadero, segun sus siembras reales
    ins['sentido_invernadero'] = _sentido_invernaderos(sie, p, tipo)
    desc = sorted((i for i, v in ins['sentido_invernadero'].items() if v == 'DESC'), key=orden_natural)
    if desc:
        ins['avisos'].append(f"{len(desc)} invernaderos se llenan de la ultima cama hacia la 1A, como en sus "
                             f"siembras reales: {desc}")

    # 2.5 Horizonte: de la semana actual a la ultima siembra PROGRAMADA de la finca
    inicio = lunes_de_semana(p.hoy())
    prog = sie[sie['Origen'] == 'PROGRAMADA']
    vencidas = prog[prog['FechaSiembra'] < inicio]
    siembras_h = prog[prog['FechaSiembra'] >= inicio].copy()
    if siembras_h.empty:
        semanas, fin = 0, inicio
    else:
        semanas = (siembras_h['FechaSiembra'].max() - inicio).days // 7 + 1
        fin = inicio + pd.Timedelta(weeks=semanas)
    siembras_h['SemanaISO'] = siembras_h['FechaSiembra'].apply(semana_iso)
    if not vencidas.empty:
        ins['avisos'].append(f"{len(vencidas)} siembras PROGRAMADA de semanas anteriores a la actual no entran "
                             f"(la mas antigua: {vencidas['FechaSiembra'].min().date()})")

    # 2.6 Parametros por variedad x semana x invernadero con orden
    invs_camas = set(camas['Invernadero'].astype(str))
    invs_orden = set(orden['Invernadero'].astype(str)) if not orden.empty else set()
    invernaderos_finca = sorted(invs_camas & invs_orden, key=orden_natural)
    combinaciones = (siembras_h[['idTipoProgramaVariedadProduccion', 'nombreUnico', 'SemanaISO']]
                     .dropna(subset=['idTipoProgramaVariedadProduccion']).drop_duplicates())
    # RF-14: requieren Dias Luz las variedades con Luz en SM_RTS.ReglasBasicasDetalles.
    requiere_dias_luz = {v for v, r in _reglas_por_variedad(raw).items() if r.get('Luz')}
    param = _resolver_parametros(combinaciones, pdyn, invernaderos_finca, crosswalk, p, tipo,
                                 dias_luz=aplica_dias_luz, usar_proyeccion=(tipo != TIPO_CICLICO) or provisional,
                                 requiere_dias_luz=requiere_dias_luz)

    # 2.7 Insumos de RF-17 (mezcla de productos): siembras PROGRAMADA de TODOS los productos de la finca
    # (un producto de otro grupo tambien "reserva" su invernadero) y horizonte por producto = Ciclo Total
    # mas largo de sus variedades (si no hay parametro: la duracion mas larga en la historia de la finca).
    ins['reglas_mezcla'] = bool(finca_cfg.get('ReglasMezcla', p.reglas_mezcla))
    todas = raw['InfoSiembras']
    todas = todas[todas['Finca'] == finca]
    prog_finca = todas[(todas['Origen'] == 'PROGRAMADA') & (todas['FechaSiembra'] >= inicio)]
    ins['programadas_finca'] = pd.DataFrame({'ClaseProducto': prog_finca['ClaseProducto'].astype(str).str.strip(),
                                             'FechaSiembra': prog_finca['FechaSiembra']})
    pd_all = raw['ParametrosDinamicos']
    ct = pd_all[(pd_all['Finca'] == finca) & (pd_all['ParametroDinamico'] == 'Ciclo Total')]
    horizonte = pd.to_numeric(ct['Valor'], errors='coerce').groupby(ct['Producto']).max().dropna().to_dict()
    hist = todas[todas['Origen'].isin(['HISTORICO', 'REAL'])].dropna(subset=['fechaDescarte'])
    dur = (hist['fechaDescarte'] - hist['FechaSiembra']).dt.days
    dur_hist = dur[dur > 0].groupby(hist['ClaseProducto'].astype(str).str.strip()).quantile(0.9).to_dict()
    perennes = set(ct.loc[ct['TipoProducto'] == TIPO_PERENNE, 'Producto'])
    if tipo == TIPO_PERENNE:
        perennes |= set(productos)
    ins['horizonte_producto'] = {k: int(min(v, p.horizonte_perennes_max_dias) if k in perennes else v)
                                 for k, v in {**dur_hist, **horizonte}.items()}

    ins.update(
        InfoSiembras=sie, InfoCamas=camas, ParametrosDinamicos=pdyn, crosswalk=crosswalk, reglas=reglas,
        Alistamiento=raw['Alistamiento'],
        fecha_inicio_horizonte=inicio, fecha_fin_horizonte=fin, horizonte_semanas=semanas,
        siembras_horizonte=siembras_h, siembras_vencidas=vencidas,
        invernaderos_finca=invernaderos_finca,
        invernaderos_sin_orden=sorted(invs_camas - invs_orden, key=orden_natural),
        invernaderos_orden_sin_camas=sorted(invs_orden - invs_camas, key=orden_natural),
        parametros_resueltos=param,
        param_lookup={(r.idTipoProgramaVariedadProduccion, r.SemanaISO, r.Invernadero): (r.CicloTotal, r.Densidad)
                      for r in param.itertuples(index=False)},
    )
    return ins


def resumen_insumos(ins):
    """Una fila con los numeros principales de la finca (para mostrar en el notebook)."""
    sie = ins['InfoSiembras']
    return {
        'FincaSector': ins['FincaSector'],
        'Siembras (todas)': len(sie),
        'Programadas en horizonte': len(ins['siembras_horizonte']),
        'Programadas vencidas': len(ins['siembras_vencidas']),
        'Inicio horizonte': ins['fecha_inicio_horizonte'].date(),
        'Fin horizonte': ins['fecha_fin_horizonte'].date(),
        'Semanas': ins['horizonte_semanas'],
        'Camas': len(ins['InfoCamas']),
        'Invernaderos en corrida': len(ins['invernaderos_finca']),
        'Fuente orden': ins['FuenteOrden'] or 'SIN ORDEN',
    }


def agregar_ocupacion_modelo(ins, tabla):
    """Suma a los insumos las camas que ya tomo un grupo anterior de la misma finca-sector (RF-11:
    perennes -> diversificados -> crisantemos). Quedan como siembras de Origen 'MODELO': ocupan la cama
    desde el inicio del alistamiento hasta el fin de ocupacion."""
    if tabla is None or len(tabla) == 0:
        return ins
    extra = pd.DataFrame({
        'Origen': 'MODELO', 'Finca': tabla['Finca'].values, 'Sector': tabla['Sector'].values,
        'Invernadero': tabla['Invernadero'].values, 'Cama': tabla['Cama'].values,
        'FechaSiembra': pd.to_datetime(tabla['FechaInicioAlistamiento']).values,
        'fechaDescarte': pd.to_datetime(tabla['FechaFinOcupacion']).values,
        'idTipoProgramaVariedad': tabla['idTipoProgramaVariedadProduccion'].values,
        'idTipoProgramaVariedadProduccion': tabla['idTipoProgramaVariedadProduccion'].values,
        'nombreUnico': tabla['Variedad'].values,
        'ClaseProducto': tabla['ClaseProducto'].values if 'ClaseProducto' in tabla.columns else None,
    })
    ins['InfoSiembras'] = pd.concat([ins['InfoSiembras'], extra], ignore_index=True)
    return ins
