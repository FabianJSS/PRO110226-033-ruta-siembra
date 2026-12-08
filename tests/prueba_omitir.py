"""Prueba de validaciones.fincas_a_omitir: una finca-sector con ERROR no corre (ni sus otros grupos); las demas si.
    python tests/prueba_omitir.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from ruta_siembra import validaciones  # noqa: E402


def main():
    insumos = {'CALAFATE - PRODUCCION CICLICOS': {'Finca': 'CALAFATE', 'Sector': 'PRODUCCION CICLICOS'},
               'VALMAR - PRODUCCION': {'Finca': 'VALMAR', 'Sector': 'PRODUCCION'},
               'JARDINES - PRODUCCION [PERENNES]': {'Finca': 'JARDINES', 'Sector': 'PRODUCCION'},
               'JARDINES - PRODUCCION [CRISANTEMOS]': {'Finca': 'JARDINES', 'Sector': 'PRODUCCION'}}
    reporte = pd.DataFrame([('VALMAR - PRODUCCION', 'ERROR'), ('CALAFATE - PRODUCCION CICLICOS', 'AVISO'),
                            ('JARDINES - PRODUCCION [PERENNES]', 'ERROR')], columns=['FincaSector', 'Nivel'])
    omitidas = validaciones.fincas_a_omitir(reporte, insumos)
    assert omitidas == ['VALMAR - PRODUCCION', 'JARDINES - PRODUCCION [PERENNES]',
                        'JARDINES - PRODUCCION [CRISANTEMOS]'], omitidas
    assert validaciones.fincas_a_omitir(reporte[reporte['Nivel'] == 'AVISO'], insumos) == []
    print('PRUEBA OK')


if __name__ == '__main__':
    main()
