"""Fase 7 -- Tablas de integracion con el programa en SQL:
ml_models.SiembraEjecucionModelo (una fila por siembra) y SiembraEjecucionModeloDetalle (una por cama).

| Columna destino                                | Origen |
|---|---|
| SiembraEjecucionModelo.SemanaEjecucionId       | VW_Semanas.ID de la semana en que se corre el modelo |
| SiembraEjecucionModelo.SemanaId                | VW_Semanas.ID de la semana de la siembra (FechaSiembra) |
| SiembraEjecucionModelo.TipoProgramaVariedadId  | idTipoProgramaVariedadProduccion |
| SiembraEjecucionModelo.SiembraId               | InfoSiembras.SiembraID |
| SiembraEjecucionModeloDetalle.CamaInvernaderoId| idCamaInvernadero |
| SiembraEjecucionModeloDetalle.Plantas          | PlantasAsignadas |
| SiembraEjecucionModeloDetalle.OcupacionMt2     | OcupacionM2 |
| SiembraEjecucionModeloDetalle.OcupacionCama    | PorcentajeOcupacionCama (fraccion) |
"""
import pandas as pd
import sqlalchemy as sa

from .transformaciones import semana_iso


def preparar_salida(resultados, insumos, vw_semanas, hoy):
    """Arma (tabla_modelo, tabla_detalle, problemas) para todas las fincas. No escribe nada."""
    semana_a_id = dict(zip(vw_semanas['Nombre'].astype(str), vw_semanas['ID']))
    semana_ejec = semana_a_id.get(str(semana_iso(pd.Timestamp(hoy))))
    modelos, detalles = [], []
    for fs, r in resultados.items():
        t = r['tabla_asignacion']
        if t.empty:
            continue
        siembra_id = r.get('siembra_id_por_uid')
        if siembra_id is None:
            siembra_id = insumos[fs]['InfoSiembras'].drop_duplicates('DetalleID').set_index('DetalleID')['SiembraID'].to_dict()
        mod = t.groupby('SiembraUID').agg(idTipoProgramaVariedadProduccion=('idTipoProgramaVariedadProduccion', 'first'),
                                          FechaSiembra=('FechaSiembra', 'first')).reset_index()
        mod['FincaSector'] = fs
        mod['SemanaEjecucionId'] = semana_ejec
        mod['SemanaId'] = mod['FechaSiembra'].apply(lambda f: semana_a_id.get(str(semana_iso(f))))
        mod['TipoProgramaVariedadId'] = mod['idTipoProgramaVariedadProduccion'].astype(int)
        mod['SiembraId'] = mod['SiembraUID'].map(siembra_id)
        modelos.append(mod[['FincaSector', 'SiembraUID', 'SemanaEjecucionId', 'SemanaId', 'TipoProgramaVariedadId', 'SiembraId']])
        detalles.append(t[['SiembraUID', 'idCamaInvernadero', 'PlantasAsignadas', 'OcupacionM2', 'PorcentajeOcupacionCama']]
                        .rename(columns={'idCamaInvernadero': 'CamaInvernaderoId', 'PlantasAsignadas': 'Plantas',
                                         'OcupacionM2': 'OcupacionMt2', 'PorcentajeOcupacionCama': 'OcupacionCama'})
                        .assign(FincaSector=fs))
    modelo = pd.concat(modelos, ignore_index=True) if modelos else pd.DataFrame(
        columns=['FincaSector', 'SiembraUID', 'SemanaEjecucionId', 'SemanaId', 'TipoProgramaVariedadId', 'SiembraId'])
    detalle = pd.concat(detalles, ignore_index=True) if detalles else pd.DataFrame(
        columns=['SiembraUID', 'CamaInvernaderoId', 'Plantas', 'OcupacionMt2', 'OcupacionCama', 'FincaSector'])

    problemas = []
    if semana_ejec is None:
        problemas.append('La semana de ejecucion (hoy) no esta en VW_Semanas')
    if modelo['SemanaId'].isna().any():
        problemas.append(f"{int(modelo['SemanaId'].isna().sum())} siembras sin SemanaId en VW_Semanas")
    if modelo['SiembraId'].isna().any():
        problemas.append(f"{int(modelo['SiembraId'].isna().sum())} siembras sin SiembraID en InfoSiembras")
    return modelo, detalle, problemas


def escribir_salida(engine, modelo, detalle):
    """Reemplaza TODO el contenido de las dos tablas en una sola transaccion (si algo falla, no queda
    nada a medias). Devuelve (filas_antes, filas_despues) por tabla."""
    with engine.begin() as conn:
        antes = (conn.execute(sa.text("SELECT COUNT(*) FROM ml_models.SiembraEjecucionModelo")).scalar(),
                 conn.execute(sa.text("SELECT COUNT(*) FROM ml_models.SiembraEjecucionModeloDetalle")).scalar())
        conn.execute(sa.text("DELETE FROM ml_models.SiembraEjecucionModeloDetalle"))
        conn.execute(sa.text("DELETE FROM ml_models.SiembraEjecucionModelo"))

        nuevo_id = {}
        insert_modelo = sa.text("""
            INSERT INTO ml_models.SiembraEjecucionModelo (SemanaEjecucionId, SemanaId, TipoProgramaVariedadId, SiembraId)
            OUTPUT INSERTED.Id VALUES (:sem_ejec, :sem, :tipo, :siembra)""")
        for r in modelo.itertuples(index=False):
            nuevo_id[(r.FincaSector, r.SiembraUID)] = conn.execute(insert_modelo, {
                'sem_ejec': int(r.SemanaEjecucionId), 'sem': int(r.SemanaId),
                'tipo': int(r.TipoProgramaVariedadId), 'siembra': int(r.SiembraId)}).scalar()

        filas = [{'modelo_id': int(nuevo_id[(r.FincaSector, r.SiembraUID)]), 'cama': int(r.CamaInvernaderoId),
                  'plantas': int(r.Plantas), 'm2': float(r.OcupacionMt2), 'ocup': float(r.OcupacionCama)}
                 for r in detalle.itertuples(index=False)]
        if filas:
            conn.execute(sa.text("""
                INSERT INTO ml_models.SiembraEjecucionModeloDetalle
                    (SiembraEjecucionModeloId, CamaInvernaderoId, Plantas, OcupacionMt2, OcupacionCama)
                VALUES (:modelo_id, :cama, :plantas, :m2, :ocup)"""), filas)
    return {'SiembraEjecucionModelo': (antes[0], len(nuevo_id)), 'SiembraEjecucionModeloDetalle': (antes[1], len(filas))}
