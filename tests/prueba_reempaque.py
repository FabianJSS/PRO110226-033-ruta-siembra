"""Prueba del reempaque (resultados._reasignar_por_bloque) frente al alistamiento.

Caso real de Valmar, invernadero 17, semana 30 de 2027 (perennes, 5 semanas de alistamiento):
las camas 1A, 1B, 2A y 2B tienen cultivo real hasta el 28-jun y el alistamiento empieza el 21-jun,
asi que no se pueden usar. La siembra debe quedar en las camas libres del final (115A, 115B).

Correr con: python tests/prueba_reempaque.py
"""
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from ruta_siembra import resultados  # noqa: E402
from ruta_siembra.transformaciones import indice_zigzag  # noqa: E402

INV = '17'
camas = [(n, l) for n in (1, 2, 115) for l in ('A', 'B')]
camas_df = pd.DataFrame({
    'CamaInvernaderoID': range(1, len(camas) + 1),
    'Cama': [f'{n}{l}' for n, l in camas],
    'idx_zigzag': [indice_zigzag(n, l) for n, l in camas],
    'Area': 30.0,
})
descarte_real = pd.Timestamp('2027-06-28')
calendario = {(INV, f'{n}{l}'): [(pd.Timestamp('2017-09-09'), descarte_real)] for n, l in camas if n < 115}

m = {
    'InfoCamas_idx': camas_df, 'invernaderos': [INV], 'camas_por_invernadero': {INV: camas_df},
    'calendario_camas': calendario, 'cama_id_to_key': {i: (INV, c) for i, c in zip(camas_df.CamaInvernaderoID, camas_df.Cama)},
    'reglas_mezcla': False, 'dia_libre': timedelta(days=0),   # aun alistando el mismo dia del descarte
}
siembra = pd.Timestamp('2027-07-26')
tabla = pd.DataFrame([{
    'SiembraUID': 'S1', 'Invernadero': INV, 'ProgramacionSiembraID': 1, 'DetalleID': 1, 'Finca': 'VALMAR',
    'Sector': 'PRODUCCION', 'Variedad': 'ORANGE', 'idTipoProgramaVariedadProduccion': 1, 'DiasLuz': 0,
    'SemanaIdx': 35, 'FechaSiembra': siembra, 'FechaInicioAlistamiento': siembra - timedelta(weeks=5),
    'FechaFinOcupacion': siembra + timedelta(days=700), 'OcupacionM2': 60.0, 'PlantasAsignadas': 600,
}])

asig, alertas = resultados._reasignar_por_bloque(tabla, m)
usadas = sorted(asig['Cama'].tolist())
print('Camas usadas:', usadas)
assert usadas == ['115A', '115B'], f'se usaron camas con cultivo real durante el alistamiento: {usadas}'
assert alertas.empty

# Si el cultivo real se libera antes de la semana del alistamiento, se llena desde la 1A (frenteado).
m['calendario_camas'] = {k: [(a, pd.Timestamp('2027-06-14'))] for k, v in calendario.items() for (a, _) in v}
asig, _ = resultados._reasignar_por_bloque(tabla, m)
print('Camas usadas (cultivo ya descartado):', asig['Cama'].tolist())
assert asig['Cama'].tolist() == ['1A', '1B']
print('PRUEBA OK')
