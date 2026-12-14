"""Fuente MangaFire, usando mangafire-dl como librería."""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

import requests

from mangafire.api import MangaFireAPI
from mangafire.downloader import GalleryDLDownloader
from mangafire.parser import parse_manga_id

from .. import USER_AGENT
from ..modelos import Serie, Version
from .base import Fuente, FuenteNoDisponible

URL_PORTADA = "https://mangafire.to/"


class MangaFire(Fuente):
    nombre = "mangafire"

    def __init__(self, api: MangaFireAPI | None = None, descargador=None):
        # Se pueden inyectar versiones falsas en las pruebas.
        self._api = api
        self._descargador = descargador

    @property
    def api(self) -> MangaFireAPI:
        if self._api is None:
            self._api = MangaFireAPI()
        return self._api

    @property
    def descargador(self) -> GalleryDLDownloader:
        if self._descargador is None:
            self._descargador = GalleryDLDownloader()
        return self._descargador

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
        return self.listar_por_url(serie.url)

    def descargar(self, serie: Serie, version: Version, destino: Path) -> None:
        """Igual que hace mangafire-dl: la URL de lectura del capítulo es <serie>/chapter/<id>.

        gallery-dl descarga las imágenes en una carpeta temporal, las empaqueta
        en CBZ y mangafire-dl lo mueve a `destino`.
        """
        url = f"{serie.url.rstrip('/')}/chapter/{version.id_fuente}"
        try:
            # gallery-dl imprime una línea por imagen: se descarta para no ensuciar la salida.
            with contextlib.redirect_stdout(io.StringIO()):
                self.descargador.download(url, destino)
        except requests.RequestException as error:
            raise FuenteNoDisponible(f"MangaFire: {error}") from error

    def titulo(self, url: str) -> str:
        try:
            return self.api.get_manga(parse_manga_id(url)).title
        except requests.RequestException as error:
            raise FuenteNoDisponible(f"MangaFire: {error}") from error

    def listar_por_url(self, url: str) -> list[Version]:
        """Como listar_versiones, pero sin necesitar una Serie (lo usa `add`)."""
        manga_id = parse_manga_id(url)
        try:
            capitulos = self.api.get_chapters(manga_id, language=None)
        except requests.RequestException as error:
            raise FuenteNoDisponible(f"MangaFire: {error}") from error
        return [
            Version(float(c.number), c.language, c.type == "official", self.nombre, str(c.id), c.name or "")
            for c in capitulos
        ]
