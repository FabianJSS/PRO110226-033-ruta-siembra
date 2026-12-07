"""Prueba del ajuste de variedades minoritarias en la cama (resultados._ajustar_minoritarias).

Acuerdo con negocio (CALAFATE ciclicos y CAMPO VERDE POMPON): si en una cama una variedad queda con 2% o
menos de las plantas, no se siembra ahi y la variedad mayoritaria completa la cama.
    python tests/prueba_minoritarias.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from ruta_siembra import resultados  # noqa: E402

FECHA = pd.Timestamp('2026-12-09')


def fila(uid, cama, variedad, plantas, m2, fecha=FECHA, area=36.0):
    return {'SiembraUID': uid, 'ProgramacionSiembraID': 100 + uid, 'DetalleID': 200 + uid, 'Finca': 'CAMPO VERDE',
            'Sector': 'PRODUCCION', 'Invernadero': '1', 'Cama': cama, 'idCamaInvernadero': {'1A': 1, '1B': 2, '2A': 3}[cama],
            'idTipoProgramaVariedadProduccion': uid, 'Variedad': variedad, 'DiasLuz': 17, 'SemanaIdx': 0,
            'FechaSiembra': fecha, 'FechaInicioAlistamiento': fecha - pd.Timedelta(days=4),
            'FechaFinOcupacion': fecha + pd.Timedelta(days=84), 'PlantasAsignadas': plantas,
            'CapacidadCama': round(area * plantas / m2, 1), 'PorcentajeOcupacionCama': round(m2 / area, 3),
            'OcupacionM2': m2}


def main():
    tabla = pd.DataFrame([
        fila(1, '1A', 'ATHOS', 3948, 35.98),       # cama 1A: ATHOS 99,95% ...
        fila(2, '1A', 'ZOE', 2, 0.02),              # ... ZOE 2 plantas -> se retira, ATHOS completa
        fila(2, '1B', 'ZOE', 3000, 27.0),           # cama 1B: ZOE 75% y VERONICA 25% -> no se toca
        fila(3, '1B', 'VERONICA', 1000, 9.0),
        fila(3, '2A', 'VERONICA', 3900, 35.1),      # cama 2A: VERONICA 97,5% y ALMA 2,5% -> no se toca (> 2%)
        fila(4, '2A', 'ALMA', 100, 0.9),
    ])
    m = {'siembras_dict': {i: {'ClaseProducto': 'POMPON'} for i in range(1, 5)}}

    t, det = resultados._ajustar_minoritarias(tabla, 0.02, m)
    print(det.to_string(index=False))
    assert len(t) == 5 and len(det) == 1
    athos = t[(t['Cama'] == '1A')].iloc[0]
    assert athos['Variedad'] == 'ATHOS' and len(t[t['Cama'] == '1A']) == 1
    assert athos['PlantasAsignadas'] == 3950 and abs(athos['OcupacionM2'] - 36.0) < 0.01, athos
    assert det.iloc[0]['VariedadRetirada'] == 'ZOE' and det.iloc[0]['PlantasRetiradas'] == 2
    assert det.iloc[0]['VariedadQueCompleta'] == 'ATHOS' and det.iloc[0]['PlantasAgregadas'] == 2
    assert t['OcupacionM2'].sum().round(2) == tabla['OcupacionM2'].sum().round(2)   # el area de la cama no cambia

    # Sin umbral (otras fincas): no cambia nada
    t0, det0 = resultados._ajustar_minoritarias(tabla, None, m)
    assert t0.equals(tabla) and det0.empty

    # Productos distintos en la misma cama: no se completa con otro producto
    m2 = {'siembras_dict': {1: {'ClaseProducto': 'POMPON'}, 2: {'ClaseProducto': 'DISBUD'},
                            3: {'ClaseProducto': 'POMPON'}, 4: {'ClaseProducto': 'POMPON'}}}
    t2, det2 = resultados._ajustar_minoritarias(tabla, 0.02, m2)
    assert det2.empty and len(t2) == 6

    # Misma cama en semanas distintas: cada semana se mira por separado
    otra = pd.DataFrame([fila(1, '1A', 'ATHOS', 3948, 35.98),
                         fila(2, '1A', 'ZOE', 2, 0.02, fecha=FECHA + pd.Timedelta(weeks=1))])
    t3, det3 = resultados._ajustar_minoritarias(otra, 0.02, m)
    assert det3.empty and len(t3) == 2
    print('\nPRUEBA OK')


if __name__ == '__main__':
    main()
