"""Interfaz común de las fuentes de capítulos.

Cualquier fuente (MangaFire hoy, otra mañana) implementa estos métodos.
El resto del programa solo habla con esta interfaz, así que cambiar de
fuente no obliga a tocar nada más.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from ..modelos import Serie, Version


class FuenteNoDisponible(Exception):
    """La fuente no responde (caída, bloqueo de LaLiga...). Se reintenta más tarde."""


class FuenteBloqueada(FuenteNoDisponible):
    """La fuente nos ha bloqueado (403/429, página de bloqueo de Cloudflare).

    Insistir solo alarga el bloqueo: se para todo y no se vuelve a tocar en horas."""


class CapituloNoDescargable(Exception):
    """La fuente funciona, pero ESTE capítulo no se puede bajar (roto en la web).

    No es culpa de la fuente: no cuenta para "fallos seguidos"; se aparta un día y se
    prueba otra versión."""


class Fuente(ABC):
    nombre: str = "base"
    bloqueada: bool = False     # lo pone disponible() si lo que ve es un bloqueo

    @abstractmethod
    def disponible(self) -> bool:
        """Comprobación rápida (segundos) de que la fuente responde."""

    @abstractmethod
    def listar_por_url(self, url: str) -> list[Version]:
        """Todas las versiones de todos los capítulos, en todos los idiomas."""

    def listar_versiones(self, serie: Serie) -> list[Version]:
        return self.listar_por_url(serie.url)

    @abstractmethod
    def titulo(self, url: str) -> str:
        """Título de la serie en la fuente (lo usa `mangaser add`)."""

    @abstractmethod
    def descargar(self, serie: Serie, version: Version, destino: Path) -> None:
        """Descarga una versión como CBZ exactamente en la ruta `destino`."""
