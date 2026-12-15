"""Planificación de tomos, común a "tomos" y "solo_tomos".

Un tomo N se CONFIRMA (se puede construir) cuando:
  - MangaDex le asigna capítulos, y
  - o bien MangaDex ya asigna capítulos a un tomo posterior (así N está completo:
    en la fase 1 vimos que el último tomo de MangaDex puede ser una suposición),
    o bien la serie está terminada y MangaUpdates cuenta N entre los publicados;
  - y, si MangaUpdates da un número de tomos publicados, N no lo supera.

El tomo se monta en UN SOLO IDIOMA: el primero del perfil que tenga todos sus
capítulos; dentro de él, la mejor versión de cada capítulo (oficial primero).
"""

from __future__ import annotations

from ..acciones import ConstruirTomo
from ..analisis import Analisis
from ..contexto import Contexto
from ..modelos import Serie, Version, numero_normal
from ..perfil import puntuacion


def nombre_tomo(serie: Serie, tomo: int) -> str:
    return f"{serie.carpeta}/{serie.carpeta} - Volume {tomo:02d}.cbz"


def _numero(clave: str) -> float | None:
    try:
        return float(clave)
    except ValueError:
        return None


def reparto_limpio(reparto: dict[str, list[float]]) -> tuple[dict[int, list[float]], list[str]]:
    """{tomo: capítulos} sin errores de MangaDex: solo tomos enteros ≥ 1, solo numeraciones
    normales y cada capítulo en UN solo tomo. Si un capítulo aparece en dos (visto en
    Tokyo Ghoul: el 80 en el 8 y en el 9), se queda en el posterior, donde abre el tomo.
    Devuelve también los avisos de lo corregido."""
    tomos: dict[int, list[float]] = {}
    for clave, caps in reparto.items():
        n = _numero(clave)
        if n is not None and n.is_integer() and n >= 1:
            normales = sorted({c for c in caps if numero_normal(c)})
            if normales:
                tomos[int(n)] = normales
    avisos = []
    vistos: dict[float, int] = {}
    for tomo in sorted(tomos, reverse=True):          # del último al primero
        repetidos = [c for c in tomos[tomo] if c in vistos]
        for c in repetidos:
            avisos.append(f"MangaDex pone el cap. {c:g} en los tomos {tomo} y {vistos[c]}: "
                          f"se queda en el {vistos[c]}")
        tomos[tomo] = [c for c in tomos[tomo] if c not in vistos]
        for c in tomos[tomo]:
            vistos[c] = tomo
    return {t: c for t, c in tomos.items() if c}, avisos


def confirmados(ctx: Contexto) -> list[int]:
    tomos, _ = reparto_limpio(ctx.reparto)
    pub = ctx.publicacion
    resultado = []
    for n in sorted(tomos):
        if pub and pub.tomos is not None and n > pub.tomos:
            continue
        hay_posterior = any(m > n for m in tomos)
        terminada_y_publicado = bool(pub and pub.terminada and pub.tomos is not None and n <= pub.tomos)
        if hay_posterior or terminada_y_publicado:
            resultado.append(n)
    return resultado


def elegir_versiones(capitulos: list[float], analisis: Analisis, serie: Serie
                     ) -> tuple[str, list[Version]] | None:
    for idioma in serie.perfil.idiomas:
        elegidas = []
        for cap in capitulos:
            candidatas = [v for v in analisis.versiones.get(cap, []) if v.idioma == idioma]
            if not candidatas:
                break
            elegidas.append(max(candidatas, key=lambda v: puntuacion(v, serie.perfil)))
        else:
            return idioma, elegidas
    return None


def planificar(serie: Serie, analisis: Analisis, ctx: Contexto
               ) -> tuple[list[ConstruirTomo], set[float]]:
    """Devuelve (acciones de tomos, capítulos que esos tomos cubren)."""
    acciones: list[ConstruirTomo] = []
    cubiertos: set[float] = set()
    limpio, avisos = reparto_limpio(ctx.reparto)
    ctx.avisos.extend(a for a in avisos if a not in ctx.avisos)
    for tomo in confirmados(ctx):
        caps = limpio.get(tomo, [])
        if not caps:
            continue
        if tomo in ctx.tomos_existentes:
            cubiertos.update(caps)
            continue
        if serie.tengo_hasta is not None and max(caps) <= serie.tengo_hasta:
            continue                                      # ya lo tienes
        if not any(serie.seguir.interesa(c, analisis.linea_base) for c in caps):
            continue
        eleccion = elegir_versiones(caps, analisis, serie)
        if eleccion is None:
            ctx.avisos.append(f"tomo {tomo}: ningún idioma del perfil tiene todos sus capítulos "
                              f"({len(caps)}); se queda en capítulos sueltos")
            continue
        idioma, versiones = eleccion
        acciones.append(ConstruirTomo(serie, tomo, idioma, tuple(versiones),
                                      nombre_tomo(serie, tomo), tuple(ctx.portadas_de(tomo, idioma))))
        cubiertos.update(caps)
    return acciones, cubiertos
