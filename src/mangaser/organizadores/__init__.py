"""Organizadores: cómo queda cada serie en la biblioteca (ajuste `organizar`).

Cada organizador es un módulo con una función:
    planificar(serie, analisis, contexto) -> list[Accion]
que NO toca nada: solo decide. Para añadir un modo nuevo, crea el módulo
y regístralo en ORGANIZADORES.
"""

from __future__ import annotations

from ..acciones import Accion
from ..analisis import Analisis
from ..contexto import Contexto
from ..modelos import Serie
from . import capitulos, solo_tomos, tomos

ORGANIZADORES = {
    "capitulos": capitulos.planificar,
    "tomos": tomos.planificar,
    "solo_tomos": solo_tomos.planificar,
}


def planificar(serie: Serie, analisis: Analisis, contexto: Contexto | None = None) -> list[Accion]:
    return ORGANIZADORES[serie.organizar](serie, analisis, contexto or Contexto())
