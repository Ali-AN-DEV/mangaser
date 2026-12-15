"""Reparto en tomos indicado a mano, para series sin datos en MangaDex.

Formatos (en series.toml, dentro del bloque de la serie):

    reparto = "1-9, 10-18, 19-27"        # tomos 1, 2, 3...
    reparto = "1=0-2, 2=3-4"              # tomos concretos (el resto, de MangaDex)
    reparto = "1-9, 10-18, 5=37-45"       # mezcla: tras "5=...", el siguiente sería el 6
    capitulos_por_tomo = 9                # todos los tomos publicados, de 9 en 9

Los extras (9.5, 18.1...) van en el tomo de su capítulo entero (el 9.5, con el 9).
Un tomo solo se monta si TODOS los capítulos enteros de su tramo existen.
"""

from __future__ import annotations

import math
import re

_ENTRADA = re.compile(r"^(?:(\d+)\s*=\s*)?([\d.]+)(?:\s*-\s*([\d.]+))?$")


class RepartoError(ValueError):
    pass


def interpretar(texto: str) -> dict[int, tuple[float, float]]:
    tomos: dict[int, tuple[float, float]] = {}
    siguiente = 1
    for trozo in filter(None, (t.strip() for t in texto.split(","))):
        m = _ENTRADA.match(trozo)
        if not m:
            raise RepartoError(f'"{trozo}" no se entiende; usa "1-9" o "3=19-27"')
        tomo = int(m.group(1)) if m.group(1) else siguiente
        desde = float(m.group(2))
        hasta = float(m.group(3)) if m.group(3) else desde
        if hasta < desde:
            raise RepartoError(f'tramo al revés: "{trozo}"')
        if tomo in tomos:
            raise RepartoError(f"el tomo {tomo} aparece dos veces")
        tomos[tomo] = (desde, hasta)
        siguiente = tomo + 1
    if not tomos:
        raise RepartoError("está vacío")
    return tomos


def por_cantidad(capitulos_por_tomo: int, tomos_publicados: int) -> dict[int, tuple[float, float]]:
    k = capitulos_por_tomo
    return {n: (float((n - 1) * k + 1), float(n * k)) for n in range(1, tomos_publicados + 1)}


def dentro(numero: float, desde: float, hasta: float) -> bool:
    """¿El capítulo va en el tramo? Los extras siguen a su capítulo entero."""
    return desde <= numero <= hasta or (not float(numero).is_integer()
                                        and desde <= math.floor(numero) <= hasta and numero > hasta)


def enteros_esperados(desde: float, hasta: float) -> list[float]:
    return [float(n) for n in range(math.ceil(desde), math.floor(hasta) + 1)]
