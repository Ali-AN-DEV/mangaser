"""Contexto de una serie para planificar tomos: datos de MangaDex/MangaUpdates y
qué tomos existen ya. Se consulta una vez por ejecución, con caché en disco
(los tomos salen pocas veces al año: no hace falta preguntar cada hora).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .biblioteca import analizar_carpeta
from .estado import Estado
from .mangaupdates import Publicacion
from .modelos import Config, Serie

HORAS_CACHE = 12
AYUDA_REPARTO = ('Si quieres tomos, dime el reparto en su bloque de series.toml: '
                 'reparto = "1-9, 10-18, ..." o capitulos_por_tomo = 9 '
                 '(búscalo en Wikipedia: «List of {nombre} chapters»)')


@dataclass
class Contexto:
    reparto: dict[str, list[float]] = field(default_factory=dict)   # MangaDex: tomo -> capítulos
    publicacion: Publicacion | None = None                          # MangaUpdates
    tomos_existentes: set[int] = field(default_factory=set)         # hechos por mangaser o ya en la carpeta
    # (tomo, idioma del tomo) -> [(idioma, url), ...] en orden de preferencia
    portadas_de: Callable[[int, str], list[tuple[str, str]]] = lambda tomo, idioma: []
    avisos: list[str] = field(default_factory=list)
    confirmados: list[int] = field(default_factory=list)            # lo rellena la planificación
    manuales: set[int] = field(default_factory=set)                 # tomos con reparto indicado por ti


class Cache:
    def __init__(self, carpeta: Path):
        self.carpeta = carpeta

    def obtener(self, nombre: str, horas: float, calcular: Callable[[], object]):
        ruta = self.carpeta / f"{nombre}.json"
        try:
            guardado = json.loads(ruta.read_text(encoding="utf-8"))
            if time.time() - guardado["fecha"] < horas * 3600:
                return guardado["datos"]
        except (FileNotFoundError, ValueError, KeyError):
            pass
        datos = calcular()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(ruta.name + ".tmp")
        temporal.write_text(json.dumps({"fecha": time.time(), "datos": datos}), encoding="utf-8")
        temporal.replace(ruta)
        return datos


def cargar(serie: Serie, config: Config, estado: Estado) -> Contexto:
    """Solo para organizar = tomos / solo_tomos. Si algo falla, el contexto queda vacío
    y simplemente no se planifican tomos (los capítulos siguen su curso)."""
    from . import mangadex, mangaupdates      # import diferido: red

    ctx = Contexto()
    ctx.tomos_existentes = {int(t) for t in estado.tomos(serie.clave)}
    ctx.tomos_existentes |= analizar_carpeta(config.biblioteca / serie.carpeta).tomos
    if serie.organizar == "capitulos":
        return ctx
    manual = bool(serie.reparto or serie.capitulos_por_tomo)
    cache = Cache(config.datos / "cache")

    if serie.mangadex:
        try:
            ctx.reparto = cache.obtener(f"reparto-{serie.mangadex}", HORAS_CACHE,
                                        lambda: mangadex.reparto(serie.mangadex))
        except Exception as error:   # red, API caída...: sin tomos de MangaDex esta vez
            ctx.avisos.append(f"MangaDex no responde ({type(error).__name__}): sin tomos esta vez")
            if not manual:
                return ctx

        def portadas_de(tomo: int, idioma: str) -> list[tuple[str, str]]:
            try:
                todas = cache.obtener(f"portadas-{serie.mangadex}", 24,
                                      lambda: mangadex.portadas(serie.mangadex))
            except Exception:
                return []
            return mangadex.candidatas_portada(todas, tomo, mangadex.preferencia_portada(idioma))

        ctx.portadas_de = portadas_de

    if serie.mangaupdates:
        try:
            datos = cache.obtener(f"mu-{serie.mangaupdates}", HORAS_CACHE,
                                  lambda: asdict(mangaupdates.publicacion(serie.mangaupdates)))
            ctx.publicacion = Publicacion(**datos)
        except Exception as error:
            ctx.avisos.append(f"MangaUpdates no responde ({type(error).__name__}): "
                              "solo se cierran tomos seguidos de otro")

    if not manual and not any(k != "none" and v for k, v in ctx.reparto.items()):
        publicados = (f" (MangaUpdates: {ctx.publicacion.tomos} tomos publicados)"
                      if ctx.publicacion and ctx.publicacion.tomos else "")
        origen = "MangaDex no sabe" if serie.mangadex else "Sin ID de MangaDex no sé"
        ctx.avisos.append(f"{origen} qué capítulos forman cada tomo{publicados}: "
                          "de momento, capítulos sueltos. " + AYUDA_REPARTO.format(nombre=serie.nombre))
    return ctx
