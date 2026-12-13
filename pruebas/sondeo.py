"""Fase 1 de mangaser: sondeo de una serie (SOLO LECTURA).

Responde a dos preguntas antes de escribir el programa de verdad:

1. ¿Qué tiene MangaFire de esta serie? Tomos y capítulos por idioma,
   oficiales o no, y huecos en la numeración.
2. ¿Sabe MangaDex qué capítulos forman cada tomo? (endpoint "aggregate")
   ¿Casa su numeración con la de MangaFire?

No descarga ni escribe nada: solo consulta y muestra.

Uso:
    .venv/bin/python pruebas/sondeo.py URL_MANGAFIRE --mangadex ID_MANGADEX
"""

from __future__ import annotations

import argparse
from collections import defaultdict

import requests

from mangafire.api import MangaFireAPI
from mangafire.parser import parse_manga_id

# MangaDex pide que cada programa se identifique con su propio User-Agent.
USER_AGENT = "mangaser/0.1 (+https://github.com/Ali-AN-DEV/mangaser)"
MANGADEX_API = "https://api.mangadex.org"


# --------------------------------------------------------------------------
# Utilidades de formato
# --------------------------------------------------------------------------

def formato_numero(n: float) -> str:
    """61.0 -> '61'; 7.5 -> '7.5'."""
    return str(int(n)) if float(n).is_integer() else str(n)


def rangos(numeros) -> str:
    """Compacta una lista de números: [1,2,3,5,7.5] -> '1-3, 5, 7.5'."""
    numeros = sorted(set(numeros))
    if not numeros:
        return "(ninguno)"

    trozos = []
    inicio = anterior = None
    for n in numeros:
        entero = float(n).is_integer()
        if inicio is not None and entero and n == anterior + 1:
            anterior = n
            continue
        if inicio is not None:
            trozos.append(_trozo(inicio, anterior))
        inicio = anterior = n if entero else None
        if not entero:
            trozos.append(formato_numero(n))
    if inicio is not None:
        trozos.append(_trozo(inicio, anterior))
    return ", ".join(trozos)


def _trozo(inicio: float, fin: float) -> str:
    if inicio == fin:
        return formato_numero(inicio)
    return f"{formato_numero(inicio)}-{formato_numero(fin)}"


def huecos(numeros) -> list[int]:
    """Capítulos enteros que faltan entre el primero y el último."""
    enteros = {int(n) for n in numeros if float(n).is_integer()}
    if not enteros:
        return []
    return [n for n in range(min(enteros), max(enteros) + 1) if n not in enteros]


def a_numero(texto: str) -> float | None:
    """'61' -> 61.0; 'none' o texto raro -> None."""
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


def orden_tomo(clave: str) -> float:
    """Para ordenar tomos: '0', '1', '2' ... y 'none' (sin tomo) al final."""
    n = a_numero(clave)
    return n if n is not None else float("inf")


# --------------------------------------------------------------------------
# MangaFire
# --------------------------------------------------------------------------

def sondear_mangafire(url: str) -> dict[str, set[float]]:
    """Muestra lo que hay en MangaFire y devuelve {idioma: {capítulos}}."""
    api = MangaFireAPI()
    manga_id = parse_manga_id(url)
    manga = api.get_manga(manga_id)

    print(f"\n=== MangaFire: {manga.title} (id {manga_id}) ===")

    # Tomos: la API devuelve los de todos los idiomas juntos.
    tomos_por_idioma = defaultdict(list)
    for tomo in api.get_volumes(manga_id):
        tomos_por_idioma[tomo.language].append(tomo)

    print("\nTomos por idioma:")
    if not tomos_por_idioma:
        print("  (ninguno)")
    for idioma, tomos in sorted(tomos_por_idioma.items()):
        tomos.sort(key=lambda t: t.number)
        detalle = ", ".join(
            f"{formato_numero(t.number)} ({t.chapter_count} caps)" for t in tomos
        )
        print(f"  {idioma:6} {len(tomos):3} tomos: {detalle}")

    # Capítulos: sin indicar idioma, la API los devuelve todos.
    caps_por_idioma: dict[str, set[float]] = defaultdict(set)
    tipos_por_idioma = defaultdict(lambda: defaultdict(int))
    for cap in api.get_chapters(manga_id, language=None):
        caps_por_idioma[cap.language].add(float(cap.number))
        tipos_por_idioma[cap.language][cap.type] += 1

    print("\nCapítulos por idioma:")
    if not caps_por_idioma:
        print("  (ninguno)")
    for idioma, numeros in sorted(caps_por_idioma.items()):
        tipos = ", ".join(f"{t}: {n}" for t, n in sorted(tipos_por_idioma[idioma].items()))
        print(f"  {idioma:6} {len(numeros):4} capítulos  [{tipos}]")
        print(f"         números: {rangos(numeros)}")
        faltan = huecos(numeros)
        if faltan:
            print(f"         HUECOS:  {rangos(faltan)}")

    return caps_por_idioma


# --------------------------------------------------------------------------
# MangaDex
# --------------------------------------------------------------------------

def _como_dict(valor) -> dict:
    """MangaDex devuelve [] en vez de {} cuando no hay nada."""
    return valor if isinstance(valor, dict) else {}


def sondear_mangadex(mangadex_id: str) -> dict[str, list[float]]:
    """Muestra el reparto de capítulos en tomos según MangaDex."""
    respuesta = requests.get(
        f"{MANGADEX_API}/manga/{mangadex_id}/aggregate",
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    respuesta.raise_for_status()
    datos = respuesta.json()

    reparto: dict[str, list[float]] = {}
    for clave, tomo in _como_dict(datos.get("volumes")).items():
        numeros = []
        for cap in _como_dict(tomo.get("chapters")).values():
            n = a_numero(cap.get("chapter"))
            if n is not None:
                numeros.append(n)
        reparto[clave] = sorted(numeros)

    print(f"\n=== MangaDex: aggregate de {mangadex_id} ===")
    if not reparto:
        print("  MangaDex no tiene capítulos de esta serie: no sabe nada de sus tomos.")
        return reparto

    for clave in sorted(reparto, key=orden_tomo):
        nombre = "sin tomo" if clave == "none" else f"tomo {clave}"
        print(f"  {nombre:10} {len(reparto[clave]):3} caps: {rangos(reparto[clave])}")

    return reparto


# --------------------------------------------------------------------------
# Comparación
# --------------------------------------------------------------------------

def comparar(reparto: dict[str, list[float]], caps_mf: dict[str, set[float]]) -> None:
    """Para cada tomo de MangaDex: ¿cuántos de sus capítulos hay en MangaFire?"""
    if not reparto or not caps_mf:
        return

    idiomas = sorted(caps_mf)
    print("\n=== ¿Tiene MangaFire los capítulos de cada tomo? ===")
    print("  " + "tomo".ljust(10) + "".join(i.ljust(10) for i in idiomas))
    for clave in sorted(reparto, key=orden_tomo):
        caps = set(reparto[clave])
        if not caps:
            continue
        nombre = "sin tomo" if clave == "none" else clave
        fila = "".join(
            f"{len(caps & caps_mf[i])}/{len(caps)}".ljust(10) for i in idiomas
        )
        print(f"  {nombre:10}{fila}")


# --------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Sondeo de una serie (solo lectura).")
    parser.add_argument("url", help="URL de la serie en MangaFire")
    parser.add_argument("--mangadex", help="ID de la serie en MangaDex")
    args = parser.parse_args()

    caps_mf = sondear_mangafire(args.url)
    if args.mangadex:
        reparto = sondear_mangadex(args.mangadex)
        comparar(reparto, caps_mf)


if __name__ == "__main__":
    main()