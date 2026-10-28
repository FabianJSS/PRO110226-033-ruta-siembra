"""Compara lo que devuelven los procedimientos SM_RTS en PRODUCCIONS vs PRUEBASF2 para una finca."""
import sys
import time

import pandas as pd
import sqlalchemy as sa

pd.set_option("display.width", 220)
FINCA = sys.argv[1] if len(sys.argv) > 1 else "CAMPO VERDE"
D = "ODBC Driver 17 for SQL Server"
SERVIDORES = {"PRODUCCIONS": ("PRODUCCIONS", "Siembras"), "PRUEBASF2": ("PRUEBASF2", "SIEMBRAS")}
SPS = {
    "Siembras": "EXEC [SM_RTS].pa_ConsultaSiembrasRegistradas @AnioSemanaInicial='202401', @AnioSemanaFinal='202712'",
    "Camas": "EXEC [SM_RTS].pa_ConsultaCamasModeloRutaSiembra",
    "Orden": "EXEC [SM_RTS].pa_ConsultaOrdenInvernaderoModeloRutaSiembra",
    "Parametros": "EXEC [SM_RTS].pa_ConsultaParametroDinamicoModeloRutaSiembra",
    "Alistamiento": "EXEC [SM_RTS].pa_ConsultaAlistamientoModeloRutaSiembra",
}


def resumen(nombre, df):
    if "Finca" not in df.columns:
        return {"filas_total": len(df), "filas_finca": "-", "detalle": ""}
    f = df[df["Finca"] == FINCA]
    det = ""
    if nombre == "Siembras":
        f = f[f["ClaseProducto"] == "POMPON"]
        det = f["Origen"].value_counts().to_dict()
    elif nombre == "Camas":
        det = {"invernaderos": f["Invernadero"].nunique(), "sector": f["Sector"].value_counts().to_dict()}
    elif nombre == "Orden":
        det = {"frentes": f.groupby("AgrupacionInvernadero").size().to_dict()} if len(f) else "SIN ORDEN"
    elif nombre == "Parametros":
        f = f[f["Producto"].str.strip() == "POMPON"]
        det = {"semanas": f"{f['SemanaInicial'].min()}-{f['SemanaFinal'].max()}",
               "por_tipo": f["TipoPrograma"].value_counts().to_dict()}
    return {"filas_total": len(df), "filas_finca": len(f), "detalle": det}


filas = []
datos = {}
for srv, (host, base) in SERVIDORES.items():
    e = sa.create_engine(f"mssql+pyodbc://@{host}/{base}?driver={D.replace(' ', '+')}&trusted_connection=yes")
    for nombre, sql in SPS.items():
        t = time.time()
        try:
            df = pd.read_sql(sql, e)
            datos[(srv, nombre)] = df
            filas.append({"Servidor": srv, "Fuente": nombre, "Estado": "OK", "seg": round(time.time() - t, 1),
                          **resumen(nombre, df)})
        except Exception as ex:
            msg = str(ex.__cause__ or ex)
            estado = "SIN PERMISO EXECUTE" if "EXECUTE permission" in msg else msg[:90]
            filas.append({"Servidor": srv, "Fuente": nombre, "Estado": estado})

print(f"Finca: {FINCA}\n")
print(pd.DataFrame(filas).to_string(index=False))

# Si ambos servidores respondieron, comparar las PROGRAMADA de la finca
if ("PRODUCCIONS", "Siembras") in datos and ("PRUEBASF2", "Siembras") in datos:
    def prog(df):
        d = df[(df["Finca"] == FINCA) & (df["ClaseProducto"] == "POMPON") & (df["Origen"] == "PROGRAMADA")]
        return set(d["DetalleID"])
    a, b = prog(datos[("PRODUCCIONS", "Siembras")]), prog(datos[("PRUEBASF2", "Siembras")])
    print(f"\nPROGRAMADA {FINCA}: PRODUCCIONS={len(a)}, PRUEBASF2={len(b)}, en ambos={len(a & b)}, "
          f"solo PRODUCCIONS={len(a - b)}, solo PRUEBASF2={len(b - a)}")
