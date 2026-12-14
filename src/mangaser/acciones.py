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
    serie: Serie
    version: Version
    relativo: str              # ruta dentro de la biblioteca: "<carpeta>/<archivo>.cbz"

    def describir(self) -> str:
        return f"descargar cap. {formato_numero(self.version.numero)} ({describir(self.version)}) → {self.relativo}"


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
    portada_url: str | None = None

    def describir(self) -> str:
        caps = [v.numero for v in self.versiones]
        oficiales = sum(v.oficial for v in self.versiones)
        tipo = "oficial" if oficiales == len(caps) else ("no oficial" if not oficiales else "mixto")
        return (f"construir tomo {self.tomo} (caps. {formato_numero(min(caps))}–{formato_numero(max(caps))},"
                f" {self.idioma} {tipo}, {'con' if self.portada_url else 'sin'} portada) → {self.relativo}")


Accion = FijarLineaBase | DescargarCapitulo | ConstruirTomo
