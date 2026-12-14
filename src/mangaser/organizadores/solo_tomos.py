"""organizar = "solo_tomos": nada suelto; solo tomos ya publicados.

Se implementa en la fase 4 (necesita MangaUpdates y el reparto de MangaDex).
Hasta entonces no planifica nada, para no dejar capítulos sueltos por error.
"""

from __future__ import annotations

from ..acciones import Accion
from ..analisis import Analisis
from ..modelos import Serie


def planificar(serie: Serie, analisis: Analisis) -> list[Accion]:
    return []
