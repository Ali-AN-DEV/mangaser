"""MangaDex: búsqueda de la serie (para `add`) y reparto de capítulos en tomos.

Recordatorio de la fase 1: MangaDex dice QUÉ capítulos forman un tomo,
pero su tomo más reciente puede ser una suposición. La construcción de
tomos (fase 4) lo cruza con MangaUpdates.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import requests

from . import USER_AGENT

API = "https://api.mangadex.org"


@dataclass(frozen=True)
class FichaMangaDex:
    id: str
    titulo: str                       # el título principal (normalmente en inglés o romaji)
    otros_titulos: tuple[str, ...] = field(default_factory=tuple)
    estado: str = ""                  # ongoing | completed | hiatus | cancelled
    idioma_original: str = ""         # ja | ko | zh | zh-hk ...
    anilist: int | None = None        # links.al
    mangaupdates: str = ""            # links.mu


def _como_dict(valor) -> dict:
    """MangaDex devuelve [] en vez de {} cuando no hay nada."""
    return valor if isinstance(valor, dict) else {}


def _a_numero(texto) -> float | None:
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


# -- reparto de capítulos en tomos ------------------------------------------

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


def reparto(mangadex_id: str) -> dict[str, list[float]]:
    respuesta = requests.get(
        f"{API}/manga/{mangadex_id}/aggregate",
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    respuesta.raise_for_status()
    return interpretar_aggregate(respuesta.json())


# -- búsqueda ---------------------------------------------------------------

def interpretar_busqueda(datos: dict) -> list[FichaMangaDex]:
    fichas = []
    for item in datos.get("data", []):
        atributos = item.get("attributes", {})
        titulos = _como_dict(atributos.get("title"))
        principal = titulos.get("en") or next(iter(titulos.values()), "")
        otros = [t for alt in atributos.get("altTitles", []) for t in _como_dict(alt).values()]
        otros += [t for t in titulos.values() if t != principal]
        enlaces = _como_dict(atributos.get("links"))
        anilist = enlaces.get("al")
        fichas.append(
            FichaMangaDex(
                id=item.get("id", ""),
                titulo=principal,
                otros_titulos=tuple(otros),
                estado=atributos.get("status") or "",
                idioma_original=atributos.get("originalLanguage") or "",
                anilist=int(anilist) if anilist and str(anilist).isdigit() else None,
                mangaupdates=str(enlaces.get("mu") or ""),
            )
        )
    return fichas


def buscar(titulo: str, limite: int = 5) -> list[FichaMangaDex]:
    respuesta = requests.get(
        f"{API}/manga",
        params={"title": titulo, "limit": limite, "order[relevance]": "desc"},
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    respuesta.raise_for_status()
    return interpretar_busqueda(respuesta.json())


def ficha(mangadex_id: str) -> FichaMangaDex:
    respuesta = requests.get(
        f"{API}/manga/{mangadex_id}", headers={"User-Agent": USER_AGENT}, timeout=30
    )
    respuesta.raise_for_status()
    datos = respuesta.json()
    return interpretar_busqueda({"data": [datos.get("data", {})]})[0]


# -- portadas -----------------------------------------------------------------

UPLOADS = "https://uploads.mangadex.org/covers"


def interpretar_portadas(mangadex_id: str, datos: dict) -> dict[str, dict[str, str]]:
    """{"7": {"ja": url, "en": url}, ...} a partir de GET /cover."""
    portadas: dict[str, dict[str, str]] = {}
    for item in datos.get("data", []):
        atributos = item.get("attributes", {})
        tomo, archivo = atributos.get("volume"), atributos.get("fileName")
        if not tomo or not archivo:
            continue
        idioma = atributos.get("locale") or "?"
        portadas.setdefault(str(tomo), {}).setdefault(idioma, f"{UPLOADS}/{mangadex_id}/{archivo}")
    return portadas


def portadas(mangadex_id: str) -> dict[str, dict[str, str]]:
    todas: dict[str, dict[str, str]] = {}
    desplazamiento = 0
    while True:
        respuesta = requests.get(
            f"{API}/cover",
            params={"manga[]": mangadex_id, "limit": 100, "offset": desplazamiento},
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        respuesta.raise_for_status()
        datos = respuesta.json()
        for tomo, por_idioma in interpretar_portadas(mangadex_id, datos).items():
            for idioma, url in por_idioma.items():
                todas.setdefault(tomo, {}).setdefault(idioma, url)
        desplazamiento += 100
        if desplazamiento >= datos.get("total", 0):
            return todas


def elegir_portada(portadas_serie: dict[str, dict[str, str]], tomo: int,
                   idiomas: tuple[str, ...] = ("ja", "en")) -> str | None:
    """La portada del tomo: primero la japonesa (la original), luego la inglesa, luego cualquiera."""
    por_idioma = portadas_serie.get(str(tomo)) or portadas_serie.get(f"{tomo}.0") or {}
    for idioma in idiomas:
        if idioma in por_idioma:
            return por_idioma[idioma]
    return next(iter(por_idioma.values()), None)


def descargar_imagen(url: str) -> bytes:
    respuesta = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    respuesta.raise_for_status()
    return respuesta.content


def preferencia_portada(idioma_tomo: str) -> tuple[str, ...]:
    """Portada en el idioma del tomo; si no, inglesa; la japonesa, lo último."""
    if idioma_tomo.startswith("es"):
        return ("es", "es-la", "en", "ja")
    if idioma_tomo == "en":
        return ("en", "ja")
    return (idioma_tomo, "en", "ja")


def candidatas_portada(portadas_serie: dict[str, dict[str, str]], tomo: int,
                       preferencia: tuple[str, ...]) -> list[tuple[str, str]]:
    """[(idioma, url), ...] del tomo: primero las preferidas, en orden; luego el resto."""
    por_idioma = portadas_serie.get(str(tomo)) or portadas_serie.get(f"{tomo}.0") or {}
    ordenadas = [(i, por_idioma[i]) for i in preferencia if i in por_idioma]
    return ordenadas + [(i, u) for i, u in por_idioma.items() if i not in preferencia]
