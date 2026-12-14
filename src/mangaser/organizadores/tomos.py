"""organizar = "tomos": capítulos sueltos hasta que sale el tomo oficial.

Fase 3: de momento se comporta igual que "capitulos" (descarga los sueltos).
Fase 4: añadirá la construcción del tomo y el paso de los sueltos a la papelera.
"""

from __future__ import annotations

from ..acciones import Accion
from ..analisis import Analisis
from ..modelos import Serie
from . import capitulos


def planificar(serie: Serie, analisis: Analisis) -> list[Accion]:
    return capitulos.planificar(serie, analisis)
