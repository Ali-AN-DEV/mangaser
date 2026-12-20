"""Fuentes enchufables: MangaDex, elegir fuentes, varias a la vez, y que una no estropee a otra."""

from __future__ import annotations

import os
import unittest
import zipfile
from unittest import mock

from ayuda import FuenteFalsa, carpeta_temporal, config, v

import mangaser.avisos as avisos
import mangaser.fuentes as F
from mangaser.config import ConfigError, desde_dict
from mangaser.estado import Estado
from mangaser.fuentes.base import CapituloNoDescargable, FuenteBloqueada, FuenteNoDisponible
from mangaser.fuentes.mangadex import MangaDex, id_de_url, interpretar_feed
from mangaser.modelos import Version


# -- MangaDex (sin red) ------------------------------------------------------------------

def capitulo(id_, numero, idioma="es-la", paginas=20, externo=None, titulo=""):
    return {"id": id_, "type": "chapter",
            "attributes": {"chapter": numero, "translatedLanguage": idioma, "pages": paginas,
                           "externalUrl": externo, "title": titulo}}


class Respuesta:
    def __init__(self, codigo=200, datos=None, contenido=b"img"):
        self.status_code, self._datos, self.content = codigo, datos or {}, contenido

    def json(self):
        return self._datos


class TestMangaDex(unittest.TestCase):
    def test_interpretar_feed(self):
        versiones = interpretar_feed([
            capitulo("a", "1"), capitulo("b", "1.5", "en"),
            capitulo("c", "2", externo="https://mangaplus.shueisha.co.jp/x"),   # enlace oficial: no se baja
            capitulo("d", "3", paginas=0),                                       # sin páginas
            capitulo("e", None),                                                 # oneshot sin número
        ])
        self.assertEqual([(x.numero, x.idioma, x.fuente, x.oficial) for x in versiones],
                         [(1.0, "es-la", "mangadex", False), (1.5, "en", "mangadex", False)])

    def test_id_de_url(self):
        self.assertEqual(id_de_url("https://mangadex.org/title/9a414441-bbad-43f1-a3a7-dc262ca790a3/orv"),
                         "9a414441-bbad-43f1-a3a7-dc262ca790a3")

    def fuente(self, respuestas):
        sesion = mock.Mock()
        sesion.headers = {}
        sesion.get.side_effect = respuestas
        esperas = []
        return MangaDex(sesion=sesion, dormir=esperas.append), sesion, esperas

    def test_listar_en_paginas_y_despacio(self):
        pagina1 = Respuesta(datos={"data": [capitulo(str(i), str(i)) for i in range(500)], "total": 501})
        pagina2 = Respuesta(datos={"data": [capitulo("x", "500")], "total": 501})
        md, sesion, esperas = self.fuente([pagina1, pagina2])
        serie = config(mangadex="m-1").series[0]
        self.assertEqual(len(md.listar_versiones(serie)), 501)
        self.assertEqual(sesion.get.call_count, 2)
        self.assertEqual(len(esperas), 1)                           # separación entre peticiones
        self.assertTrue(sesion.get.call_args_list[0][0][0].endswith("/manga/m-1/feed"))
        self.assertIn("mangaser", sesion.headers["User-Agent"])     # MangaDex pide un UA propio

    def test_descargar_un_capitulo(self):
        servidor = Respuesta(datos={"baseUrl": "https://nodo", "chapter": {"hash": "h", "data": ["1.png", "2.png"]}})
        md, sesion, esperas = self.fuente([servidor, Respuesta(contenido=b"p1"), Respuesta(contenido=b"p2")])
        destino = carpeta_temporal() / "c.cbz"
        md.descargar(config().series[0], Version(1, "es-la", False, "mangadex", "cap-1"), destino)
        with zipfile.ZipFile(destino) as z:
            self.assertEqual(z.namelist(), ["001.png", "002.png"])
            self.assertEqual(z.read("002.png"), b"p2")
        self.assertEqual(sesion.get.call_args_list[2][0][0], "https://nodo/data/h/2.png")

    def test_errores(self):
        serie = config(mangadex="m").series[0]
        md, *_ = self.fuente([Respuesta(429)])
        with self.assertRaises(FuenteBloqueada):
            md.listar_versiones(serie)
        md, *_ = self.fuente([Respuesta(404)])
        with self.assertRaises(FuenteNoDisponible):                  # serie inexistente al listar
            md.listar_versiones(serie)
        md, *_ = self.fuente([Respuesta(404)])
        with self.assertRaises(CapituloNoDescargable):               # capítulo inexistente
            md.descargar(serie, Version(1, "en", False, "mangadex", "x"), carpeta_temporal() / "c.cbz")
        md, *_ = self.fuente([Respuesta(502)])
        with self.assertRaises(FuenteNoDisponible):
            md.listar_versiones(serie)

    def test_sirve_para(self):
        md = MangaDex(sesion=mock.Mock(headers={}))
        self.assertTrue(md.sirve_para(config(mangadex="abc").series[0]))
        self.assertFalse(md.sirve_para(config().series[0]))         # sin ID ni URL de MangaDex


# -- Elegir fuentes ------------------------------------------------------------------------

class Falsa(FuenteFalsa):
    """Fuente falsa con nombre propio, que solo sirve si se le dice."""

    def __init__(self, nombre, versiones=(), sirve=True, **kw):
        super().__init__(versiones, **kw)
        self.nombre, self._sirve = nombre, sirve

    def sirve_para(self, serie):
        return self._sirve


class Registro(unittest.TestCase):
    def setUp(self):
        self._antes = dict(F._creadas)

    def tearDown(self):
        F._creadas.clear()
        F._creadas.update(self._antes)

    def poner(self, **fuentes):
        F._creadas.update(fuentes)


class TestElegir(Registro):
    def test_orden_y_filtros(self):
        self.poner(mangafire=Falsa("mangafire"), mangadex=Falsa("mangadex"))
        serie = config().series[0]
        self.assertEqual([f.nombre for f in F.de_la_serie(serie, ("mangadex", "mangafire"))],
                         ["mangadex", "mangafire"])
        solo = config(fuentes=["mangadex"]).series[0]
        self.assertEqual([f.nombre for f in F.de_la_serie(solo, ("mangafire", "mangadex"))], ["mangadex"])
        self.poner(mangadex=Falsa("mangadex", sirve=False))
        self.assertEqual([f.nombre for f in F.de_la_serie(serie, ("mangafire", "mangadex"))], ["mangafire"])

    def test_la_linea_de_la_serie_manda(self):
        self.poner(mangafire=Falsa("mangafire"), mangadex=Falsa("mangadex"))
        solo = config(fuentes=["mangadex"]).series[0]
        self.assertEqual([f.nombre for f in F.de_la_serie(solo, ("mangafire",))], ["mangadex"])

    def test_url_de_mangadex(self):
        self.assertEqual(F.para_url("https://mangadex.org/title/abc").nombre, "mangadex")
        with self.assertRaises(F.FuenteDesconocida):
            F.para_url("https://otra.web/title/x")


class TestConfigFuentes(unittest.TestCase):
    def cargar(self, **extra):
        datos = {"general": {"biblioteca": "/tmp"},
                 "serie": [{"nombre": "X", "carpeta": "X", "url": "https://mangafire.to/title/x",
                            **extra.pop("serie", {})}]}
        datos.update(extra)
        return desde_dict(datos)

    def test_por_defecto_solo_mangafire(self):
        c = self.cargar()
        self.assertEqual(c.fuentes, ("mangafire",))
        self.assertEqual((c.series[0].fuentes, c.series[0].idioma), ((), ""))

    def test_activas_y_por_serie(self):
        c = self.cargar(fuentes={"activas": ["mangadex", "mangafire"]},
                        serie={"fuentes": ["mangadex"], "idioma": "en"})
        self.assertEqual(c.fuentes, ("mangadex", "mangafire"))
        self.assertEqual((c.series[0].fuentes, c.series[0].idioma), (("mangadex",), "en"))
        self.assertEqual(self.cargar(serie={"idioma": "es-la"}).series[0].idioma, "es")

    def test_errores_claros(self):
        for extra, texto in [({"fuentes": {"activas": ["mangapark"]}}, "no conozco mangapark"),
                             ({"fuentes": {"activas": []}}, "lista de nombres"),
                             ({"fuentes": {"otra": 1}}, "otra"),
                             ({"serie": {"fuentes": "mangadex"}}, "lista de nombres"),
                             ({"serie": {"idioma": "fr"}}, "no está en los idiomas del perfil")]:
            with self.subTest(extra=extra), self.assertRaises(ConfigError) as e:
                self.cargar(**extra)
            self.assertIn(texto, str(e.exception))


# -- Varias fuentes de principio a fin --------------------------------------------------------

class TestVariasFuentes(Registro):
    def preparar(self, linea_serie="", fuentes_activas='activas = ["mangafire", "mangadex"]'):
        self.dir = carpeta_temporal()
        self.bib = self.dir / "M"
        self.bib.mkdir()
        self.config = self.dir / "series.toml"
        self.config.write_text(
            f'[general]\nbiblioteca = "{self.bib}"\ndatos = "{self.dir}/d"\npapelera = "{self.dir}/p"\n'
            f'copias = "{self.dir}/c"\n[fuentes]\n{fuentes_activas}\n'
            f'[[serie]]\nnombre = "REAL"\ncarpeta = "REAL"\nurl = "https://mangafire.to/title/ro4y-real"\n'
            f'seguir = "todo"\norganizar = "capitulos"\nmangadex = "md-real"\n{linea_serie}')
        env = self.dir / ".env"
        env.write_text("")
        os.chmod(env, 0o600)

    def main(self, *args):
        from mangaser.cli import main
        self.salida = []
        with mock.patch.object(avisos, "komga_escanear", lambda *a: None), \
             mock.patch.object(avisos, "discord_enviar", lambda w, t: None), \
             mock.patch.object(avisos, "kuma_latido", lambda *a: None), \
             mock.patch("builtins.print", lambda *a, **k: self.salida.append(" ".join(map(str, a)))):
            return main(["--config", str(self.config), *args])

    def estado(self):
        return Estado.cargar(self.dir / "d" / "estado.json")

    def test_junta_las_dos_y_descarga_cada_una_de_la_suya(self):
        mf = Falsa("mangafire", [v(n, "en", True) for n in range(1, 11)])
        md = Falsa("mangadex", [v(n, "es-la") for n in range(1, 11)])
        self.poner(mangafire=mf, mangadex=md)
        self.preparar()
        self.assertEqual(self.main("run"), 0)
        self.assertEqual(len(md.descargados), 10)                  # español: 100 % ≥ 80 %
        self.assertEqual(mf.descargados, [])
        fichas = self.estado().capitulos("real")
        self.assertEqual({f["fuente"] for f in fichas.values()}, {"mangadex"})

    def test_si_una_falla_no_se_planifica_con_datos_a_medias(self):
        mf = Falsa("mangafire", caida=True)
        md = Falsa("mangadex", [v(n, "es-la") for n in range(1, 11)])
        self.poner(mangafire=mf, mangadex=md)
        self.preparar()
        self.assertEqual(self.main("run"), 3)
        self.assertEqual(md.descargados, [])
        self.assertTrue(any("datos a medias" in linea for linea in self.salida))

    def test_solo_mangadex_para_una_serie_mientras_mangafire_esta_roto(self):
        mf = Falsa("mangafire", caida=True)
        md = Falsa("mangadex", [v(n, "es-la") for n in range(1, 6)])
        self.poner(mangafire=mf, mangadex=md)
        self.preparar('fuentes = ["mangadex"]')
        with mock.patch.object(mf, "disponible", side_effect=AssertionError("¡tocó MangaFire!")):
            self.assertEqual(self.main("run"), 0)
        self.assertEqual(len(md.descargados), 5)

    def test_sin_fuentes_activas_que_sirvan(self):
        self.poner(mangafire=Falsa("mangafire", sirve=False), mangadex=Falsa("mangadex", sirve=False))
        self.preparar()
        self.main("check")
        self.assertTrue(any("ninguna de las fuentes activas" in linea for linea in self.salida))

    def test_por_defecto_mangadex_no_se_usa(self):
        mf = Falsa("mangafire", [v(n, "en", True) for n in range(1, 4)])
        md = Falsa("mangadex", [v(n, "es-la") for n in range(1, 4)])
        self.poner(mangafire=mf, mangadex=md)
        self.preparar(fuentes_activas="")                          # sin [fuentes] activas
        self.config.write_text(self.config.read_text().replace("[fuentes]\n", ""))
        self.assertEqual(self.main("run"), 0)
        self.assertEqual((len(mf.descargados), md.descargados), (3, []))

    def test_idioma_fijo_manda_sobre_la_regla(self):
        mf = Falsa("mangafire", [v(n, "en", True) for n in range(1, 6)])
        md = Falsa("mangadex", [v(n, "es-la") for n in range(1, 6)])
        self.poner(mangafire=mf, mangadex=md)
        self.preparar('idioma = "en"')
        self.main("run")
        self.assertEqual((len(mf.descargados), md.descargados), (5, []))

    def test_bloqueo_y_tope_son_de_cada_fuente(self):
        mf = Falsa("mangafire", [v(n, "en", True) for n in range(1, 4)])
        md = Falsa("mangadex", [v(n, "es-la") for n in range(1, 4)], bloquea_en=2)
        self.poner(mangafire=mf, mangadex=md)
        self.preparar()
        self.assertEqual(self.main("run"), 3)
        estado = self.estado()
        self.assertIsNotNone(estado.bloqueo("mangadex"))
        self.assertIsNone(estado.bloqueo("mangafire"))
        self.assertEqual((estado.descargas_hoy("mangadex"), estado.descargas_hoy("mangafire")), (2, 0))


class TestReutilizar(unittest.TestCase):
    def test_el_suelto_se_reutiliza_aunque_cambie_su_identificador(self):
        # MangaFire cambió sus identificadores (dic-2026): no hay que volver a bajar nada.
        from mangaser.ejecutor import _reutilizable
        estado = Estado.cargar(carpeta_temporal() / "e.json")
        estado.registrar_capitulo("ichi-the-witch", "80", {"idioma": "en", "oficial": True,
                                                           "id_fuente": "9308106", "archivo": "I/80.cbz"})
        serie = config().series[0]
        self.assertEqual(_reutilizable(serie, Version(80, "en", True, "mangafire", "q0v04yd"), estado), "I/80.cbz")
        self.assertIsNone(_reutilizable(serie, Version(80, "es-la", False, "mangadex", "x"), estado))


if __name__ == "__main__":
    unittest.main()
