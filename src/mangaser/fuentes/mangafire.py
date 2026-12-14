"""Fuente MangaFire, usando mangafire-dl como librería."""

from __future__ import annotations

import requests

from mangafire.api import MangaFireAPI
from mangafire.parser import parse_manga_id

from .. import USER_AGENT
from ..modelos import Serie, Version
from .base import Fuente, FuenteNoDisponible

URL_PORTADA = "https://mangafire.to/"


class MangaFire(Fuente):
    nombre = "mangafire"

    def __init__(self, api: MangaFireAPI | None = None):
        # Se puede inyectar una API falsa en las pruebas.
        self._api = api

    @property
    def api(self) -> MangaFireAPI:
        if self._api is None:
            self._api = MangaFireAPI()
        return self._api

    def disponible(self) -> bool:
        """mangafire-dl espera hasta 30 s por intento de conexión; esto falla en ~15 s.

        Un 5xx (p. ej. 521 de Cloudflare) o no poder conectar = no disponible.
        Es lo que pasa con los bloqueos de LaLiga.
        """
        try:
            respuesta = requests.get(
                URL_PORTADA, headers={"User-Agent": USER_AGENT}, timeout=(5, 10)
            )
        except requests.RequestException:
            return False
        return respuesta.status_code < 500

    def listar_versiones(self, serie: Serie) -> list[Version]:
        manga_id = parse_manga_id(serie.mangafire)
        try:
            capitulos = self.api.get_chapters(manga_id, language=None)
        except requests.RequestException as error:
            raise FuenteNoDisponible(f"MangaFire: {error}") from error
        return [
            Version(
                numero=float(c.number),
                idioma=c.language,
                oficial=(c.type == "official"),
                fuente=self.nombre,
                id_fuente=str(c.id),
                titulo=c.name or "",
            )
            for c in capitulos
        ]
