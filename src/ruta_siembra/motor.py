"""Fase 4 -- Motor: asigna las siembras PROGRAMADA a camas, semana a semana, en el orden de cada frente.

Logica (igual a la v2 del notebook):
- Cola de prioridad: RF-10 (menor volumen primero, ciclo mas largo en empates) y RF-14 (grupos de
  Dias Luz, de mayor a menor).
- Pre-filtro de pares (siembra, cama): compatibilidad R3/R4/R5 y disponibilidad real R6 contra el
  cultivo HISTORICO/REAL.
- Frente de siembra en orden: cada frente recorre su lista de invernaderos; el MILP (PuLP) solo
  reparte camas DENTRO de cada invernadero, con reparto fraccionario de cama (f entre 0 y 1).
- R7/R8 (ciclos consecutivos / descanso) en vivo; R9 zigzag de camas.
"""
import bisect
import time
from collections import defaultdict
from datetime import timedelta

import pandas as pd
import pulp

from .transformaciones import indice_zigzag


def _calendario_inicial(info_siembras):
    """(Invernadero, Cama) -> [(inicio, fin)] del cultivo HISTORICO/REAL. La llave es el nombre de la
    cama como texto (idCamaInvernadero y CamaInvernaderoID son espacios de IDs distintos)."""
    calendario = {}
    ocupadas = info_siembras[info_siembras['Origen'].isin(['HISTORICO', 'REAL', 'MODELO'])]
    for inv, cama, f_siembra, f_desc in ocupadas[['Invernadero', 'Cama', 'FechaSiembra', 'fechaDescarte']].itertuples(index=False):
        fin = f_desc if pd.notna(f_desc) else f_siembra + timedelta(days=90)
        calendario.setdefault((str(inv), str(cama)), []).append((f_siembra, fin))
    return calendario


def _cola_priorizada(ins):
    sh = ins['siembras_horizonte']
    param = ins['parametros_resueltos']
    ciclo_ref = (param.dropna(subset=['CicloTotal', 'Densidad'])
                 .groupby(['idTipoProgramaVariedadProduccion', 'SemanaISO'])['CicloTotal'].median().to_dict())
    cola = sh.dropna(subset=['idTipoProgramaVariedadProduccion']).copy()
    cola['idTipoProgramaVariedadProduccion'] = cola['idTipoProgramaVariedadProduccion'].astype(int)
    cola['ciclo_total_referencia'] = [ciclo_ref.get((i, int(s))) for i, s in
                                      zip(cola['idTipoProgramaVariedadProduccion'], cola['SemanaISO'])]
    cola = cola.dropna(subset=['ciclo_total_referencia'])  # (las validaciones ya garantizan que no falte)

    # RF-10: menor a mayor volumen, luego ciclo mas largo primero en empates.
    cola = cola.sort_values(['numeroPlantasReales', 'ciclo_total_referencia'], ascending=[True, False]).reset_index(drop=True)

    # SiembraUID = DetalleID (una orden programada puede tener varias lineas de detalle).
    if cola['DetalleID'].is_unique:
        cola['SiembraUID'] = cola['DetalleID']
    else:
        print("AVISO: DetalleID no es unico -- SiembraUID = ProgramacionSiembraID + contador.")
        cola['SiembraUID'] = (cola['ProgramacionSiembraID'].astype(str) + '_' +
                              cola.groupby('ProgramacionSiembraID').cumcount().astype(str))

    # RF-14: grupos de Dias Luz (parametro dinamico), de mayor a menor; dentro del grupo se conserva el orden RF-10.
    dl_ref = (param.dropna(subset=['DiasLuz'])
              .groupby(['idTipoProgramaVariedadProduccion', 'SemanaISO'])['DiasLuz'].median().round().to_dict())
    cola['DiasLuz'] = [dl_ref.get((i, int(s))) for i, s in
                       zip(cola['idTipoProgramaVariedadProduccion'], cola['SemanaISO'])]
    cola = cola.dropna(subset=['DiasLuz'])
    cola['DiasLuz'] = cola['DiasLuz'].astype(int)
    cola = cola.sort_values('DiasLuz', ascending=False, kind='stable').reset_index(drop=True)
    return cola

def ejecutar_motor(ins, p, verbose=True):
    """Corre el motor para una finca-sector. Devuelve un diccionario con los resultados crudos."""
    def log(msg):
        if verbose:
            print(f"[{ins['FincaSector']}] {msg}")

    InfoSiembras = ins['InfoSiembras'].copy()
    InfoCamas = ins['InfoCamas']
    reglas = ins['reglas']
    param_lookup = ins['param_lookup']
    fecha_inicio_horizonte = ins['fecha_inicio_horizonte']
    HORIZONTE_SEMANAS = ins['horizonte_semanas']

    # ------------------------------------------------------------------------------------------
    # 4.1 Cola de prioridad
    # ------------------------------------------------------------------------------------------
    cola_priorizada = _cola_priorizada(ins)
    grupos_dias_luz = cola_priorizada['DiasLuz'].drop_duplicates().tolist()
    siembras_dict = cola_priorizada.set_index('SiembraUID').to_dict('index')
    lista_siembras = list(siembras_dict.keys())
    log(f"{len(lista_siembras)} siembras en cola, {HORIZONTE_SEMANAS} semanas, grupos DiasLuz {grupos_dias_luz}")

    # ------------------------------------------------------------------------------------------
    # 4.2 Universo de camas (solo invernaderos con orden) y pares (siembra, cama) validos
    # ------------------------------------------------------------------------------------------
    W_DEFICIT = InfoCamas['Area'].sum() * 10          # cubrir demanda >> todo lo demas
    W_CAMBIO_VARIEDAD = InfoCamas['Area'].sum() * 0.001  # preferencia suave de bloques por variedad

    InfoCamas_idx = InfoCamas.copy()
    # Sentido de llenado por invernadero: ascendente (1A...) o descendente (ultima cama hacia la 1A).
    sentido = ins.get('sentido_invernadero', {})
    n_max = InfoCamas_idx.groupby('Invernadero')['NumeroCama'].max().to_dict()
    InfoCamas_idx['idx_zigzag'] = [
        indice_zigzag(n, l, n_max[inv] if sentido.get(str(inv)) == 'DESC' else None)
        for inv, n, l in zip(InfoCamas_idx['Invernadero'], InfoCamas_idx['NumeroCama'], InfoCamas_idx['Lado'])]
    InfoCamas_idx = InfoCamas_idx.sort_values(['Invernadero', 'idx_zigzag']).reset_index(drop=True)
    orden_grupo = ins['Orden'].sort_values(['AgrupacionInvernadero', 'Orden'])
    invernaderos_validos = set(orden_grupo['Invernadero'].astype(str)) & set(InfoCamas_idx['Invernadero'].astype(str))
    InfoCamas_idx = InfoCamas_idx[InfoCamas_idx['Invernadero'].astype(str).isin(invernaderos_validos)]

    dias_alist_por_producto = {prod: d for prod, (d, _) in ins['alistamiento'].items() if d is not None}
    calendario_camas = _calendario_inicial(InfoSiembras)
    mismo_dia = ins.get('alistar_mismo_dia_descarte', getattr(p, 'alistar_mismo_dia_descarte', False))
    dia_libre = timedelta(days=0 if mismo_dia else 1)
    fecha_libre_desde = {k: max(fin for (_, fin) in v) + dia_libre for k, v in calendario_camas.items()}

    # Racha historica de ciclos consecutivos por cama (punto de partida de R7/R8 en vivo). RF-06/RF-07:
    # los ciclos se cuentan por PRODUCTO vegetal (ClaseProducto), no por variedad.
    InfoSiembras['_rotacion'] = InfoSiembras['ClaseProducto'].astype(str).str.strip()
    hist = InfoSiembras[InfoSiembras['Origen'].isin(['HISTORICO', 'REAL', 'MODELO'])].sort_values('FechaSiembra', ascending=False)
    racha_por_cama = {}
    for (inv, cama_nombre), grupo in hist.groupby(['Invernadero', 'Cama']):
        variedades = grupo['_rotacion'].tolist()
        top, count = variedades[0], 0
        for v in variedades:
            if v != top:
                break
            count += 1
        racha_por_cama[(str(inv), str(cama_nombre))] = (top, count)

    # Compatibilidad por variedad (R3/R4/R5), una vez por variedad.
    camas_compatibles_por_variedad = {}
    for regla in reglas.to_dict('records'):
        mask = ((InfoCamas_idx['TipoCama'].isin(regla['TipoCama'])) &
                ~((regla['Luz'] == 1) & (InfoCamas_idx['Luz'] == 0)) &
                ~((regla['NoOrillera'] == 1) & (InfoCamas_idx['Orillera'] == 1)))
        if regla.get('TipoInvernadero') is not None and pd.notna(regla.get('TipoInvernadero')):
            mask &= InfoCamas_idx['TipoInvernadero'] == regla['TipoInvernadero']
        if isinstance(regla.get('Invernaderos'), (set, frozenset)):   # zona del producto (provisional)
            mask &= InfoCamas_idx['Invernadero'].astype(str).isin(regla['Invernaderos'])
        camas_compatibles_por_variedad[int(regla['idTipoProgramaVariedad'])] = InfoCamas_idx[mask]

    pares_validos, info_par = [], {}
    excluidos_por_ocupacion = excluidos_sin_parametros = 0
    for i in lista_siembras:
        s = siembras_dict[i]
        id_prod, semana = int(s['idTipoProgramaVariedadProduccion']), int(s['SemanaISO'])
        dias_alist = dias_alist_por_producto.get(s.get('ClaseProducto'), p.dias_alistamiento_manual)
        inicio_ocupacion = s['FechaSiembra'] - timedelta(days=dias_alist)
        candidatas = camas_compatibles_por_variedad.get(id_prod)
        if candidatas is None or candidatas.empty:
            continue
        for inv, cama_id, cama_nom, area, idx_zz in zip(candidatas['Invernadero'], candidatas['CamaInvernaderoID'],
                                                        candidatas['Cama'].astype(str), candidatas['Area'],
                                                        candidatas['idx_zigzag']):
            libre_desde = fecha_libre_desde.get((str(inv), cama_nom))  # R6 contra HISTORICO/REAL
            if libre_desde is not None and libre_desde > inicio_ocupacion:
                excluidos_por_ocupacion += 1
                continue
            ciclo_total, densidad = param_lookup.get((id_prod, semana, str(inv)), (None, None))
            if ciclo_total is None or densidad is None or pd.isna(ciclo_total) or pd.isna(densidad):
                excluidos_sin_parametros += 1
                continue
            pares_validos.append((i, cama_id))
            info_par[(i, cama_id)] = {
                'capacidad': densidad * area, 'ciclo_total': ciclo_total, 'densidad': densidad, 'invernadero': inv,
                'idx_zigzag': idx_zz, 'producto': id_prod, 'inicio_ocupacion': inicio_ocupacion,
                'rotacion': str(s.get('ClaseProducto')).strip(),
                'fin_ocupacion': s['FechaSiembra'] + timedelta(days=ciclo_total),
            }
    log(f"pares validos {len(pares_validos)} (excluidos: {excluidos_por_ocupacion} por cama ocupada, "
        f"{excluidos_sin_parametros} sin parametros)")
    if not pares_validos:
        raise RuntimeError(f"{ins['FincaSector']}: ningun par (siembra, cama) valido -- revisar compatibilidad y camas libres.")

    # ------------------------------------------------------------------------------------------
    # 4.3 Estructuras compartidas del loop semana x grupo DiasLuz
    # ------------------------------------------------------------------------------------------
    pares_por_siembra = defaultdict(list)
    for (i, c) in pares_validos:
        pares_por_siembra[i].append(c)

    invernaderos = InfoCamas_idx['Invernadero'].unique().tolist()
    camas_por_invernadero = {h: InfoCamas_idx[InfoCamas_idx['Invernadero'] == h].sort_values('idx_zigzag') for h in invernaderos}
    area_por_invernadero = {h: camas_por_invernadero[h]['Area'].sum() for h in invernaderos}

    cola_priorizada['SemanaIdx'] = cola_priorizada['FechaSiembra'].apply(
        lambda f: min(HORIZONTE_SEMANAS - 1, max(0, (f - fecha_inicio_horizonte).days // 7)))

    ocupaciones_comprometidas_por_cama = defaultdict(list)  # cama_id -> [(ini, fin, producto, fraccion)]
    estado_racha_por_cama = dict(racha_por_cama)
    ciclos_descanso_pendientes = {}  # cama_key -> {'variedad_bloqueada': ..., 'restantes': N}
    # Limites por producto: el mas restrictivo entre sus variedades (menor consecutivo, mayor descanso).
    _r = reglas.assign(_rot=reglas['ClaseProducto'].astype(str).str.strip())
    _cons = pd.to_numeric(_r['CiclosConsecutivos'], errors='coerce')
    ciclos_consecutivos_por_variedad = {k: int(v) for k, v in _cons.groupby(_r['_rot']).min().dropna().items()}
    ciclos_descanso_por_variedad = {k: int(v) for k, v in pd.to_numeric(_r['CiclosDescanso'], errors='coerce')
                                    .groupby(_r['_rot']).max().dropna().items()}

    cama_id_to_key = {cid: (str(inv), str(cama)) for cid, inv, cama in
                      InfoCamas_idx[['CamaInvernaderoID', 'Invernadero', 'Cama']].itertuples(index=False)}
    cama_key_to_id = {v: k for k, v in cama_id_to_key.items()}
    cama_nombre_por_id = dict(zip(InfoCamas_idx['CamaInvernaderoID'], InfoCamas_idx['Cama']))

    # R9: las camas con historico real cuentan como ya usadas (si no, cada invernadero arranca vacio).
    camas_alguna_vez_usadas = {cama_key_to_id[k] for k in calendario_camas if k in cama_key_to_id}

    # Invernadero anterior de cada uno dentro de su frente (para el informe R9-Frente).
    inv_str_to_native = {str(h): h for h in invernaderos}
    invernadero_previo_en_frente = {}
    for _, g in orden_grupo.groupby('AgrupacionInvernadero'):
        invs = [str(x) for x in g.sort_values('Orden')['Invernadero'] if str(x) in inv_str_to_native]
        for pos in range(1, len(invs)):
            invernadero_previo_en_frente[inv_str_to_native[invs[pos]]] = inv_str_to_native[invs[pos - 1]]

    variedad_por_cama = {}  # cama_id -> ultima variedad asignada

    def _fraccion_disponible(c, ini, fin):
        ocupado = sum(frac for (ini_c, fin_c, _, frac) in ocupaciones_comprometidas_por_cama.get(c, [])
                      if ini < fin_c and ini_c < fin)
        return max(0.0, 1.0 - ocupado)

    # Frentes: cada frente recorre su propio orden; las siembras de la semana se reparten entre
    # frentes segun el cupo de camas de la finca (parametros) o, si no hay, segun el area.
    orden_activo = orden_grupo
    if 'OrdenInvernaderoDetalleEstado' in orden_activo.columns:
        orden_activo = orden_activo[orden_activo['OrdenInvernaderoDetalleEstado'] == True]  # noqa: E712
    frentes = {}
    for f, g in orden_activo.groupby('AgrupacionInvernadero'):
        lista = [inv_str_to_native[str(x)] for x in g.sort_values('Orden')['Invernadero'] if str(x) in inv_str_to_native]
        if lista:
            frentes[f] = lista
    area_frente = {f: sum(area_por_invernadero[h] for h in lista) for f, lista in frentes.items()}
    cupo = {str(k): v for k, v in ins['camas_semana_por_frente'].items()}
    if cupo and {str(f) for f in frentes} <= set(cupo):
        peso_frente = {f: cupo[str(f)] / sum(cupo[str(g)] for g in frentes) for f in frentes}
        log(f"reparto semanal por frente (parametros): { {f: cupo[str(f)] for f in frentes} } camas aprox.")
    else:
        peso_frente = {f: a / sum(area_frente.values()) for f, a in area_frente.items()}

    # Perennes: las camas se liberan por descarte de cultivos de varios anios, no por ciclos. El frente
    # recorre el orden buscando camas libres, sin la regla de no saltar ni el minimo de camas libres.
    sin_saltos = p.frente_sin_saltos and ins.get('frente_sin_saltos', ins.get('TipoProducto', 1) == 1)

    camas_key_por_inv = {h:[cama_id_to_key[c] for c in camas_por_invernadero[h]['CamaInvernaderoID']] for h in invernaderos}

    def _fraccion_libre_cultivo_anterior(h, fecha):
        claves = camas_key_por_inv[h]
        libres = sum(1 for k in claves if fecha_libre_desde.get(k) is None or fecha_libre_desde[k] <= fecha)
        return libres / len(claves) if claves else 0.0

    def _con_cultivo_anterior(h, fecha):
        return any(fecha_libre_desde.get(k) is not None and fecha_libre_desde[k] > fecha for k in camas_key_por_inv[h])

    cama_a_inv = {c: h for h in invernaderos for c in camas_por_invernadero[h]['CamaInvernaderoID'].tolist()}
    pares_por_siembra_inv = {}
    for i, camas_i in pares_por_siembra.items():
        d = defaultdict(list)
        for c in camas_i:
            d[cama_a_inv[c]].append(c)
        pares_por_siembra_inv[i] = d

    # ------------------------------------------------------------------------------------------
    # RF-15 a RF-18: mezcla de productos dentro de un invernadero
    # ------------------------------------------------------------------------------------------
    mezcla = ins.get('reglas_mezcla', getattr(p, 'reglas_mezcla', False))
    familias = getattr(p, 'familias_mezcla', {}) or {}
    sep_matsumoto = getattr(p, 'matsumoto_camas_separacion', 4)
    camas_ids_por_inv = {h: camas_por_invernadero[h]['CamaInvernaderoID'].tolist() for h in invernaderos}

    def _fam(prod):
        prod = str(prod).strip()
        return familias.get(prod, prod)

    # Ocupacion de cada cama con su producto: cama_id -> [(inicio, fin, familia, variedad, fecha_siembra)]
    occ_fam_por_cama = defaultdict(list)
    fechas_prog_fam, horizonte_fam = defaultdict(list), {}
    if mezcla:
        occ = InfoSiembras[InfoSiembras['Origen'].isin(['HISTORICO', 'REAL', 'MODELO'])]
        for inv, cama, f_s0, f_d, prod, var in occ[['Invernadero', 'Cama', 'FechaSiembra', 'fechaDescarte',
                                                     '_rotacion', 'nombreUnico']].itertuples(index=False):
            c = cama_key_to_id.get((str(inv), str(cama)))
            if c is None:
                continue
            fin = f_d if pd.notna(f_d) else f_s0 + timedelta(days=90)
            occ_fam_por_cama[c].append((f_s0, fin, _fam(prod), str(var), f_s0))
        prog_finca = ins.get('programadas_finca')
        if prog_finca is not None:
            for prod, f in prog_finca[['ClaseProducto', 'FechaSiembra']].itertuples(index=False):
                fechas_prog_fam[_fam(prod)].append(pd.Timestamp(f))
        for k in fechas_prog_fam:
            fechas_prog_fam[k].sort()
    occ_fam_inicial = {c: list(v) for c, v in occ_fam_por_cama.items()}  # sin lo del modelo (informe)
    if mezcla:
        for prod, dias in ins.get('horizonte_producto', {}).items():
            horizonte_fam[_fam(prod)] = max(horizonte_fam.get(_fam(prod), 0), dias)

    def _activo(fam, fecha):
        """RF-17: el producto tiene siembras programadas en la finca dentro de su horizonte."""
        dias = horizonte_fam.get(fam, getattr(p, 'horizonte_producto_default_dias', 120))
        lst = fechas_prog_fam.get(fam, [])
        k = bisect.bisect_left(lst, fecha)
        return k < len(lst) and lst[k] <= fecha + timedelta(days=dias)

    def _camas_permitidas_mezcla(h, i, fecha_semana):
        """RF-17/RF-18 para la siembra i en el invernadero h. Devuelve (familia, ya_presente, camas
        permitidas o None si no hay otro producto, camas de separacion)."""
        q = _fam(siembras_dict[i].get('ClaseProducto'))
        camas_h = camas_ids_por_inv[h]
        info0 = info_par[(i, pares_por_siembra_inv[i][h][0])]
        ini, fin = info0['inicio_ocupacion'], info0['fin_ocupacion']
        fams_cama = [{fa for (a, b, fa, _, _) in occ_fam_por_cama.get(c, ()) if a < fin and ini < b} for c in camas_h]
        otras = set().union(*fams_cama) - {q} if fams_cama else set()
        presente = any(q in x for x in fams_cama)
        if not otras:
            return q, presente, None, set()
        if not presente and any(_activo(o, fecha_semana) for o in otras):
            return q, presente, set(), set()  # RF-17: el invernadero sigue reservado para otro producto
        n = len(camas_h)
        ocup_otra = [bool(x - {q}) for x in fams_cama]

        def libre(k):  # RF-18: ni la cama ni sus vecinas tienen otro producto
            return not ocup_otra[k] and not (k > 0 and ocup_otra[k - 1]) and not (k < n - 1 and ocup_otra[k + 1])
        segmentos, cur = [], []
        for k in range(n):
            if ocup_otra[k]:
                if cur:
                    segmentos.append(cur)
                cur = []
            else:
                cur.append(k)
        if cur:
            segmentos.append(cur)
        if presente:   # el producto sigue en su propio bloque
            elegidos = [sg for sg in segmentos if any(q in fams_cama[k] for k in sg)]
        else:          # producto nuevo: un solo bloque, el mas grande
            elegidos = [max(segmentos, key=lambda sg: sum(libre(k) for k in sg))] if segmentos else []
        permitidas = {camas_h[k] for sg in elegidos for k in sg if libre(k)}
        separacion = {camas_h[k] for k in range(n) if not ocup_otra[k] and not libre(k)}
        return q, presente, permitidas, separacion

    def _veto_variedad(h, c, k_pos, q, var, ini, pos_matsumoto):
        """RF-16 (lirio no repite variedad en la cama) y RF-15 (Matsumoto a mas de N camas de la misma
        variedad sembrada la semana anterior en el invernadero)."""
        if q == 'LILY':
            previas = [(f_s0, v) for (_, _, fa, v, f_s0) in occ_fam_por_cama.get(c, ()) if f_s0 < ini]
            if previas and max(previas)[1] == var:
                return True
        if q == 'MATSUMOTO' and pos_matsumoto:
            return any(abs(k_pos - kp) <= sep_matsumoto for kp in pos_matsumoto)
        return False

    # Punto de partida de cada frente: borde delantero de lo sembrado en las ultimas 2 semanas reales.
    h_real = InfoSiembras[(InfoSiembras['Origen'] != 'PROGRAMADA') &
                          (InfoSiembras['FechaSiembra'] < pd.Timestamp(fecha_inicio_horizonte))]
    invs_recientes = set()
    if not h_real.empty:
        corte = h_real['FechaSiembra'].max() - pd.Timedelta(days=13)
        invs_recientes = {inv_str_to_native[x] for x in h_real.loc[h_real['FechaSiembra'] >= corte, 'Invernadero'].astype(str).unique()
                          if x in inv_str_to_native}
    puntero = {}
    for f, lista in frentes.items():
        n = len(lista)
        recientes = sorted(k for k, h in enumerate(lista) if h in invs_recientes)
        if len(recientes) > 1:
            puntero[f] = max(recientes, key=lambda q0: min((q - q0) % n for q in recientes if q != q0))
        else:
            puntero[f] = recientes[0] if recientes else 0
        log(f"frente {f} ({n} invernaderos, {peso_frente[f]:.0%}): arranca en invernadero {lista[puntero[f]]}")

    asignaciones_finales, deficits_finales, resultados_por_grupo, frente_por_semana = [], {}, [], []

    # ------------------------------------------------------------------------------------------
    # 4.4 MILP de un invernadero para las siembras pendientes de un grupo DiasLuz
    # ------------------------------------------------------------------------------------------
    def _resolver_en_invernadero(w, grupo_idx, dias_luz_grupo, h, siembras_pend, pendiente):
        pares_slice, cota_por_par = [], {}
        fecha_semana = pd.Timestamp(fecha_inicio_horizonte) + timedelta(weeks=w)
        fam_de, perm_de, nuevas_fams, separacion, pos_mats = {}, {}, set(), set(), {}
        if mezcla:
            pos_h = {c: k for k, c in enumerate(camas_ids_por_inv[h])}
            for i in siembras_pend:
                if not pares_por_siembra_inv.get(i, {}).get(h):
                    continue
                q, presente, perm, separ = _camas_permitidas_mezcla(h, i, fecha_semana)
                fam_de[i], perm_de[i] = q, perm
                separacion |= separ
                if not presente:
                    nuevas_fams.add(q)
                var = str(siembras_dict[i]['nombreUnico'])
                if q == 'MATSUMOTO' and var not in pos_mats:
                    desde = fecha_semana - timedelta(days=7)
                    pos_mats[var] = [pos_h[c] for c in camas_ids_por_inv[h] for (_, _, fa, v, f_s0)
                                     in occ_fam_por_cama.get(c, ()) if fa == 'MATSUMOTO' and v == var
                                     and desde <= f_s0 < fecha_semana]
        for i in siembras_pend:
            for c in pares_por_siembra_inv.get(i, {}).get(h, []):
                par = (i, c)
                info = info_par[par]
                if mezcla:
                    perm = perm_de.get(i)
                    if perm is not None and c not in perm:  # RF-17 / RF-18
                        continue
                    var = str(siembras_dict[i]['nombreUnico'])
                    if _veto_variedad(h, c, pos_h[c], fam_de[i], var, info['inicio_ocupacion'], pos_mats.get(var)):
                        continue
                producto = info['rotacion']  # R7/R8 por producto
                cama_key = cama_id_to_key[c]
                bloqueo = ciclos_descanso_pendientes.get(cama_key)  # R8 en vivo
                if bloqueo is not None and bloqueo['variedad_bloqueada'] == producto:
                    continue
                top_racha, count_racha = estado_racha_por_cama.get(cama_key, (None, 0))  # R7 en vivo
                limite = ciclos_consecutivos_por_variedad.get(producto)
                if top_racha == producto and limite is not None and count_racha >= limite:
                    continue
                cota = _fraccion_disponible(c, info['inicio_ocupacion'], info['fin_ocupacion'])  # R6
                if cota <= 1e-6:
                    continue
                pares_slice.append(par)
                cota_por_par[par] = cota
        if not pares_slice:
            return False

        pares_por_siembra_s, pares_por_cama_s = defaultdict(list), defaultdict(list)
        for (i, c) in pares_slice:
            pares_por_siembra_s[i].append(c)
            pares_por_cama_s[c].append(i)
        siembras_s = list(pares_por_siembra_s.keys())
        cota_por_cama_s = {c: min(cota_por_par[(i, c)] for i in ss) for c, ss in pares_por_cama_s.items()}

        prob = pulp.LpProblem(f"RutaSiembra_sem{w}_grupo{grupo_idx}_inv{h}", pulp.LpMinimize)
        f_s = {par: pulp.LpVariable(f"f_{par[0]}_{par[1]}", lowBound=0, upBound=1) for par in pares_slice}
        y_s = {par: pulp.LpVariable(f"y_{par[0]}_{par[1]}", lowBound=0) for par in pares_slice}
        deficit_s = {i: pulp.LpVariable(f"deficit_{i}", lowBound=0) for i in siembras_s}
        camas_h = camas_por_invernadero[h]['CamaInvernaderoID'].tolist()

        pen = []  # preferencia suave: una variedad sigue a la misma variedad en el zigzag
        for pos in range(1, len(camas_h)):
            actual, previa = camas_h[pos], camas_h[pos - 1]
            for i in pares_por_cama_s.get(actual, []):
                v = info_par[(i, actual)]['producto']
                if variedad_por_cama.get(previa) == v:
                    continue
                respaldo = pulp.lpSum(f_s[(j, previa)] for j in pares_por_cama_s.get(previa, [])
                                      if info_par[(j, previa)]['producto'] == v)
                pen.append(f_s[(i, actual)] - respaldo)
        prob += W_DEFICIT * pulp.lpSum(deficit_s.values()) + W_CAMBIO_VARIEDAD * pulp.lpSum(pen)

        for i in siembras_s:  # R1
            prob += pulp.lpSum(y_s[(i, c)] for c in pares_por_siembra_s[i]) + deficit_s[i] == pendiente[i], f"R1_{i}"
        for par in pares_slice:  # R2
            prob += y_s[par] == info_par[par]['capacidad'] * f_s[par], f"R2_{par[0]}_{par[1]}"
        for c, ss in pares_por_cama_s.items():  # R6
            prob += pulp.lpSum(f_s[(i, c)] for i in ss) <= cota_por_cama_s[c], f"R6_{c}"
        for pos in range(1, len(camas_h)):  # R9 zigzag de camas
            actual, previa = camas_h[pos], camas_h[pos - 1]
            ss_actual = pares_por_cama_s.get(actual, [])
            if not ss_actual:
                continue
            uso_actual = pulp.lpSum(f_s[(i, actual)] for i in ss_actual)
            # (una cama que queda vacia por separacion entre productos tampoco corta el zigzag)
            comprometida_previa = 1 if (previa in camas_alguna_vez_usadas or previa in separacion) else 0
            ss_previa = pares_por_cama_s.get(previa, [])
            uso_previa = pulp.lpSum(f_s[(i, previa)] for i in ss_previa) if ss_previa else 0
            prob += uso_actual <= comprometida_previa + uso_previa, f"R9_{pos}"

        # RF-17 / RF-18 dentro del mismo MILP: una cama no se comparte entre productos, dos camas vecinas no
        # tienen productos distintos y entra a lo sumo un producto nuevo al invernadero.
        fams_slice = {fam_de[i] for (i, _) in pares_slice} if mezcla else set()
        if len(fams_slice) > 1:
            u = {}
            for (i, c) in pares_slice:
                llave = (c, fam_de[i])
                if llave not in u:
                    u[llave] = pulp.LpVariable(f"u_{c}_{len(u)}", cat='Binary')
                prob += f_s[(i, c)] <= u[llave]
            por_cama = defaultdict(list)
            for (c, fa), var in u.items():
                por_cama[c].append((fa, var))
            for c, lst in por_cama.items():
                if len(lst) > 1:
                    prob += pulp.lpSum(v for _, v in lst) <= 1
            for pos in range(1, len(camas_h)):
                for fa, va in por_cama.get(camas_h[pos - 1], []):
                    for fb, vb in por_cama.get(camas_h[pos], []):
                        if fa != fb:
                            prob += va + vb <= 1
            nuevas = fams_slice & nuevas_fams
            if len(nuevas) > 1:
                z = {fa: pulp.LpVariable(f"z_{k}", cat='Binary') for k, fa in enumerate(sorted(nuevas))}
                for (c, fa), var in u.items():
                    if fa in z:
                        prob += var <= z[fa]
                prob += pulp.lpSum(z.values()) <= 1

        t0 = time.time()
        prob.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=p.timelimit_por_grupo))
        resultados_por_grupo.append({
            'SemanaIdx': w, 'DiasLuz': dias_luz_grupo, 'Invernadero': h, 'n_siembras': len(siembras_s),
            'n_pares': len(pares_slice), 'estado': pulp.LpStatus[prob.status], 'segundos': round(time.time() - t0, 2),
        })

        asigno = False
        for (i, c), var in f_s.items():
            frac = pulp.value(var)
            if frac is None or frac <= 1e-4:
                continue
            asigno = True
            s, info = siembras_dict[i], info_par[(i, c)]
            plantas = pulp.value(y_s[(i, c)]) or 0
            producto, ini, fin = info['producto'], info['inicio_ocupacion'], info['fin_ocupacion']
            asignaciones_finales.append({
                'SiembraUID': i, 'ProgramacionSiembraID': s['ProgramacionSiembraID'], 'DetalleID': s['DetalleID'],
                'Finca': ins['Finca'], 'Sector': ins['Sector'], 'Invernadero': info['invernadero'],
                'Cama': cama_nombre_por_id[c], 'idCamaInvernadero': c, 'idTipoProgramaVariedadProduccion': producto,
                'Variedad': s['nombreUnico'], 'DiasLuz': dias_luz_grupo, 'SemanaIdx': w,
                'FechaSiembra': s['FechaSiembra'], 'FechaInicioAlistamiento': ini, 'FechaFinOcupacion': fin,
                'PlantasAsignadas': round(plantas), 'CapacidadCama': round(info['capacidad'], 1),
                'PorcentajeOcupacionCama': round(frac, 3), 'OcupacionM2': round(plantas / info['densidad'], 2),
            })
            cama_key = cama_id_to_key[c]
            ocupaciones_comprometidas_por_cama[c].append((ini, fin, producto, frac))
            camas_alguna_vez_usadas.add(c)
            variedad_por_cama[c] = producto
            if mezcla:
                occ_fam_por_cama[c].append((ini, fin, fam_de.get(i) or _fam(s.get('ClaseProducto')),
                                            str(s['nombreUnico']), s['FechaSiembra']))

            producto = info['rotacion']  # R7/R8 por producto
            bloqueo = ciclos_descanso_pendientes.get(cama_key)
            if bloqueo is not None and bloqueo['variedad_bloqueada'] != producto:
                bloqueo['restantes'] -= 1
                if bloqueo['restantes'] <= 0:
                    del ciclos_descanso_pendientes[cama_key]
            top_racha, count_racha = estado_racha_por_cama.get(cama_key, (None, 0))
            nuevo = count_racha + 1 if top_racha == producto else 1
            estado_racha_por_cama[cama_key] = (producto, nuevo)
            limite = ciclos_consecutivos_por_variedad.get(producto)
            if limite is not None and nuevo >= limite and cama_key not in ciclos_descanso_pendientes:
                descanso = ciclos_descanso_por_variedad.get(producto, 0)
                if descanso and descanso > 0:
                    ciclos_descanso_pendientes[cama_key] = {'variedad_bloqueada': producto, 'restantes': int(descanso)}

        for i in siembras_s:
            d = pulp.value(deficit_s[i])
            if d is not None:
                pendiente[i] = d if d > 0.5 else 0.0
        return asigno

    # ------------------------------------------------------------------------------------------
    # 4.5 Loop semana a semana
    # ------------------------------------------------------------------------------------------
    t_inicio = time.time()
    for w in range(HORIZONTE_SEMANAS):
        fecha_semana = pd.Timestamp(fecha_inicio_horizonte) + timedelta(weeks=w)
        grupos_w, pendiente = [], {}
        for grupo_idx, dias_luz_grupo in enumerate(grupos_dias_luz):
            ss = cola_priorizada.loc[(cola_priorizada['DiasLuz'] == dias_luz_grupo) &
                                     (cola_priorizada['SemanaIdx'] == w), 'SiembraUID'].tolist()
            if ss:
                grupos_w.append((grupo_idx, dias_luz_grupo, ss))
                for i in ss:
                    pendiente[i] = float(siembras_dict[i]['numeroPlantasReales'])
        if not grupos_w:
            continue

        # Reparto de ordenes completas entre frentes segun su peso.
        total_w = sum(pendiente.values())
        cargado = {f: 0.0 for f in frentes}
        frente_de = {}
        for i in sorted(pendiente, key=lambda i: -pendiente[i]):
            f = max(frentes, key=lambda f: total_w * peso_frente[f] - cargado[f])
            frente_de[i] = f
            cargado[f] += pendiente[i]
        pasos_usados = {f: [] for f in frentes}

        # Ciclicos: el frente sigue desde donde quedo. Perennes: cada semana se recorre el orden desde el
        # primer invernadero, para que el de mayor prioridad se use apenas se libere (RF-13).
        def _inicio(f):
            return (puntero[f] - p.orden_lookback) if sin_saltos else 0

        def _recorrer_frente(f, permitidas):
            lista, n = frentes[f], len(frentes[f])
            for paso in range(n):
                if all(pendiente[i] <= 0.5 for i in permitidas):
                    return
                h = lista[(_inicio(f) + paso) % n]
                # Abrir el siguiente invernadero solo si tiene suficientes camas libres de cultivo anterior.
                if (sin_saltos and paso > 0 and paso not in pasos_usados[f]
                        and _fraccion_libre_cultivo_anterior(h, fecha_semana) < p.porc_min_camas_libres_para_abrir):
                    return
                asigno_h = False
                for (grupo_idx, dias_luz_grupo, ss) in grupos_w:  # RF-14: mayor DiasLuz primero
                    pend = [i for i in ss if i in permitidas and pendiente[i] > 0.5]
                    if pend and _resolver_en_invernadero(w, grupo_idx, dias_luz_grupo, h, pend, pendiente):
                        asigno_h = True
                if asigno_h and paso not in pasos_usados[f]:
                    pasos_usados[f].append(paso)
                # Sin saltos: si no recibio nada y todavia tiene cultivo anterior, el frente se detiene.
                # El invernadero donde arranca (paso 0) no cuenta: si ya se lleno, el frente sigue al siguiente.
                if (sin_saltos and paso > 0 and not asigno_h and paso not in pasos_usados[f]
                        and _con_cultivo_anterior(h, fecha_semana)):
                    return

        for f in frentes:
            _recorrer_frente(f, {i for i in pendiente if frente_de[i] == f})
        for f in frentes:  # lo que no cupo en su frente pasa a los otros (en su propio orden)
            if any(v > 0.5 for v in pendiente.values()):
                _recorrer_frente(f, set(pendiente))

        resumen_w = []
        for f, lista in frentes.items():
            n = len(lista)
            pu = sorted(pasos_usados[f])
            invs_f = [str(lista[(_inicio(f) + q) % n]) for q in pu]
            saltados = (pu[-1] - pu[0] + 1 - len(pu)) if pu else 0
            if sin_saltos and pu and pu[-1] > p.orden_lookback:
                puntero[f] = (puntero[f] + pu[-1] - p.orden_lookback) % n
            frente_por_semana.append({'SemanaIdx': w, 'Frente': f, 'n_invernaderos': len(invs_f),
                                      'invernaderos_en_orden': ' > '.join(invs_f), 'saltados_sin_cupo': saltados})
            resumen_w.append(f"{f}:{invs_f}" + (f" (saltados {saltados})" if saltados else ""))
        for i, v in pendiente.items():
            deficits_finales[i] = v if v > 0.5 else 0.0
        log(f"semana {w}: {' | '.join(resumen_w)} | deficit {sum(pendiente.values()):,.0f} | {time.time() - t_inicio:.0f}s")

    resultados_por_grupo_df = pd.DataFrame(resultados_por_grupo)
    log(f"{len(asignaciones_finales)} asignaciones, deficit total {sum(deficits_finales.values()):,.0f} plantas, "
        f"solver {resultados_por_grupo_df['segundos'].sum() if len(resultados_por_grupo_df) else 0:.0f}s")

    return {
        'cola_priorizada': cola_priorizada, 'siembras_dict': siembras_dict, 'lista_siembras': lista_siembras,
        'grupos_dias_luz': grupos_dias_luz, 'asignaciones_finales': asignaciones_finales,
        'deficits_finales': deficits_finales, 'resultados_por_grupo': resultados_por_grupo_df,
        'frente_por_semana': pd.DataFrame(frente_por_semana), 'InfoCamas_idx': InfoCamas_idx,
        'invernaderos': invernaderos, 'camas_por_invernadero': camas_por_invernadero,
        'calendario_camas': calendario_camas, 'cama_id_to_key': cama_id_to_key, 'cama_key_to_id': cama_key_to_id,
        'invernadero_previo_en_frente': invernadero_previo_en_frente, 'orden_grupo': orden_grupo,
        'reglas_mezcla': mezcla, 'occ_fam_por_cama': dict(occ_fam_por_cama), 'occ_fam_inicial': occ_fam_inicial,
        'familias_mezcla': familias, 'dia_libre': dia_libre,
    }
