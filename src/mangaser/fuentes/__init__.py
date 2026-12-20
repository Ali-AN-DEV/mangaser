"""Fuentes de capítulos: piezas enchufables.

Cada fuente es un archivo de esta carpeta con una clase que hereda de Fuente (base.py).
Declara su nombre, las webs que sabe leer (`dominios`), su ritmo (`pausa`) y, si hace
falta, para qué series sirve (`sirve_para`).

Qué fuentes se usan lo decides en series.toml, sin tocar código:

    [fuentes]
    activas = ["mangafire", "mangadex"]     # en este orden de preferencia

    [[serie]]
    ...
    fuentes = ["mangadex"]                  # opcional: esta serie usa estas (manda sobre activas)

Sin [fuentes], solo se usa MangaFire (como siempre).

Para añadir una web nueva:
  1. crea fuentes/<web>.py con una clase que herede de Fuente;
  2. añádela a REGISTRO, aquí abajo;
  3. ponla en `activas` en tu series.toml.
Para quitarla: sácala de `activas` (o de REGISTRO si ya no existe).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from urllib.parse import urlsplit

from .base import CapituloNoDescargable, Fuente, FuenteBloqueada, FuenteNoDisponible

__all__ = ["CapituloNoDescargable", "Fuente", "FuenteBloqueada", "FuenteDesconocida", "FuenteNoDisponible",
           "NOMBRES", "POR_DEFECTO", "de_la_serie", "para_url", "por_nombre"]


class FuenteDesconocida(ValueError):
    pass


def _mangafire() -> Fuente:
    from .mangafire import MangaFire      # import diferido: solo si se usa
    return MangaFire()


def _mangadex() -> Fuente:
    from .mangadex import MangaDex
    return MangaDex()


# nombre -> (función que crea la fuente, dominios que sabe leer)
REGISTRO: dict[str, tuple[Callable[[], Fuente], tuple[str, ...]]] = {
    "mangafire": (_mangafire, ("mangafire.to",)),
    "mangadex": (_mangadex, ("mangadex.org",)),
}
NOMBRES = tuple(REGISTRO)
POR_DEFECTO = ("mangafire",)               # sin [fuentes] en series.toml

_creadas: dict[str, Fuente] = {}


def por_nombre(nombre: str) -> Fuente:
    """Devuelve (y reutiliza) la fuente con ese nombre."""
    if nombre not in _creadas:
        if nombre not in REGISTRO:
            raise FuenteDesconocida(f"No hay ninguna fuente «{nombre}». Disponibles: {', '.join(NOMBRES)}")
        _creadas[nombre] = REGISTRO[nombre][0]()
    return _creadas[nombre]


def para_url(url: str) -> Fuente:
    """La fuente que sabe leer esa URL (para `mangaser add`)."""
    dominio = urlsplit(url).netloc.lower().removeprefix("www.")
    for nombre, (_, dominios) in REGISTRO.items():
        if dominio in dominios:
            return por_nombre(nombre)
    todos = sorted(d for _, ds in REGISTRO.values() for d in ds)
    raise FuenteDesconocida(f"No hay fuente para {dominio}. Disponibles: {', '.join(todos)}")


def de_la_serie(serie, activas: Iterable[str]) -> list[Fuente]:
    """Las fuentes que se usan para una serie, por orden de preferencia: las de su línea
    `fuentes` si la tiene (manda sobre todo lo demás) o, si no, las activas. De ellas,
    solo las que sirven para esa serie."""
    nombres = serie.fuentes or tuple(activas)
    return [f for f in map(por_nombre, nombres) if f.sirve_para(serie)]
