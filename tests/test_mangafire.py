"""La fuente MangaFire de verdad (sin red): ¿distingue un bloqueo de una caída?"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import ayuda  # noqa: F401  (pausas a cero)
import requests
from mangafire.downloader import GalleryDLDownloadError

import mangaser.fuentes.mangafire as mf
from mangaser.fuentes.base import FuenteBloqueada, FuenteNoDisponible
from mangaser.modelos import Version


class Respuesta:
    def __init__(self, codigo, texto=""):
        self.status_code = codigo
        self.text = texto

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


PAGINA_BLOQUEO = "<title>Attention Required! | Cloudflare</title> Sorry, you have been blocked"


class TestDisponible(unittest.TestCase):
    def comprobar(self, respuesta):
        fuente = mf.MangaFire()
        with mock.patch.object(mf.requests, "get", return_value=respuesta):
            return fuente.disponible(), fuente.bloqueada

    def test_casos(self):
        self.assertEqual(self.comprobar(Respuesta(200, "<html>MangaFire</html>")), (True, False))
        self.assertEqual(self.comprobar(Respuesta(403, PAGINA_BLOQUEO)), (False, True))   # lo del 15-dic
        self.assertEqual(self.comprobar(Respuesta(429)), (False, True))
        self.assertEqual(self.comprobar(Respuesta(200, "Just a moment...")), (False, True))
        self.assertEqual(self.comprobar(Respuesta(521)), (False, False))                  # LaLiga / caída

    def test_sin_conexion(self):
        fuente = mf.MangaFire()
        with mock.patch.object(mf.requests, "get", side_effect=requests.ConnectionError()):
            self.assertEqual((fuente.disponible(), fuente.bloqueada), (False, False))


class TestErrores(unittest.TestCase):
    def test_listar_con_403_es_bloqueo(self):
        api = mock.Mock()
        api.get_chapters.side_effect = requests.HTTPError("403", response=Respuesta(403))
        with self.assertRaises(FuenteBloqueada):
            mf.MangaFire(api=api).listar_por_url("https://mangafire.to/title/ro4y-real")

    def test_listar_con_500_es_caida(self):
        api = mock.Mock()
        api.get_chapters.side_effect = requests.HTTPError("502", response=Respuesta(502))
        with self.assertRaises(FuenteNoDisponible) as e:
            mf.MangaFire(api=api).listar_por_url("https://mangafire.to/title/ro4y-real")
        self.assertNotIsInstance(e.exception, FuenteBloqueada)

    def descargar(self, portada):
        descargador = mock.Mock()
        descargador.download.side_effect = GalleryDLDownloadError("https://x", 4)
        fuente = mf.MangaFire(descargador=descargador)
        serie = ayuda.config().series[0]
        with mock.patch.object(mf.requests, "get", return_value=portada):
            fuente.descargar(serie, Version(1, "en", True, "mangafire", "7564975"), Path("/tmp/x.cbz"))

    def test_error_de_gallery_dl_con_bloqueo(self):
        # Lo que pasó: "gallery-dl exited with code 4" x 389, estando bloqueados.
        with self.assertRaises(FuenteBloqueada):
            self.descargar(Respuesta(403, PAGINA_BLOQUEO))

    def test_error_de_gallery_dl_con_la_web_bien_es_un_capitulo_roto(self):
        from mangaser.fuentes.base import CapituloNoDescargable
        with self.assertRaises(CapituloNoDescargable):
            self.descargar(Respuesta(200, "<html>ok</html>"))


class TestEspaciado(unittest.TestCase):
    def test_las_peticiones_a_la_api_van_separadas(self):
        esperas = []
        sesion = mock.Mock()
        sesion.request = mock.Mock(return_value="ok")
        mf._espaciar(sesion, 2.0, dormir=esperas.append)
        for _ in range(3):
            sesion.request("GET", "https://mangafire.to/api/x")
        self.assertEqual(len(esperas), 2)
        self.assertTrue(all(1.9 < e <= 2.0 for e in esperas))


class TestDescargadorPrudente(unittest.TestCase):
    def test_configura_pausas_en_gallery_dl(self):
        from gallery_dl import config
        with mock.patch("gallery_dl.job.DownloadJob") as trabajo:
            trabajo.return_value.run.return_value = 4
            with self.assertRaises(GalleryDLDownloadError):
                mf._DescargadorPrudente._download_archive("https://x", "/tmp")
        self.assertEqual(config.get(("extractor",), "sleep-request"), [0.4, 1.0])
        self.assertEqual(config.get(("extractor",), "retries"), 2)


if __name__ == "__main__":
    unittest.main()
