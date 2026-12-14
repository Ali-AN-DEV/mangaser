"""organizar = "solo_tomos": nada suelto; solo tomos confirmados.

Los capítulos se descargan a una carpeta temporal, se monta el tomo y se borran
los temporales. Lo que aún no forma un tomo confirmado, simplemente espera.
"""

from __future__ import annotations

from ..acciones import Accion, FijarLineaBase
from ..analisis import Analisis
from ..contexto import Contexto
from ..modelos import Serie
from . import volumenes


def planificar(serie: Serie, analisis: Analisis, contexto: Contexto) -> list[Accion]:
    acciones: list[Accion] = []
    if analisis.fijar_linea_base:
        acciones.append(FijarLineaBase(serie, analisis.linea_base))
    tomos, _ = volumenes.planificar(serie, analisis, contexto)
    return [*acciones, *tomos]
