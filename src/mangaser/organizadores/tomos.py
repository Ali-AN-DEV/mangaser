"""organizar = "tomos": capítulos sueltos hasta que el tomo está confirmado;
entonces se construye el tomo y los sueltos van a la papelera."""

from __future__ import annotations

from ..acciones import Accion
from ..analisis import Analisis
from ..contexto import Contexto
from ..modelos import Serie
from . import capitulos, volumenes


def planificar(serie: Serie, analisis: Analisis, contexto: Contexto) -> list[Accion]:
    tomos, cubiertos = volumenes.planificar(serie, analisis, contexto)
    # Los capítulos de un tomo que se va a construir no se descargan sueltos.
    return [*tomos, *capitulos.planificar(serie, analisis, contexto, excluir=cubiertos)]
