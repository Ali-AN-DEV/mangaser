"""Puntuación de versiones según el perfil de calidad (como los perfiles del *arr).

La puntuación es una tupla; Python compara tuplas elemento a elemento,
así que el primer criterio (idioma) manda y el segundo (oficial) desempata.
Mayor = mejor.
"""

from __future__ import annotations

from collections.abc import Iterable

from .modelos import Perfil, Version


def puntuacion(version: Version, perfil: Perfil) -> tuple[int, int]:
    """Ej. con idiomas ("es", "es-la", "en"):
    es oficial -> (3, 1) · es no oficial -> (3, 0) · es-la -> (2, …) · en oficial -> (1, 1)
    Un idioma que no está en el perfil -> (0, ...): nunca se descarga.
    """
    if version.idioma in perfil.idiomas:
        idioma = len(perfil.idiomas) - perfil.idiomas.index(version.idioma)
    else:
        idioma = 0
    oficial = int(version.oficial) if perfil.oficial_primero else 0
    return (idioma, oficial)


def aceptable(version: Version, perfil: Perfil) -> bool:
    """Solo se descargan idiomas que estén en el perfil."""
    return version.idioma in perfil.idiomas


def mejor(versiones: Iterable[Version], perfil: Perfil) -> Version | None:
    """La mejor versión aceptable, o None si no hay ninguna.

    Si hay empate (MangaFire a veces tiene dos versiones oficiales del mismo
    capítulo), se queda con la primera: el resultado es estable.
    """
    candidatas = [v for v in versiones if aceptable(v, perfil)]
    if not candidatas:
        return None
    return max(candidatas, key=lambda v: puntuacion(v, perfil))
