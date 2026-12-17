"""Fuentes de capítulos. La de cada serie se elige por el dominio de su `url`.

Para añadir una web nueva:
  1. crea fuentes/<web>.py con una clase que herede de Fuente,
  2. añádela a FUENTES con su dominio.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from .base import CapituloNoDescargable, Fuente, FuenteBloqueada, FuenteNoDisponible

__all__ = ["CapituloNoDescargable", "Fuente", "FuenteBloqueada", "FuenteNoDisponible", "para_url", "FuenteDesconocida"]


class FuenteDesconocida(ValueError):
    pass


def _mangafire() -> Fuente:
    from .mangafire import MangaFire      # import diferido: solo si se usa

    return MangaFire()


# dominio -> función que crea la fuente
FUENTES = {
    "mangafire.to": _mangafire,
}

_creadas: dict[str, Fuente] = {}


def para_url(url: str) -> Fuente:
    """Devuelve (y reutiliza) la fuente que sabe leer esa URL."""
    dominio = urlsplit(url).netloc.lower().removeprefix("www.")
    if dominio not in FUENTES:
        raise FuenteDesconocida(
            f"No hay fuente para {dominio}. Disponibles: {', '.join(sorted(FUENTES))}"
        )
    if dominio not in _creadas:
        _creadas[dominio] = FUENTES[dominio]()
    return _creadas[dominio]
