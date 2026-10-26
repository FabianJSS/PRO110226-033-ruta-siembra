# PRO110226-033 — Ruta de siembra (Rule Engine + MILP)

Motor de asignación de siembras programadas a camas, por semana y grupo de DiasLuz,
con optimización lineal entera mixta (PuLP). Producto POMPON, horizonte de 24 semanas.

## Estructura

```
notebooks/PRO110226-033_PoC.ipynb   notebook principal
salidas/                            Excel de cada corrida (no se versiona)
requirements.txt                    librerías de Python
```

## Cómo correrlo

1. Crear entorno e instalar dependencias:
   ```bash
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   pip install -r requirements.txt
   ```
2. Necesita **ODBC Driver 17 for SQL Server** y acceso con autenticación de Windows
   (trusted_connection) a PRODUCCION06, PRUEBASF2 y PRODUCCIONS.
3. Ajustar los parámetros de la primera celda (`FINCA`, `PRODUCTO`, `HORIZONTE_SEMANAS`,
   `TIMELIMIT_POR_GRUPO`, banderas `INCLUIR_R10` / `INCLUIR_R9_FRENTE`).
4. Ejecutar todas las celdas.

> ⚠️ La Sección 15 **borra y reescribe** `ml_models.SiembraEjecucionModelo` y
> `SiembraEjecucionModeloDetalle`. Revisar antes de correr todo el notebook.

## Supuestos pendientes de validar con negocio

- `RequiereLuz` asumido = True para todas las variedades.
- `CiclosConsecutivos` / `CiclosDescanso` = 3 / 2 (placeholder).
- Ciclo Total de EINSTEIN copiado de BALSAS (placeholder).
- Orillera y DiasLuz sintéticos (ver tabla de supuestos en el notebook).

## Versionamiento

- Las salidas de las celdas se limpian solas antes de cada commit (`nbstripout`),
  así los cambios muestran solo código.
- No guardar copias tipo `v3 - copia`: hacer commit con un mensaje que diga qué cambió.
- Para una prueba grande, crear una rama: `git checkout -b prueba-campo-verde`.
- Ver `CHANGELOG.md` para el historial.
