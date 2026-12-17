"""Acciones: lo que el planificador decide y el ejecutor hace.

Cada acción es un dato sencillo e inmutable. `describir()` es lo que se
muestra en `mangaser check` (el "plan") y en los registros.
Las fases siguientes añadirán ConstruirTomo, MoverAPapelera, Mejorar...
"""

from __future__ import annotations

from dataclasses import dataclass

from .analisis import describir
from .modelos import Serie, Version, formato_numero


@dataclass(frozen=True)
class FijarLineaBase:
    """Primera vez con seguir = "nuevos": recordar hasta dónde había."""

    serie: Serie
    numero: float

    def describir(self) -> str:
        return f"recordar que hoy la serie va por el cap. {formato_numero(self.numero)} (lo anterior no se descarga)"


@dataclass(frozen=True)
class DescargarCapitulo:
    """Descargar un capítulo suelto. Si la versión elegida resulta estar rota (o ser un
    tomo entero disfrazado), se prueban las `alternativas` en orden.

    Con `reemplaza` (la versión que hay ahora), es una MEJORA: el capítulo ya está
    suelto en otro idioma y se cambia por este; el archivo viejo va a la papelera."""

    serie: Serie
    version: Version
    relativo: str              # ruta dentro de la biblioteca: "<carpeta>/<archivo>.cbz"
    alternativas: tuple[Version, ...] = ()
    reemplaza: Version | None = None

    def describir(self) -> str:
        n = formato_numero(self.version.numero)
        if self.reemplaza:
            return (f"cambiar cap. {n} ({describir(self.reemplaza)} → {describir(self.version)})"
                    f" → {self.relativo}")
        return f"descargar cap. {n} ({describir(self.version)}) → {self.relativo}"


@dataclass(frozen=True)
class ConstruirTomo:
    """Montar el tomo N con estas versiones (un solo idioma), con portada si la hay.

    Los capítulos que ya estén sueltos en la biblioteca con la misma versión se
    reutilizan; el resto se descarga. Después, los sueltos van a la papelera.
    """

    serie: Serie
    tomo: int
    idioma: str
    versiones: tuple[Version, ...]
    relativo: str
    portadas: tuple[tuple[str, str], ...] = ()     # candidatas (idioma, url), en orden de preferencia

    def describir(self) -> str:
        caps = [v.numero for v in self.versiones]
        oficiales = sum(v.oficial for v in self.versiones)
        tipo = "oficial" if oficiales == len(caps) else ("no oficial" if not oficiales else "mixto")
        if self.portadas:
            portada = f"portada {self.portadas[0][0]} si no la trae"
        else:
            portada = "sin portada en MangaDex"
        return (f"construir tomo {self.tomo} (caps. {formato_numero(min(caps))}–{formato_numero(max(caps))},"
                f" {self.idioma} {tipo}, {portada}) → {self.relativo}")


Accion = FijarLineaBase | DescargarCapitulo | ConstruirTomo
