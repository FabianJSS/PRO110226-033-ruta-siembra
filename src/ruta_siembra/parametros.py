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
    #   'Grupo' = nombre corto cuando una finca-sector se corre en varios grupos de productos sobre las
    #       mismas camas (ej. PERENNES, DIVERSIFICADOS, CRISANTEMOS). Se corren en el orden de la lista
    #       (RF-11) y cada grupo respeta las camas que ya tomo el anterior.
    #   'DiasLuz' = True/False: agrupar por Dias Luz (RF-14, solo crisantemos). Por defecto True en ciclicos;
    #       los grupos que no son de crisantemos (JARDINES DIVERSIFICADOS) llevan 'DiasLuz': False. Dentro del
    #       grupo, solo las variedades con Luz en SM_RTS.ReglasBasicasDetalles.
    #   'ReglasSMRTS' = True: zonas por producto (SM_RTS.ProductoInvernaderoDetalle) y luz por variedad
    #       (SM_RTS.ReglasBasicasDetalles). Los ciclos consecutivos / descanso salen de esa tabla en todas las fincas.
    #   'FrenteSinSaltos' = False: el frente puede saltar invernaderos con cultivo anterior (por defecto
    #       True en ciclicos). Para fincas cuyos frentes son zonas de varios productos (JARDINES).
    #   'UmbralMinoritaria' = 0.02: despues del motor, una variedad con 2% o menos de las plantas de una cama
    #       (en la misma semana de siembra) no se siembra ahi; ese espacio lo completa la variedad mayoritaria
    #       de la cama (acuerdo con negocio para CALAFATE ciclicos y CAMPO VERDE POMPON). Hoja Ajuste_Minoritarias.
    #   'Provisional' = True mientras la finca no tenga cargados orden de invernaderos, alistamiento o zonas
    #       por producto (los parametros y los ciclos siempre se exigen reales). Cada dato faltante se reemplaza por uno temporal y queda como
    #       AVISO 'PROVISIONAL' en la validacion (ver transformaciones.preparar_finca). Cuando el usuario
    #       cargue todo, se quita la llave y la corrida vuelve a exigir los datos reales.
    fincas: list = field(default_factory=list)
    producto: str = 'POMPON'

    # Alistamiento provisional de perennes, en semanas, mientras se llena
    # pa_ConsultaAlistamientoModeloRutaSiembra. PLACEHOLDER.
    alistamiento_semanas_provisional: dict = field(default_factory=lambda: {
        'ALSTROEMERIA': 5, 'ALSTROEMERIA CHARMELIA': 5, 'ROSE': 7, 'SPRAY ROSE': 7})
    # Perennes sin alistamiento en la tabla ni en el diccionario de arriba (solo fincas 'Provisional').
    alistamiento_semanas_perennes_default: int = 5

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
    alistar_mismo_dia_descarte: bool = False  # True: la cama se puede alistar el mismo dia del descarte real
    # Sentido de llenado de las camas dentro de cada invernadero (ciclicos):
    #   'ascendente' -> siempre 1A, 1B, 2A, 2B, ... frenteado (RF-13 del discovery). Por defecto.
    #   'historico'  -> el mismo de las siembras reales de ese invernadero (1A hacia arriba, o de la ultima
    #                   cama hacia la 1A). Evita chocar con el orden en que se libera el cultivo anterior.
    sentido_llenado: str = 'ascendente'

    # Solo datos reales (desde 2026-12-07, acuerdo con negocio para las 5 fincas-sector):
    #   - Dias Luz (RF-14, solo crisantemos): variedades que requieren luz (Luz en ReglasBasicasDetalles). Parametro
    #     dinamico 'Dias Luz'; si la variedad no lo tiene en la base, SINTETICO (excepcion confirmada por negocio
    #     el 2026-12-07): aleatorio entre dias_luz_min y dias_luz_max, fijo por variedad (semilla), con AVISO.
    #   - Ciclo Total y Densidad: el valor exacto de la variedad x semana x invernadero. Si un invernadero no
    #     tiene el dato, la siembra no va a ese invernadero; si ninguno lo tiene, la validacion da ERROR.
    #   - Ciclos consecutivos y de descanso (RF-06/RF-07): SM_RTS.ReglasBasicasDetalles; variedad sin regla = ERROR.
    # parametros_con_respaldo = True vuelve a llenar los huecos de Ciclo Total, Densidad y Dias Luz con
    # respaldos (mediana de otros invernaderos, otra semana, invernadero PROYECCION, catalogo de densidad).
    parametros_con_respaldo: bool = False
    semilla: int = 42
    dias_luz_min: int = 15
    dias_luz_max: int = 19

    # Reglas basicas que aun no tienen fuente (PLACEHOLDER) en fincas sin 'ReglasSMRTS'
    variedades_no_orillera: tuple = ('SOLEADO',)
    tipo_invernadero_requerido: str = 'ALTO'

    # Mezcla de productos en un invernadero (RF-15 a RF-18). Se puede apagar por finca con 'ReglasMezcla': False.
    #   RF-17: un producto nuevo no entra a un invernadero donde ya hay otro producto que sigue activo, es
    #          decir, con siembras programadas en la finca dentro de su horizonte (el Ciclo Total mas largo
    #          de sus variedades). Si el otro producto ya no tiene programas, se puede compartir.
    #   RF-18: al compartir, cada producto queda agrupado en su propio bloque de camas y entre productos
    #          distintos queda al menos una cama vacia.
    #   RF-15: Matsumoto no repite la variedad de la semana anterior a menos de 4 camas de distancia.
    #   RF-16: lirio no se siembra en una cama cuya ultima siembra fue la misma variedad.
    reglas_mezcla: bool = True
    # Productos que se pueden revolver sin cama vacia (se tratan como uno solo para RF-17/RF-18).
    # (ALSTROEMERIA y ALSTROEMERIA CHARMELIA, DISBUD y POMPON: productos distintos, confirmado por negocio)
    familias_mezcla: dict = field(default_factory=lambda: {'KALE SPRAY': 'KALE', 'SPRAY ROSE': 'ROSE'})
    matsumoto_camas_separacion: int = 4
    horizonte_producto_default_dias: int = 120  # si el producto no tiene Ciclo Total ni historia
    # En perennes el Ciclo Total es la vida de la planta (ej. 900 semanas); para RF-17 se topa en 40 semanas.
    horizonte_perennes_max_dias: int = 40 * 7

    # Banderas informativas (se reportan en el informe de cumplimiento)
    incluir_r10: bool = False

    def etiqueta(self, finca_cfg):
        base = f"{finca_cfg['Finca']} - {finca_cfg['Sector']}"
        return f"{base} [{finca_cfg['Grupo']}]" if finca_cfg.get('Grupo') else base

    def productos(self, finca_cfg):
        return list(finca_cfg.get('Productos') or [self.producto])

    def tipo_producto(self, finca_cfg):
        return int(finca_cfg.get('TipoProducto', 1))

    def hoy(self):
        return self.fecha_corte or date.today()
