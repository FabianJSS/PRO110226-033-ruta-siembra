# PRO110226-033 — Ruta de siembra (Rule Engine + MILP)

Motor de asignación de siembras programadas a camas, por semana y grupo de DiasLuz,
con optimización lineal entera mixta (PuLP). Producto POMPON, horizonte de 24 semanas.

## Estructura

```
notebooks/PRO110226-033_PoC.ipynb   notebook principal
scripts/correr_fincas.py            corre una o varias fincas y junta todo en un Excel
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
   (trusted_connection) a PRODUCCION06 y PRODUCCIONS. En PRODUCCIONS/Siembras el usuario necesita
   permiso **EXECUTE** sobre los procedimientos del esquema `SM_RTS`. El servidor de esos
   procedimientos se cambia en la sección 0 (`SERVIDOR_SM_RTS` / `BASE_SM_RTS`).
3. Ajustar los parámetros de la sección 0 (`FINCA`, `PRODUCTO`, `HORIZONTE_SEMANAS`,
   `TIMELIMIT_POR_GRUPO`, banderas `INCLUIR_R10` / `INCLUIR_R9_FRENTE`).
4. Ejecutar todas las celdas.

   O, para generar solo el Excel sin escribir en `ml_models`:
   ```bash
   python scripts/correr_fincas.py                  # CAMPO VERDE
   python scripts/correr_fincas.py CALAFATE "CAMPO VERDE"
   ```
   El Excel y el notebook ejecutado quedan en `salidas/`.

## Fases del notebook

| Fase | Qué hace |
|---|---|
| 0. Parámetros | Finca, producto, horizonte, servidor de los SP y banderas |
| 1. Extracción | Todos los llamados a las fuentes, en crudo |
| 2. Transformación | Filtros, crosswalk PROYECCIÓN → PRODUCCIÓN, reglas, orillera, horizonte y parámetros por siembra × semana × invernadero |
| 3. Validaciones | Alistamiento (bloquea), cobertura de Ciclo Total / Densidad / Días Luz y orden de invernaderos (avisan) |
| 4. Motor | Cola de prioridad y asignación MILP por frente |
| 5. Resultados | Reasignación por variedad, estado semanal, Excel, escritura en `ml_models`, cumplimiento |

> ⚠️ La sección 5.6 **borra y reescribe** `ml_models.SiembraEjecucionModelo` y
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
