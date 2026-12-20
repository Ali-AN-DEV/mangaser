"""Fuente MangaDex: su API pública y documentada (https://api.mangadex.org/docs).

Por qué es una buena fuente: la API es oficial, estable y publica sus límites (unas
5 peticiones por segundo por IP; quien sigue tras un 429 acaba bloqueado). Aquí se va
mucho más despacio: peticiones a la API separadas al menos SEPARACION_API, imágenes con
una pausa entre una y otra, y 15–30 s entre capítulos (lo pone el ejecutor).

Qué no tiene: las series con licencia oficial (la propia MangaDex las retira). Sus
capítulos son traducciones de grupos de aficionados, así que se marcan como no oficiales.

Qué necesita: el ID de MangaDex de la serie (`mangadex = "…"`, que `mangaser add` ya
rellena solo) o una URL https://mangadex.org/title/<ID>.
"""

from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .. import USER_AGENT
from ..modelos import Serie, Version
from .base import CapituloNoDescargable, Fuente, FuenteBloqueada, FuenteNoDisponible

API = "https://api.mangadex.org"
SEPARACION_API = 1.0          # s entre peticiones a la API (su límite: ~5 por segundo)
PAUSA_IMAGEN = 0.3            # s entre imagen e imagen de un capítulo
POR_PAGINA = 500              # capítulos por petición al listar (el máximo de la API)
CLASIFICACIONES = ("safe", "suggestive", "erotica")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def id_de_url(url: str) -> str:
    """https://mangadex.org/title/<uuid>/nombre -> <uuid>."""
    encontrado = _UUID.search(urlsplit(url).path)
    if not encontrado:
        raise ValueError(f"No veo el ID de MangaDex en {url}")
    return encontrado.group(0)


def interpretar_feed(datos: list[dict]) -> list[Version]:
    """Capítulos del feed -> versiones. Se descartan los que no se pueden bajar desde
    MangaDex (enlaces externos a webs oficiales, o sin páginas) y los sin número."""
    versiones = []
    for capitulo in datos:
        a = capitulo.get("attributes", {})
        if a.get("externalUrl") or not a.get("pages"):
            continue
        try:
            numero = float(a.get("chapter"))
        except (TypeError, ValueError):
            continue                                    # oneshots sin número
        versiones.append(Version(numero, a.get("translatedLanguage") or "", False, "mangadex",
                                 capitulo["id"], a.get("title") or ""))
    return versiones


class MangaDex(Fuente):
    nombre = "mangadex"
    dominios = ("mangadex.org",)
    pausa = (15.0, 30.0)
    cachear_lista = True

    def __init__(self, sesion: requests.Session | None = None, dormir=time.sleep):
        self.sesion = sesion or requests.Session()
        self.sesion.headers.setdefault("User-Agent", USER_AGENT)   # MangaDex pide un UA propio
        self.dormir = dormir
        self._ultima = 0.0

    # -- Peticiones ---------------------------------------------------------------

    def _api(self, ruta: str, **params) -> dict:
        espera = SEPARACION_API - (time.monotonic() - self._ultima)
        if espera > 0:
            self.dormir(espera)
        self._ultima = time.monotonic()
        try:
            respuesta = self.sesion.get(f"{API}{ruta}", params=params, timeout=(5, 30))
        except requests.RequestException as error:
            raise FuenteNoDisponible(f"MangaDex: {error}") from error
        _comprobar(respuesta)
        return respuesta.json()

    # -- Fuente ---------------------------------------------------------------

    def sirve_para(self, serie: Serie) -> bool:
        return bool(serie.mangadex) or super().sirve_para(serie)

    def disponible(self) -> bool:
        self.bloqueada = False
        try:
            respuesta = self.sesion.get(f"{API}/ping", timeout=(5, 10))
        except requests.RequestException:
            return False
        if respuesta.status_code in (403, 429):
            self.bloqueada = True
            return False
        return respuesta.status_code == 200

    def listar_versiones(self, serie: Serie) -> list[Version]:
        return self._listar(serie.mangadex or id_de_url(serie.url))

    def listar_por_url(self, url: str) -> list[Version]:
        return self._listar(id_de_url(url))

    def _listar(self, manga_id: str) -> list[Version]:
        versiones, desplazamiento = [], 0
        while True:
            try:
                    datos = self._api(f"/manga/{manga_id}/feed", limit=POR_PAGINA, offset=desplazamiento,
                                  includeExternalUrl=0, **{"contentRating[]": list(CLASIFICACIONES),
                                                           "order[chapter]": "asc"})
            except CapituloNoDescargable as error:   # 404 al listar = el ID de la serie no existe
                raise FuenteNoDisponible(f"MangaDex no encuentra la serie {manga_id}: {error}") from error
            versiones += interpretar_feed(datos.get("data", []))
            desplazamiento += POR_PAGINA
            if desplazamiento >= datos.get("total", 0):
                return versiones

    def titulo(self, url: str) -> str:
        datos = self._api(f"/manga/{id_de_url(url)}").get("data", {}).get("attributes", {})
        titulos = datos.get("title", {})
        return titulos.get("en") or next(iter(titulos.values()), "")

    def descargar(self, serie: Serie, version: Version, destino: Path) -> None:
        servidor = self._api(f"/at-home/server/{version.id_fuente}")
        base, capitulo = servidor.get("baseUrl"), servidor.get("chapter", {})
        archivos = capitulo.get("data") or []
        if not base or not archivos:
            raise CapituloNoDescargable("MangaDex no da las páginas de este capítulo")
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_name(destino.name + ".part")
        try:
            with zipfile.ZipFile(temporal, "w", zipfile.ZIP_STORED) as cbz:
                for indice, archivo in enumerate(archivos, 1):
                    if indice > 1:
                        self.dormir(PAUSA_IMAGEN)
                    try:
                        imagen = self.sesion.get(f"{base}/data/{capitulo['hash']}/{archivo}", timeout=(5, 60))
                    except requests.RequestException as error:
                        raise FuenteNoDisponible(f"MangaDex: {error}") from error
                    _comprobar(imagen)
                    extension = Path(archivo).suffix or ".jpg"
                    cbz.writestr(f"{indice:03d}{extension}", imagen.content)
            temporal.replace(destino)
        finally:
            temporal.unlink(missing_ok=True)


def _comprobar(respuesta) -> None:
    codigo = respuesta.status_code
    if codigo in (403, 429):
        raise FuenteBloqueada(f"MangaDex nos frena (HTTP {codigo})")
    if codigo == 404:
        raise CapituloNoDescargable("MangaDex: no encontrado (404)")
    if codigo >= 500:
        raise FuenteNoDisponible(f"MangaDex no responde bien (HTTP {codigo})")
    if codigo >= 400:
        raise CapituloNoDescargable(f"MangaDex: HTTP {codigo}")
