"""MangaDex: reparto de capítulos en tomos (endpoint aggregate).

Recordatorio de la fase 1: MangaDex dice QUÉ capítulos forman un tomo,
pero su tomo más reciente puede ser una suposición. El cierre de tomos
(fase 5) lo cruza con MangaUpdates.
"""

from __future__ import annotations

import requests

from . import USER_AGENT

API = "https://api.mangadex.org"


def _como_dict(valor) -> dict:
    """MangaDex devuelve [] en vez de {} cuando no hay nada."""
    return valor if isinstance(valor, dict) else {}


def _a_numero(texto) -> float | None:
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


def interpretar_aggregate(datos: dict) -> dict[str, list[float]]:
    """{"1": [1.0, 2.0...], ..., "none": [47.0...]} a partir del JSON de MangaDex."""
    reparto: dict[str, list[float]] = {}
    for clave, tomo in _como_dict(datos.get("volumes")).items():
        numeros = [
            n
            for cap in _como_dict(tomo.get("chapters")).values()
            if (n := _a_numero(cap.get("chapter"))) is not None
        ]
        reparto[clave] = sorted(numeros)
    return reparto


def reparto(mangadex_id: str, sesion: requests.Session | None = None) -> dict[str, list[float]]:
    sesion = sesion or requests.Session()
    respuesta = sesion.get(
        f"{API}/manga/{mangadex_id}/aggregate",
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    respuesta.raise_for_status()
    return interpretar_aggregate(respuesta.json())
