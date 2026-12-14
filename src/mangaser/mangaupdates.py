"""MangaUpdates: cuántos tomos hay publicados en el país de origen.

- El ID que guarda MangaDex (links.mu) es el código de la web, en base 36
  ("5ztwreu"). La API quiere su valor numérico: int("5ztwreu", 36).
- Solo GET /v1/series/{id} trae "status" ("16 Volumes (Ongoing)") y
  "completed"; la búsqueda no los incluye.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import requests

from . import USER_AGENT

API = "https://api.mangaupdates.com/v1"
_TOMOS = re.compile(r"(\d+)\s+Volumes?", re.IGNORECASE)


@dataclass(frozen=True)
class Publicacion:
    tomos: int | None          # tomos publicados en el país de origen
    terminada: bool            # la serie ha terminado allí


def id_api(codigo: str) -> int:
    """'5ztwreu' -> 16384… (base 36). Un número puro se deja tal cual."""
    codigo = codigo.strip().lower()
    return int(codigo) if codigo.isdigit() and len(codigo) > 9 else int(codigo, 36)


def interpretar(datos: dict) -> Publicacion:
    estado = str(datos.get("status") or "")
    m = _TOMOS.search(estado)
    terminada = bool(datos.get("completed")) or "complete" in estado.lower()
    return Publicacion(tomos=int(m.group(1)) if m else None, terminada=terminada)


def publicacion(codigo: str) -> Publicacion:
    respuesta = requests.get(
        f"{API}/series/{id_api(codigo)}", headers={"User-Agent": USER_AGENT}, timeout=30
    )
    respuesta.raise_for_status()
    return interpretar(respuesta.json())
