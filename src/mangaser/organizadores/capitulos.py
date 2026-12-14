"""organizar = "capitulos": cada capítulo queda suelto en la carpeta de la serie."""

from __future__ import annotations

from ..acciones import Accion, DescargarCapitulo, FijarLineaBase
from ..analisis import Analisis
from ..modelos import Serie, numero_en_archivo


def nombre_capitulo(serie: Serie, numero: float) -> str:
    """'Ichi the Witch/Ichi the Witch - Ch. 047.cbz'"""
    return f"{serie.carpeta}/{serie.carpeta} - Ch. {numero_en_archivo(numero)}.cbz"


def planificar(serie: Serie, analisis: Analisis) -> list[Accion]:
    acciones: list[Accion] = []
    if analisis.fijar_linea_base:
        acciones.append(FijarLineaBase(serie, analisis.linea_base))
    for falta in analisis.faltan:            # ya vienen ordenados por número
        acciones.append(
            DescargarCapitulo(serie, falta.elegida, nombre_capitulo(serie, falta.numero))
        )
    return acciones
