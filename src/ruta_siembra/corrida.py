"""Corre el motor y arma los resultados de todas las fincas, en el orden de la lista de fincas.

Cuando varias entradas comparten Finca + Sector (grupos de productos sobre las mismas camas, RF-11:
perennes -> diversificados -> crisantemos), cada grupo recibe como ocupadas las camas que ya tomaron
los grupos anteriores.
"""
import pandas as pd

from . import motor, resultados, transformaciones


def ejecutar_todas(insumos, p, verbose=True):
    """Devuelve (salidas_motor, salida) con las mismas llaves de `insumos`."""
    salidas_motor, salida = {}, {}
    tomadas = {}  # (Finca, Sector) -> tabla de asignaciones de los grupos ya corridos
    for fs, ins in insumos.items():
        llave = (ins['Finca'], ins['Sector'])
        if llave in tomadas:
            transformaciones.agregar_ocupacion_modelo(ins, tomadas[llave])
            if verbose:
                n = tomadas[llave][['Invernadero', 'Cama']].drop_duplicates().shape[0]
                print(f"[{fs}] respeta {n} camas ya tomadas por grupos anteriores")
        salidas_motor[fs] = motor.ejecutar_motor(ins, p, verbose=verbose)
        salida[fs] = resultados.armar_resultados(ins, salidas_motor[fs], p)
        sd = salidas_motor[fs]['siembras_dict']  # producto de cada siembra (rachas R7/R8 y RF-17/RF-18 del siguiente grupo)
        tabla = salida[fs]['tabla_asignacion']
        tabla = tabla.assign(ClaseProducto=[str(sd.get(u, {}).get('ClaseProducto', '')).strip() for u in tabla['SiembraUID']])
        tomadas[llave] = tabla if llave not in tomadas else pd.concat([tomadas[llave], tabla], ignore_index=True)
    return salidas_motor, salida
