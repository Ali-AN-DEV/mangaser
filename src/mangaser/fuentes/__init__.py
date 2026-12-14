"""Fuentes de capítulos disponibles."""

from .base import Fuente, FuenteNoDisponible

__all__ = ["Fuente", "FuenteNoDisponible", "fuente_por_defecto"]


def fuente_por_defecto() -> Fuente:
    # Import diferido: así los tests que no usan MangaFire no lo necesitan.
    from .mangafire import MangaFire

    return MangaFire()
