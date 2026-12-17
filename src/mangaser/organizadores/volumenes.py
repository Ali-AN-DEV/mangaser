"""Planificación de tomos, común a "tomos" y "solo_tomos".

Un tomo N se CONFIRMA (se puede construir) cuando:
  - MangaDex le asigna capítulos, y
  - o bien MangaDex ya asigna capítulos a un tomo posterior (así N está completo:
    en la fase 1 vimos que el último tomo de MangaDex puede ser una suposición),
    o bien la serie está terminada y MangaUpdates cuenta N entre los publicados;
  - y, si MangaUpdates da un número de tomos publicados, N no lo supera.

El tomo se monta en UN SOLO IDIOMA: el de la serie si lo tiene completo, si no el
siguiente del perfil que lo tenga completo; dentro de él, la mejor versión de cada
capítulo (oficial primero). Así, en una serie en español, un tomo que solo existe
completo en inglés se monta en inglés, y el resto en español.
"""

from __future__ import annotations

from ..acciones import ConstruirTomo
from ..analisis import Analisis
from ..contexto import Contexto
from ..modelos import Serie, Version, familia, numero_normal
from ..perfil import puntuacion
from ..reparto import dentro, enteros_esperados, por_cantidad


def nombre_tomo(serie: Serie, tomo: int) -> str:
    return f"{serie.carpeta}/{serie.carpeta} - Volume {tomo:02d}.cbz"


def _numero(clave: str) -> float | None:
    try:
        return float(clave)
    except ValueError:
        return None


def reparto_limpio(reparto: dict[str, list[float]]
                   ) -> tuple[dict[int, list[float]], list[str], set[int]]:
    """{tomo: capítulos} de MangaDex, corregido. Devuelve (tomos, avisos, dudosos).

    - Solo tomos enteros ≥ 1 y numeraciones normales.
    - Un capítulo en dos tomos SOLO se corrige si es el caso claro de frontera:
      un único capítulo repetido, último del tomo N y primero del N+1 (visto en
      Tokyo Ghoul con el 80): se queda en el N+1, donde abre el tomo.
    - Cualquier otro solapamiento (visto en NANA: caps. 1 y 2 en los tomos 1 y 2)
      es un reparto DUDOSO: esos tomos no se montan y sus capítulos siguen sueltos.
    """
    tomos: dict[int, list[float]] = {}
    for clave, caps in reparto.items():
        n = _numero(clave)
        if n is not None and n.is_integer() and n >= 1:
            normales = sorted({c for c in caps if numero_normal(c)})
            if normales:
                tomos[int(n)] = normales

    avisos: list[str] = []
    dudosos: set[int] = set()
    orden = sorted(tomos)
    for i, a in enumerate(orden):
        for b in orden[i + 1:]:
            comunes = sorted(set(tomos[a]) & set(tomos[b]))
            if not comunes:
                continue
            frontera = (len(comunes) == 1 and b == a + 1
                        and comunes[0] == max(tomos[a]) == min(tomos[b]))
            if frontera:
                tomos[a] = [c for c in tomos[a] if c != comunes[0]]
                avisos.append(f"MangaDex pone el cap. {comunes[0]:g} en los tomos {a} y {b}: se queda en el {b}")
            else:
                dudosos |= {a, b}
                lista = ", ".join(f"{c:g}" for c in comunes[:5]) + ("…" if len(comunes) > 5 else "")
                avisos.append(f"MangaDex pone los caps. {lista} en los tomos {a} y {b}: reparto dudoso, "
                              "esos tomos no se montan (sus capítulos siguen sueltos)")
    return {t: c for t, c in tomos.items() if c}, avisos, dudosos


def confirmados(ctx: Contexto, tomos: dict[int, list[float]] | None = None,
                dudosos: set[int] | None = None) -> list[int]:
    """Tomos de MangaDex que se pueden montar (ver reglas arriba)."""
    if tomos is None:
        tomos, _, dudosos = reparto_limpio(ctx.reparto)
    dudosos = dudosos or set()
    pub = ctx.publicacion
    resultado = []
    for n in sorted(tomos):
        if n in dudosos:
            continue
        if pub and pub.tomos is not None and n > pub.tomos:
            continue
        hay_posterior = any(m > n for m in tomos)
        terminada_y_publicado = bool(pub and pub.terminada and pub.tomos is not None and n <= pub.tomos)
        if hay_posterior or terminada_y_publicado:
            resultado.append(n)
    return resultado


def elegir_versiones(capitulos: list[float], analisis: Analisis, serie: Serie
                     ) -> tuple[str, list[Version]] | None:
    """Un solo idioma para todo el tomo (nunca se mezclan): primero las variantes del
    idioma de la serie (es, luego es-la), después el resto del perfil, en su orden.
    Vale el primero que tenga TODOS los capítulos del tomo (los extras x.5 se omiten
    si en ese idioma no existen)."""
    perfil = list(serie.perfil.idiomas)
    orden = ([i for i in perfil if familia(i) == analisis.idioma_principal]
             + [i for i in perfil if familia(i) != analisis.idioma_principal])
    for idioma in orden:
        elegidas = []
        for cap in capitulos:
            candidatas = [v for v in analisis.versiones.get(cap, []) if v.idioma == idioma]
            if not candidatas:
                if float(cap).is_integer():
                    break            # un capítulo de verdad que falta: este idioma no vale
                continue             # un extra (x.5) que no existe en este idioma: se omite
            elegidas.append(max(candidatas, key=lambda v: puntuacion(v, serie.perfil)))
        else:
            if elegidas:
                return idioma, elegidas
    return None


def tomos_manuales(serie: Serie, ctx: Contexto, disponibles: list[float]
                   ) -> dict[int, list[float]]:
    """Tomos del reparto que tú indicas (reparto o capitulos_por_tomo), con los
    capítulos disponibles que caen en cada tramo. Si a un tramo le falta algún
    capítulo entero, el tomo no se monta (aviso) y sus capítulos siguen sueltos."""
    tramos = dict(serie.reparto)
    if serie.capitulos_por_tomo:
        if ctx.publicacion and ctx.publicacion.tomos:
            for tomo, tramo in por_cantidad(serie.capitulos_por_tomo, ctx.publicacion.tomos).items():
                tramos.setdefault(tomo, tramo)       # lo escrito en `reparto` manda
        else:
            ctx.avisos.append("capitulos_por_tomo necesita saber cuántos tomos hay publicados "
                              "(MangaUpdates); mientras tanto, usa reparto = \"1-9, 10-18, ...\"")
    disponibles_set = set(disponibles)
    tomos: dict[int, list[float]] = {}
    for tomo, (desde, hasta) in sorted(tramos.items()):
        faltan = [n for n in enteros_esperados(desde, hasta) if n not in disponibles_set]
        if faltan:
            ctx.avisos.append(f"tomo {tomo} (tu reparto {desde:g}–{hasta:g}): faltan en la fuente los caps. "
                              + ", ".join(f"{n:g}" for n in faltan[:8]) + ("…" if len(faltan) > 8 else "")
                              + "; se queda en capítulos sueltos")
            continue
        tomos[tomo] = sorted(c for c in disponibles if dentro(c, desde, hasta))
    return tomos


def planificar(serie: Serie, analisis: Analisis, ctx: Contexto
               ) -> tuple[list[ConstruirTomo], set[float]]:
    """Devuelve (acciones de tomos, capítulos que esos tomos cubren)."""
    acciones: list[ConstruirTomo] = []
    cubiertos: set[float] = set()

    # Reparto: el de MangaDex (corregido), con tus tomos manuales por encima.
    limpio, avisos, dudosos = reparto_limpio(ctx.reparto)
    ctx.avisos.extend(a for a in avisos if a not in ctx.avisos)
    manuales = tomos_manuales(serie, ctx, sorted(analisis.versiones)) if (serie.reparto or serie.capitulos_por_tomo) else {}
    ctx.manuales = set(manuales)
    capitulos_manuales = {c for caps in manuales.values() for c in caps}
    for tomo in list(limpio):                 # lo que tú repartes no sale de MangaDex
        limpio[tomo] = [c for c in limpio[tomo] if c not in capitulos_manuales]
    limpio = {t: c for t, c in limpio.items() if c and t not in manuales}
    ctx.confirmados = sorted(set(confirmados(ctx, limpio, dudosos)) | set(manuales))
    todos = {**limpio, **manuales}

    for tomo in ctx.confirmados:
        caps = todos.get(tomo, [])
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
