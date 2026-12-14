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


class Fuente(ABC):
    nombre: str = "base"

    @abstractmethod
    def disponible(self) -> bool:
        """Comprobación rápida (segundos) de que la fuente responde."""

    @abstractmethod
    def listar_versiones(self, serie: Serie) -> list[Version]:
        """Todas las versiones de todos los capítulos, en todos los idiomas."""

    def descargar(self, version: Version, destino: Path) -> Path:
        """Descarga una versión como CBZ en `destino`. Se implementa en la fase 3."""
        raise NotImplementedError
