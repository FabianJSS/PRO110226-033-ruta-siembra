"""Parametros de una corrida del motor de ruta de siembra.

El notebook crea un objeto `Parametros` en su primera celda y se lo pasa a todas las fases.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class Parametros:
    # Fincas a correr. Cada una se identifica por Finca + Sector (ej. CALAFATE - PRODUCCION CICLICOS).
    # Llaves opcionales por finca:
    #   'CamasSemanaPorFrente' = {'A': 155, 'B': 85} (reparto semanal aproximado de camas por frente;
    #       si no se da, se reparte en proporcion al area de cada frente).
    #   'TipoProducto' = 1 ciclicos (por defecto) o 2 perennes (@prmTipoProducto de los parametros dinamicos).
    #   'Productos' = lista de ClaseProducto de las siembras PROGRAMADA a ubicar (por defecto [producto]).
    fincas: list = field(default_factory=list)
    producto: str = 'POMPON'

    # Alistamiento provisional de perennes, en semanas, mientras se llena
    # pa_ConsultaAlistamientoModeloRutaSiembra. PLACEHOLDER.
    alistamiento_semanas_provisional: dict = field(default_factory=lambda: {
        'ALSTROEMERIA': 5, 'ALSTROEMERIA CHARMELIA': 5, 'ROSE': 7, 'SPRAY ROSE': 7})

    # Horizonte: arranca el lunes de la semana de `fecha_corte` (None = hoy) y llega hasta la ultima
    # siembra PROGRAMADA de cada finca. Las PROGRAMADA de semanas anteriores no entran (se reportan).
    fecha_corte: Optional[date] = None

    # Rango de AnioSemana que se le pide a pa_ConsultaSiembrasRegistradas (historico + programado).
    anio_semana_inicial: str = '202401'
    anio_semana_final: str = '202712'

    # Motor
    timelimit_por_grupo: int = 5           # segundos maximos del solver por invernadero x grupo DiasLuz
    dias_alistamiento_manual: int = 4      # reemplaza Alistamiento.Semanas (pedido por negocio)
    frente_sin_saltos: bool = True         # el frente no salta un invernadero con cultivo anterior
    porc_min_camas_libres_para_abrir: float = 0.25
    orden_lookback: int = 0                # posiciones que el frente puede regresar (0 = nunca)

    # Dias Luz: de donde sale el valor por variedad.
    #   'sintetico'  -> aleatorio entre dias_luz_min y dias_luz_max, fijo por variedad (semilla). PLACEHOLDER.
    #   'parametros' -> parametro dinamico 'Dias Luz' de pa_ConsultaParametroDinamicoModeloRutaSiembra.
    fuente_dias_luz: str = 'sintetico'
    semilla: int = 42
    dias_luz_min: int = 15
    dias_luz_max: int = 19

    # Reglas basicas sinteticas (PLACEHOLDER hasta tener fuente real)
    ciclos_consecutivos: int = 3
    ciclos_descanso: int = 2
    variedades_no_orillera: tuple = ('SOLEADO',)
    tipo_invernadero_requerido: str = 'ALTO'

    # Banderas informativas (se reportan en el informe de cumplimiento)
    incluir_r10: bool = False

    def etiqueta(self, finca_cfg):
        return f"{finca_cfg['Finca']} - {finca_cfg['Sector']}"

    def productos(self, finca_cfg):
        return list(finca_cfg.get('Productos') or [self.producto])

    def tipo_producto(self, finca_cfg):
        return int(finca_cfg.get('TipoProducto', 1))

    def hoy(self):
        return self.fecha_corte or date.today()
