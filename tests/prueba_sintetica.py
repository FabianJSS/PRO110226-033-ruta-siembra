"""Prueba del proceso completo con datos inventados (no se conecta a ninguna base).

Sirve para revisar que un cambio en src/ruta_siembra no rompio nada antes de correr con datos reales:
    python tests/prueba_sintetica.py
"""
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from ruta_siembra import Parametros, motor, resultados, salida_sql, transformaciones, validaciones  # noqa: E402

VARIEDADES = [('ALMA', 101, 201), ('SOLEADO', 102, 202), ('BALSAS', 103, 203)]  # nombre, id proyeccion, id produccion
FINCAS = {'CALAFATE': 'PRODUCCION CICLICOS', 'CAMPO VERDE': 'PRODUCCION'}


def generar_raw(hoy):
    lunes = pd.Timestamp(hoy) - pd.Timedelta(days=pd.Timestamp(hoy).weekday())
    camas, orden, ubic_inv, ubic, sie, pdyn = [], [], [], [], [], []
    cid = uid = det = 1
    for f_idx, (finca, sector) in enumerate(FINCAS.items()):
        sectores = [sector] + (['PRODUCCION PERENNES'] if finca == 'CALAFATE' else [])
        for s_idx, sec in enumerate(sectores):
            ubic.append({'id': 10 * f_idx + s_idx, 'nombre': f'{finca}-{sec}', 'Finca': finca, 'Sector': sec})
            for inv in range(1, 5):
                for n in range(1, 11):
                    for lado in 'AB':
                        camas.append({'Finca': finca, 'Sector': sec, 'InvernaderoVirtual': 0, 'Invernadero': inv,
                                      'Cama': f'{n}{lado}', 'LargoCama': 30.0, 'AnchoCama': 1.2, 'TipoCama': 'Suelo',
                                      'TipoInvernadero': 'ALTO', 'Luz': 1, 'CamaInvernaderoID': cid})
                        cid += 1
                ubic_inv.append({'id': uid, 'idUbicacion': 10 * f_idx + s_idx, 'idInvernadero': inv})
                frente = ('A' if inv <= 2 else 'B') if finca == 'CALAFATE' else 'A'
                orden.append({'Finca': finca, 'Invernadero': inv, 'AgrupacionInvernadero': frente, 'Orden': inv,
                              'UbicacionInvernaderoID': uid, 'OrdenInvernaderoDetalleEstado': 1,
                              'OrdenInvernaderoEstado': 1, 'OrdenInvernaderoFechaRegistro': pd.Timestamp('2026-01-01')})
                uid += 1
        for nombre, _, idp in VARIEDADES:
            for inv in range(1, 5):
                for prm, valor in (('Ciclo Total', 84), ('Densidad', 60), ('Dias Luz', 17)):
                    pdyn.append({'Finca': finca, 'Producto': 'POMPON ', 'Invernadero': inv, 'idTipoProgramaVariedad': idp,
                                 'ParametroDinamico': prm, 'SemanaInicial': '202601', 'SemanaFinal': '202752',
                                 'Valor': valor, 'TipoPrograma': 'PRODUCCION'})
        # Historico: invernadero 1 sembrado hace 10 semanas (termina pronto), invernadero 2 hace 2 semanas
        for inv, semanas_atras in ((1, 10), (2, 2)):
            for n in range(1, 11):
                for lado in 'AB':
                    fs = lunes - pd.Timedelta(weeks=semanas_atras)
                    sie.append({'Finca': finca, 'ClaseProducto': 'POMPON', 'Origen': 'HISTORICO', 'idTipoProgramaVariedad': 201,
                                'FechaSiembra': fs, 'fechaDescarte': fs + pd.Timedelta(days=84), 'Invernadero': inv,
                                'Cama': f'{n}{lado}', 'numeroPlantasReales': 2000, 'ProgramacionSiembraID': None,
                                'DetalleID': None, 'SiembraID': None})
        # Programadas: 6 semanas, 3 siembras por semana; y una vencida (semana pasada)
        for w in range(-1, 6):
            for k, (nombre, idproy, _) in enumerate(VARIEDADES):
                sie.append({'Finca': finca, 'ClaseProducto': 'POMPON', 'Origen': 'PROGRAMADA',
                            'idTipoProgramaVariedad': idproy, 'FechaSiembra': lunes + pd.Timedelta(weeks=w, days=2),
                            'fechaDescarte': pd.NaT, 'Invernadero': None, 'Cama': None,
                            'numeroPlantasReales': 3000 + 500 * k, 'ProgramacionSiembraID': 5000 + det,
                            'DetalleID': 9000 + det, 'SiembraID': 7000 + det})
                det += 1
    tpv = []
    for nombre, idproy, idprod in VARIEDADES:
        tpv.append({'id': idproy, 'idVariedad': idproy % 100, 'tipoPrograma': 'PROYECCION', 'nombreUnico': nombre,
                    'ClaseProducto': 'POMPON', 'densidad': 60})
        tpv.append({'id': idprod, 'idVariedad': idproy % 100, 'tipoPrograma': 'PRODUCCION', 'nombreUnico': nombre,
                    'ClaseProducto': 'POMPON', 'densidad': 60})
    semanas, d, i = [], date(2024, 1, 1), 1
    while d < date(2028, 12, 31):
        iso = d.isocalendar()
        semanas.append({'ID': i, 'Nombre': f'{iso[0]}{iso[1]:02d}', 'ANO': iso[0], 'SEMANA': iso[1],
                        'FECHA_INICIAL': d, 'FECHA_FINAL': d + timedelta(days=6)})
        d, i = d + timedelta(weeks=1), i + 1
    df_orden = pd.DataFrame(orden)
    return {
        'InfoSiembras': pd.DataFrame(sie), 'InfoCamas': pd.DataFrame(camas),
        'OrdenInvernadero': df_orden, 'ParametrosDinamicos': pd.DataFrame(pdyn),
        'Alistamiento': pd.DataFrame([{'Producto': 'POMPON', 'Estado': 1, 'Semanas': -1}]),
        'UbicacionInvernadero': pd.DataFrame(ubic_inv), 'Ubicacion': pd.DataFrame(ubic),
        'TipoProgramaVariedad': pd.DataFrame(tpv), 'VW_Semanas': pd.DataFrame(semanas),
    }


def correr(raw, p):
    raw, _ = transformaciones.preparar_fuentes(raw)
    insumos = {p.etiqueta(f): transformaciones.preparar_finca(raw, f, p) for f in p.fincas}
    reporte, errs, vp = validaciones.validar_todas(insumos, p)
    if (reporte['Nivel'] == 'ERROR').any():
        return insumos, reporte, None
    salida = {fs: resultados.armar_resultados(ins, motor.ejecutar_motor(ins, p, verbose=False), p)
              for fs, ins in insumos.items()}
    with tempfile.TemporaryDirectory() as tmp:
        resultados.exportar_excel(Path(tmp) / 'prueba.xlsx', salida, reporte, vp)
        with pd.ExcelFile(Path(tmp) / 'prueba.xlsx') as xls:
            hojas = xls.sheet_names
    modelo, detalle, problemas = salida_sql.preparar_salida(salida, insumos, raw['VW_Semanas'], p.hoy())
    return insumos, reporte, {'salida': salida, 'hojas': hojas, 'modelo': modelo, 'detalle': detalle, 'problemas': problemas}


def probar(fuente_dias_luz, hoy):
    print(f"\n========== fuente_dias_luz = {fuente_dias_luz!r} ==========")
    p = Parametros(fincas=[{'Finca': f, 'Sector': s} for f, s in FINCAS.items()], fecha_corte=hoy,
                   fuente_dias_luz=fuente_dias_luz)
    p.fincas[0]['CamasSemanaPorFrente'] = {'A': 155, 'B': 85}

    # 1) Datos completos: debe correr de punta a punta
    insumos, reporte, r = correr(generar_raw(hoy), p)
    assert r is not None, reporte[reporte['Nivel'] == 'ERROR']
    for fs, ins in insumos.items():
        assert ins['horizonte_semanas'] == 6, (fs, ins['horizonte_semanas'])
        assert len(ins['siembras_horizonte']) == 18 and len(ins['siembras_vencidas']) == 3
        fuente = ins['parametros_resueltos']['FuenteDiasLuz']
        esperado = 'Sintetico (sin fuente real)' if fuente_dias_luz == 'sintetico' else 'Exacto'
        assert (fuente == esperado).all(), fuente.value_counts()
    res = pd.DataFrame([x['resumen'] for x in r['salida'].values()])
    print(res.to_string(index=False))
    assert (res['PlantasAsignadas'] > 0).all()
    assert not r['problemas'], r['problemas']
    assert len(r['modelo']) > 0 and len(r['detalle']) > 0
    for fs, x in r['salida'].items():   # llenado continuo: sin semanas fuera de orden ni camas vacias en medio
        assert x['Llenado_Continuo'].empty, (fs, x['Llenado_Continuo'])
        assert 'Siembras_Real_Programado' in r['hojas']
    print('Hojas:', r['hojas'])

    # 2) Falta un parametro de una variedad en CAMPO VERDE: debe detenerse con ERROR
    faltantes = [('Ciclo Total', 'Sin Ciclo Total')]
    if fuente_dias_luz == 'parametros':
        faltantes.append(('Dias Luz', 'Sin Dias Luz'))
    for prm, validacion in faltantes:
        raw = generar_raw(hoy)
        pd_ = raw['ParametrosDinamicos']
        raw['ParametrosDinamicos'] = pd_[~((pd_['Finca'] == 'CAMPO VERDE') & (pd_['idTipoProgramaVariedad'] == 203) &
                                          (pd_['ParametroDinamico'] == prm))]
        _, reporte, r = correr(raw, p)
        errores = reporte[reporte['Nivel'] == 'ERROR']
        assert r is None and list(errores['Validacion']) == [validacion], errores
        print('\nValidacion detuvo la corrida como se esperaba:')
        print(errores[['FincaSector', 'Validacion', 'Cantidad', 'Detalle']].to_string(index=False))


if __name__ == '__main__':
    hoy = date(2026, 11, 4)
    for fuente in ('sintetico', 'parametros'):
        probar(fuente, hoy)
    print('\nPRUEBA OK')
