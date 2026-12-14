"""Acciones: lo que el planificador decide y el ejecutor hace.

Cada acción es un dato sencillo e inmutable. `describir()` es lo que se
muestra en `mangaser check` (el "plan") y en los registros.
Las fases siguientes añadirán ConstruirTomo, MoverAPapelera, Mejorar...
"""

from __future__ import annotations

from dataclasses import dataclass

from .analisis import describir
from .modelos import Serie, Version, formato_numero


@dataclass(frozen=True)
class FijarLineaBase:
    """Primera vez con seguir = "nuevos": recordar hasta dónde había."""

    serie: Serie
    numero: float

    def describir(self) -> str:
        return f"recordar que hoy la serie va por el cap. {formato_numero(self.numero)} (lo anterior no se descarga)"


@dataclass(frozen=True)
class DescargarCapitulo:
    serie: Serie
    version: Version
    relativo: str              # ruta dentro de la biblioteca: "<carpeta>/<archivo>.cbz"

    def describir(self) -> str:
        return f"descargar cap. {formato_numero(self.version.numero)} ({describir(self.version)}) → {self.relativo}"


Accion = FijarLineaBase | DescargarCapitulo
