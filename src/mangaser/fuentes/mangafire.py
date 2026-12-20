"""Fuente MangaFire, usando mangafire-dl como librería."""

from __future__ import annotations

import contextlib
import io
import threading
import time
from pathlib import Path

import requests

from mangafire.api import MangaFireAPI
from mangafire.downloader import GalleryDLDownloader, GalleryDLDownloadError
from mangafire.parser import parse_manga_id

from .. import USER_AGENT
from ..modelos import Serie, Version
from .base import CapituloNoDescargable, Fuente, FuenteBloqueada, FuenteNoDisponible

URL_PORTADA = "https://mangafire.to/"
# Separación mínima entre peticiones a la API (listar capítulos pide una página por cada
# 20): ráfagas de decenas de peticiones seguidas son justo lo que dispara un bloqueo.
SEPARACION_API = 2.0
CODIGOS_BLOQUEO = (403, 429)
TEXTOS_BLOQUEO = ("you have been blocked", "attention required", "just a moment",
                  "access denied", "cf-chl")


def parece_bloqueo(codigo: int, texto: str) -> bool:
    return codigo in CODIGOS_BLOQUEO or any(t in texto[:20000].lower() for t in TEXTOS_BLOQUEO)


def _espaciar(sesion, separacion: float, dormir=time.sleep) -> None:
    """Hace que la sesión de requests espere entre una petición y la siguiente."""
    original = sesion.request
    cerrojo = threading.Lock()
    ultima = [0.0]

    def request(*args, **kwargs):
        with cerrojo:
            espera = separacion - (time.monotonic() - ultima[0])
            if espera > 0:
                dormir(espera)
            ultima[0] = time.monotonic()
        return original(*args, **kwargs)

    sesion.request = request


class _DescargadorPrudente(GalleryDLDownloader):
    """El descargador de mangafire-dl, con pausas entre las peticiones de cada imagen.

    Copia de GalleryDLDownloader._download_archive (mangafire-dl 0.6) con dos ajustes
    de gallery-dl: `sleep-request` (pausa entre peticiones) y `retries` bajos (ante un
    error, insistir no ayuda)."""

    @staticmethod
    def _download_archive(url, temporary_directory):
        from gallery_dl import config, job
        from mangafire.downloader import GalleryDLArchiveNotFoundError

        config.clear()
        config.set(("extractor",), "base-directory", str(temporary_directory))
        config.set(("extractor",), "postprocessors", [{"name": "zip", "extension": "cbz"}])
        config.set(("extractor",), "sleep-request", [0.4, 1.0])
        config.set(("extractor",), "retries", 2)
        codigo = job.DownloadJob(url).run()
        if codigo != 0:
            raise GalleryDLDownloadError(url=url, returncode=codigo)
        archivos = sorted(Path(temporary_directory).rglob("*.cbz"))
        if len(archivos) != 1:
            raise GalleryDLArchiveNotFoundError(url)
        return archivos[0]


def _error_http(error: requests.RequestException) -> FuenteNoDisponible:
    codigo = getattr(getattr(error, "response", None), "status_code", None)
    if codigo in CODIGOS_BLOQUEO:
        return FuenteBloqueada(f"MangaFire nos bloquea (HTTP {codigo})")
    return FuenteNoDisponible(f"MangaFire: {error}")


class MangaFire(Fuente):
    nombre = "mangafire"
    dominios = ("mangafire.to",)
    pausa = (30.0, 60.0)        # muy prudente: nos bloqueó una vez (15-dic-2026)
    cachear_lista = True        # listar una serie son muchas peticiones: no repetirlo cada hora

    def __init__(self, api: MangaFireAPI | None = None, descargador=None):
        # Se pueden inyectar versiones falsas en las pruebas.
        self._api = api
        self._descargador = descargador

    @property
    def api(self) -> MangaFireAPI:
        if self._api is None:
            self._api = MangaFireAPI()
            _espaciar(self._api.session, SEPARACION_API)
        return self._api

    @property
    def descargador(self) -> GalleryDLDownloader:
        if self._descargador is None:
            self._descargador = _DescargadorPrudente()
        return self._descargador

    def disponible(self) -> bool:
        """Una sola petición a la portada (falla en ~15 s como mucho).

        - Responde bien (200 y página normal): disponible.
        - 403/429 o página de bloqueo de Cloudflare: NO disponible y `bloqueada` = True
          (nos ha bloqueado: no hay que insistir).
        - Cualquier otra cosa (5xx, no conecta: caídas, bloqueos de LaLiga): no disponible.
        """
        self.bloqueada = False
        try:
            respuesta = requests.get(
                URL_PORTADA, headers={"User-Agent": USER_AGENT}, timeout=(5, 10)
            )
        except requests.RequestException:
            return False
        if parece_bloqueo(respuesta.status_code, respuesta.text):
            self.bloqueada = True
            return False
        return respuesta.status_code == 200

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
            raise _error_http(error) from error
        except GalleryDLDownloadError as error:
            # gallery-dl no dice POR QUÉ falló (código 4 = algún error HTTP). Puede ser un
            # capítulo roto... o que nos acaban de bloquear: se comprueba con una petición.
            if not self.disponible():
                if self.bloqueada:
                    raise FuenteBloqueada("MangaFire nos bloquea") from error
                raise FuenteNoDisponible("MangaFire dejó de responder") from error
            raise CapituloNoDescargable(
                f"la web funciona pero este capítulo no se deja bajar (gallery-dl código {error.returncode})"
            ) from error

    def titulo(self, url: str) -> str:
        try:
            return self.api.get_manga(parse_manga_id(url)).title
        except requests.RequestException as error:
            raise _error_http(error) from error

    def listar_por_url(self, url: str) -> list[Version]:
        """Como listar_versiones, pero sin necesitar una Serie (lo usa `add`)."""
        manga_id = parse_manga_id(url)
        try:
            capitulos = self.api.get_chapters(manga_id, language=None)
        except requests.RequestException as error:
            raise _error_http(error) from error
        return [
            Version(float(c.number), c.language, c.type == "official", self.nombre, str(c.id), c.name or "")
            for c in capitulos
        ]
