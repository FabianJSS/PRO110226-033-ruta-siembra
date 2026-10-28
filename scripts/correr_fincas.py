"""Corre el notebook para varias fincas y junta todas las salidas en un solo Excel.

Uso (desde la raiz del repo):
    python scripts/correr_fincas.py                      # CAMPO VERDE (FINCAS_DEFAULT)
    python scripts/correr_fincas.py CALAFATE "CAMPO VERDE"

No modifica el notebook ni escribe en ml_models: la seccion 15 (DELETE + INSERT) se salta, porque
correrla una vez por finca dejaria en la base solo la ultima finca.
"""
import io
import os
import pickle
import re
import sys
import tempfile
import time
from datetime import datetime

import nbformat
import pandas as pd
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTEBOOK = os.path.join(REPO, "notebooks", "PRO110226-033_PoC.ipynb")
SALIDAS = os.path.join(REPO, "salidas")
FINCAS_DEFAULT = ["CAMPO VERDE"]

HOJAS = [
    "Validacion_Parametros", "Frente_por_Semana", "Asignaciones", "Validacion_Capacidad", "Alertas_Insuficiencia", "Resumen_Invernadero",
    "Resultado_Grupos_DiasLuz", "Estado_Semanal_Camas", "Estado_Semanal_Largo",
    "Cumplimiento_Restricciones", "Dias_Entre_Siembras", "Alertas_Reasignacion",
]

# Se ejecuta dentro del kernel al final: agrega Frente / OrdenFrente / PosicionZigzag a cada tabla
# con Invernadero, la ordena por el orden real de llenado y guarda todo en un pickle.
EXTRACCION = r'''
import pickle as _pickle

_orden = OrdenInvernaderoCompleto.assign(_inv=OrdenInvernaderoCompleto['Invernadero'].astype(str))
_orden = _orden.drop_duplicates('_inv').set_index('_inv')
_zig = (InfoCamas_idx.assign(_inv=InfoCamas_idx['Invernadero'].astype(str), _cama=InfoCamas_idx['Cama'].astype(str))
        .drop_duplicates(['_inv', '_cama']).set_index(['_inv', '_cama'])['idx_zigzag'].to_dict())

def _ordenar_por_frente(df, extra_orden=()):
    if df is None or len(df) == 0 or 'Invernadero' not in df.columns:
        return df
    df = df.drop(columns=[c for c in ('idx_zigzag',) if c in df.columns]).copy()
    inv = df['Invernadero'].astype(str)
    df.insert(0, 'Frente', inv.map(_orden['AgrupacionInvernadero']))
    df.insert(1, 'OrdenFrente', inv.map(_orden['Orden']))
    claves = ['Frente', 'OrdenFrente']
    if 'Cama' in df.columns:
        pos = df.columns.get_loc('Cama') + 1
        df.insert(pos, 'PosicionZigzag', [_zig.get((i, str(c))) for i, c in zip(inv, df['Cama'])])
        claves.append('PosicionZigzag')
    claves += [c for c in extra_orden if c in df.columns]
    return df.sort_values(claves, kind='stable', na_position='last').reset_index(drop=True)

_pivot = estado_semanal_pivot_excel.reset_index()
_salida = {
    'Asignaciones': _ordenar_por_frente(tabla_asignacion_excel, ('FechaSiembra',)),
    'Validacion_Capacidad': _ordenar_por_frente(tabla_validacion_capacidad, ('Fecha',)),
    'Alertas_Insuficiencia': tabla_alertas,
    'Resumen_Invernadero': _ordenar_por_frente(resumen_invernadero),
    'Resultado_Grupos_DiasLuz': resultados_por_grupo_df,
    'Estado_Semanal_Camas': _ordenar_por_frente(_pivot),
    'Estado_Semanal_Largo': _ordenar_por_frente(estado_semanal_largo, ('AnoSie', 'SemanaSie')),
    'Cumplimiento_Restricciones': tabla_cumplimiento_restricciones,
    'Dias_Entre_Siembras': _ordenar_por_frente(tabla_dias_entre_siembras, ('CicloNuevo_Inicio',)),
    'Alertas_Reasignacion': tabla_alertas_reasignacion,
    'Validacion_Parametros': validacion_parametros,
    'Frente_por_Semana': frente_por_semana_df.assign(
        invernaderos_en_orden=frente_por_semana_df['invernaderos_en_orden'].apply(
            lambda l: ' > '.join(str(x) for x in l) if isinstance(l, (list, tuple)) else l)
    ).sort_values(['SemanaIdx', 'Frente']),
    '_resumen': {
        'Siembras': len(lista_siembras),
        'FilasAsignacion': len(tabla_asignacion),
        'PlantasAsignadas': int(tabla_asignacion['PlantasAsignadas'].sum()),
        'DeficitPlantas': round(sum(d for d in deficits_finales.values() if d)),
        'AreaSinReasignar_m2': round(tabla_alertas_reasignacion['AreaSinReasignar'].sum(), 1)
                               if not tabla_alertas_reasignacion.empty else 0.0,
        'ViolacionesCapacidad': len(tabla_validacion_capacidad),
        'SiembrasSinIdProduccion': len(siembras_sin_id_produccion),
        'SiembrasSinParametros': len(siembras_sin_parametros),
        'CombinacionesNoExactas': int((validacion_parametros['Parametro'] != 'Dias Luz').sum()),
        'FuenteOrden': FUENTE_ORDEN_INVERNADERO,
        'Invernaderos': InfoCamas_idx['Invernadero'].nunique(),
        'Camas': len(InfoCamas_idx),
        'FilasOrdenFrente': len(OrdenInvernaderoCompleto),
        'INCLUIR_R9_FRENTE': INCLUIR_R9_FRENTE,
    },
}
with open(__RUTA_PICKLE__, 'wb') as _f:
    _pickle.dump(_salida, _f)
print('Extraccion OK')
'''


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def preparar_notebook(finca, dir_tmp, ruta_pickle):
    nb = nbformat.read(io.open(NOTEBOOK, encoding="utf-8"), as_version=4)
    celdas = []
    finca_ok = excel_ok = False
    for cell in nb.cells:
        if cell.cell_type != "code" or not cell.source.strip():
            continue
        src = cell.source
        if src.lstrip().startswith(("with engine_staging.begin() as conn:", "VW_Semanas = pd.read_sql(")):
            continue  # secciones 14-15: preparar y escribir en ml_models (no aplica a esta corrida)
        if re.search(r"^FINCA = .*$", src, flags=re.M):
            src = re.sub(r"^FINCA = .*$", lambda m: f"FINCA = {finca!r}", src, count=1, flags=re.M)
            finca_ok = True
        if "RUTA_EXCEL_SALIDA = (" in src:
            # El Excel por finca va a una carpeta temporal; el combinado se arma al final.
            src, n = re.subn(r'r"[^"]*Documentos\\RutaSiembra"',
                             lambda m: repr(dir_tmp.replace("\\", "/")), src, count=1)
            excel_ok = n == 1
        celdas.append(nbformat.v4.new_code_cell(src))
    if not (finca_ok and excel_ok):
        raise RuntimeError(f"No se pudo parametrizar el notebook (FINCA={finca_ok}, Excel={excel_ok}); "
                           "revisar si cambio la primera celda o la seccion 13.")
    extraccion = EXTRACCION.replace("__RUTA_PICKLE__", repr(ruta_pickle))
    celdas.append(nbformat.v4.new_code_cell(extraccion))
    return nbformat.v4.new_notebook(cells=celdas, metadata=nb.metadata)


def correr_finca(finca, dir_tmp):
    ruta_pickle = os.path.join(dir_tmp, f"{finca.replace(' ', '_')}.pkl")
    nb = preparar_notebook(finca, dir_tmp, ruta_pickle)
    client = NotebookClient(nb, timeout=None, kernel_name="python3",
                            resources={"metadata": {"path": os.path.join(REPO, "notebooks")}})
    log(f"=== {finca}: {len(nb.cells)} celdas ===")
    t0 = time.time()
    ruta_nb = os.path.join(SALIDAS, f"ejecutado_{finca.replace(' ', '_')}.ipynb")
    try:
        with client.setup_kernel():
            for idx, cell in enumerate(nb.cells):
                t = time.time()
                try:
                    client.execute_cell(cell, idx)
                except CellExecutionError as e:
                    primera = cell.source.strip().splitlines()[0][:80]
                    raise RuntimeError(f"{finca}: fallo la celda {idx} ({primera!r})\n{str(e)[-2500:]}") from e
                if time.time() - t > 20:
                    log(f"  celda {idx} tardo {time.time() - t:.0f}s")
    finally:
        # Se guarda aunque falle, para poder leer los mensajes de validacion que lo detuvieron.
        nbformat.write(nb, ruta_nb)
        log(f"Notebook ejecutado (con mensajes de validacion): {ruta_nb}")
    log(f"{finca} terminada en {(time.time() - t0) / 60:.1f} min")
    with open(ruta_pickle, "rb") as f:
        return pickle.load(f)


def main(fincas):
    os.makedirs(SALIDAS, exist_ok=True)
    resultados = {}
    with tempfile.TemporaryDirectory() as dir_tmp:
        for finca in fincas:
            resultados[finca] = correr_finca(finca, dir_tmp)

    resumen = pd.DataFrame([{"Finca": f, **r["_resumen"]} for f, r in resultados.items()])
    ruta = os.path.join(SALIDAS, f"RutaSiembra_{'_'.join(f.replace(' ', '') for f in fincas)}_POMPON_"
                                 f"{datetime.now().strftime('%Y-%m-%d_%H%M')}.xlsx")
    with pd.ExcelWriter(ruta, engine="openpyxl") as writer:
        resumen.to_excel(writer, sheet_name="Resumen_Corrida", index=False)
        for hoja in HOJAS:
            partes = []
            for finca, r in resultados.items():
                df = r.get(hoja)
                if df is not None and len(df):
                    partes.append(df.assign(Finca=finca)[["Finca"] + list(df.columns)])
            if partes:
                pd.concat(partes, ignore_index=True).to_excel(writer, sheet_name=hoja, index=False)
    print(resumen.to_string(index=False))
    log(f"Excel combinado: {ruta}")


if __name__ == "__main__":
    main(sys.argv[1:] or FINCAS_DEFAULT)
