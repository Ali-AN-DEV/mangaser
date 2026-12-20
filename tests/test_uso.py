"""Pruebas de uso de principio a fin (comandos completos), con los casos reales vistos."""

from __future__ import annotations

import os
import unittest
import zipfile
from unittest import mock

from ayuda import FuenteFalsa, carpeta_temporal, v

import mangaser.avisos as avisos
from mangaser.alta import elegir_ficha
from mangaser.avisos import resumen
from mangaser.estado import Estado
from mangaser.mangadex import FichaMangaDex


def cbz(ruta, paginas=3, titulo=""):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ruta, "w") as z:
        for i in range(paginas):
            z.writestr(f"{i:03d}.jpg", b"x")
        z.writestr("ComicInfo.xml", f"<ComicInfo><Title>{titulo}</Title><Series>S</Series></ComicInfo>")


class Escenario(unittest.TestCase):
    """Una biblioteca de verdad en una carpeta temporal y una fuente falsa."""

    def preparar(self, versiones=(), series='nombre = "Ichi the Witch"\ncarpeta = "Ichi"\n'
                 'url = "https://mangafire.to/title/x-ichi"\nseguir = "todo"\norganizar = "capitulos"\n', **falsa):
        import mangaser.fuentes as F
        self.dir = carpeta_temporal()
        self.bib = self.dir / "M"
        self.bib.mkdir()
        self.config = self.dir / "series.toml"
        self.config.write_text(
            f'[general]\nbiblioteca = "{self.bib}"\ndatos = "{self.dir}/d"\npapelera = "{self.dir}/p"\n'
            f'copias = "{self.dir}/c"\n[[serie]]\n{series}')
        env = self.dir / ".env"
        env.write_text("DISCORD_WEBHOOK=https://d/x\nKUMA_PUSH=http://kuma/api/push/T\n")
        os.chmod(env, 0o600)
        self.fuente = FuenteFalsa(versiones, **falsa)
        self.fuente.nombre = "mangafire"
        F._creadas["mangafire.to"] = self.fuente

    def main(self, *args):
        from mangaser.cli import main
        self.llamadas = {"discord": [], "kuma": []}
        self.salida = []
        with mock.patch.object(avisos, "komga_escanear", lambda *a: None), \
             mock.patch.object(avisos, "discord_enviar", lambda w, t: self.llamadas["discord"].append(t)), \
             mock.patch.object(avisos, "kuma_latido", lambda p, ok, m: self.llamadas["kuma"].append((ok, m))), \
             mock.patch("builtins.print", lambda *a, **k: self.salida.append(" ".join(map(str, a)))):
            return main(["--config", str(self.config), *args])

    def estado(self):
        return Estado.cargar(self.dir / "d" / "estado.json")


class TestBloqueoDePrincipioAFin(Escenario):
    def test_bloqueo_avisa_una_vez_y_no_vuelve_a_tocar_la_fuente(self):
        self.preparar([v(n) for n in range(1, 11)], bloquea_en=4)
        self.assertEqual(self.main("run"), 3)
        self.assertEqual(self.fuente.descargados, [1.0, 2.0, 3.0])
        self.assertEqual(len(self.llamadas["discord"]), 2)               # lo hecho + el bloqueo
        self.assertIn("bloqueado", self.llamadas["discord"][-1])
        self.assertEqual(self.llamadas["kuma"][-1][0], False)            # Kuma en rojo

        # Una hora después (el timer): ni una petición, ni otro aviso.
        self.fuente.bloquea_en = None
        with mock.patch.object(self.fuente, "disponible", side_effect=AssertionError("¡la tocó!")), \
             mock.patch.object(self.fuente, "listar_por_url", side_effect=AssertionError("¡la tocó!")):
            self.assertEqual(self.main("run"), 3)
            self.assertEqual(self.main("check"), 3)
            self.assertEqual(self.main("add", "https://mangafire.to/title/y-otra", "--si"), 3)
        self.assertEqual(self.llamadas["discord"], [])
        self.assertTrue(any("no lo toco hasta" in linea for linea in self.salida))

    def test_pasado_el_bloqueo_sigue_donde_iba(self):
        self.preparar([v(n) for n in range(1, 11)], bloquea_en=4)
        self.main("run")
        estado = self.estado()
        estado.datos["fuentes"]["mangafire"]["bloqueada_hasta"] = "2000-01-01T00:00:00"
        estado.guardar()
        self.fuente.bloquea_en = None
        self.assertEqual(self.main("run"), 0)
        self.assertEqual(sorted(self.estado().capitulos("ichi-the-witch"), key=float),
                         [str(n) for n in range(1, 11)])

    def test_la_portada_bloqueada_tambien_cuenta(self):
        # disponible() ve la página de Cloudflare: se apunta el bloqueo sin descargar nada.
        self.preparar([v(1)])
        def bloqueada():
            self.fuente.bloqueada = True
            return False
        with mock.patch.object(self.fuente, "disponible", side_effect=bloqueada):
            self.assertEqual(self.main("run"), 3)
        self.assertIsNotNone(self.estado().bloqueo("mangafire"))
        self.assertEqual(self.fuente.descargados, [])


class TestReparar(Escenario):
    """Lo que dejó la primera importación real, arreglado sin conexión."""

    def preparar_biblioteca(self):
        self.preparar(series=(
            'nombre = "Ichi the Witch"\ncarpeta = "Ichi"\nurl = "https://mangafire.to/title/x-ichi"\n'
            'seguir = "todo"\n'
            '[[serie]]\nnombre = "NANA"\ncarpeta = "NANA"\nurl = "https://mangafire.to/title/y-nana"\n'
            'seguir = "todo"\n'))
        estado = self.estado()

        def suelto(serie, carpeta, numero, paginas, titulo, id_):
            relativo = f"{carpeta}/{carpeta} - Ch. {numero:03d}.cbz"
            cbz(self.bib / relativo, paginas, titulo)
            estado.registrar_capitulo(serie, str(numero), {"idioma": "en", "oficial": True, "id_fuente": id_,
                                                          "archivo": relativo, "paginas": paginas})
        cbz(self.bib / "Ichi" / "Ichi - Volume 01.cbz", 164)
        estado.registrar_tomo("ichi-the-witch", 1, {"capitulos": [1.0], "archivo": "Ichi/Ichi - Volume 01.cbz"})
        suelto("ichi-the-witch", "Ichi", 0, 179, "Volume 1", "i0")
        for n in range(80, 90):
            suelto("ichi-the-witch", "Ichi", n, 1 if n == 87 else 19,
                   {80: "th Hunt: Traitor", 81: "st Hunt: Put Up"}.get(n, "Exchange of Blows"), f"i{n}")
        cbz(self.bib / "NANA" / "NANA - Volume 03.cbz", 200)
        suelto("nana", "NANA", 0, 181, "Volume 1", "n0")
        estado.guardar()

    def test_los_casos_reales(self):
        self.preparar_biblioteca()
        self.assertEqual(self.main("reparar", "--si"), 0)
        texto = "\n".join(self.salida)
        self.assertIn("pasa a ser el tomo 1", texto)                         # NANA
        self.assertIn("ya tienes el tomo 1", texto)                          # Ichi
        self.assertIn("versión rota", texto)                                 # Ichi 87

        ichi = sorted(p.name for p in (self.bib / "Ichi").iterdir())
        self.assertNotIn("Ichi - Ch. 000.cbz", ichi)
        self.assertNotIn("Ichi - Ch. 087.cbz", ichi)
        self.assertTrue((self.bib / "NANA" / "NANA - Volume 01.cbz").exists())
        self.assertFalse((self.bib / "NANA" / "NANA - Ch. 000.cbz").exists())
        with zipfile.ZipFile(self.bib / "Ichi" / "Ichi - Ch. 080.cbz") as z:
            self.assertIn("<Title>80th Hunt: Traitor</Title>", z.read("ComicInfo.xml").decode())
        with zipfile.ZipFile(self.bib / "NANA" / "NANA - Volume 01.cbz") as z:
            info = z.read("ComicInfo.xml").decode()
            self.assertIn("<Volume>1</Volume>", info)
            self.assertEqual(len([n for n in z.namelist() if n.endswith(".jpg")]), 181)

        estado = self.estado()
        self.assertEqual(set(estado.rechazadas("ichi-the-witch")), {"i0", "i87"})
        self.assertIn("1", estado.tomos("nana"))
        self.assertEqual(len(list((self.dir / "p").rglob("*.cbz"))), 3)    # nada borrado: papelera

        # Repetirlo no hace nada más.
        self.assertEqual(self.main("reparar", "--si"), 0)
        self.assertIn("no hay nada que reparar", "\n".join(self.salida))


class TestDiscord(unittest.TestCase):
    def test_resumen_corto_y_sin_enlaces(self):
        fallos = [f"descargar cap. {n} (en oficial): gallery-dl exited with code 4 for URL: "
                  f"https://mangafire.to/title/90nm-nanaa/chapter/{n}" for n in range(389)]
        texto = resumen({"Fairy Tail": [f"tomo {n}: ..." for n in range(1, 26)]}, fallos, 0)
        self.assertNotIn("http", texto)
        self.assertIn("… y 17 más", texto)
        self.assertIn("… y 384 más", texto)
        self.assertLess(len(texto), 1900)


class TestBusquedaMangaDex(unittest.TestCase):
    def test_orv_no_coge_la_book_version(self):
        # Datos reales de la búsqueda "omniscient reader" en MangaDex (16/12/2026).
        candidatas = [
            FichaMangaDex("46392cb3", "Omniscient Reader's Viewpoint (Book Version)",
                          ("Omniscient Reader",), "ongoing", "ko"),
            FichaMangaDex("9a414441", "Jeonjijeok Dokja Sijeom",
                          ("Omniscient Reader's Viewpoint", "Omniscient Reader", "ORV"),
                          "ongoing", "ko", 119257, "n50wl4o"),
            FichaMangaDex("7cf4bacd", "Omniscient Reader's Viewpoint - Blind (Doujinshi)", (), "", "ko", None, "x"),
        ]
        elegida = elegir_ficha(candidatas, "Omniscient Reader", "omniscient-readers-viewpoint")
        self.assertEqual(elegida.id, "9a414441")

    def test_la_normal_sigue_ganando(self):
        candidatas = [FichaMangaDex("a", "Tokyo Ghoul", (), "completed", "ja", 1, "mu"),
                      FichaMangaDex("b", "Tokyo Ghoul:re", (), "completed", "ja", 2, "mu2")]
        self.assertEqual(elegir_ficha(candidatas, "Tokyo Ghoul", "tokyo-ghoul").id, "a")


if __name__ == "__main__":
    unittest.main()


class TestSeriesTerminadas(Escenario):
    def test_terminada_y_completa_no_se_consulta_en_un_mes(self):
        from mangaser.contexto import Contexto
        from mangaser.mangaupdates import Publicacion
        self.preparar([v(n, "en", True) for n in range(1, 7)], series=(
            'nombre = "Tokyo Ghoul"\ncarpeta = "TG"\nurl = "https://mangafire.to/title/511q-tokyo-ghoul"\n'
            'seguir = "todo"\norganizar = "solo_tomos"\n'))
        def ctx(serie, config, estado):
            return Contexto(reparto={"1": [1, 2, 3], "2": [4, 5, 6]}, publicacion=Publicacion(2, True),
                            tomos_existentes={int(t) for t in estado.tomos(serie.clave)})
        with mock.patch("mangaser.cli.cargar_contexto", ctx):
            self.assertEqual(self.main("run"), 0)                 # monta los dos tomos
            self.assertEqual(self.main("run"), 0)                 # nada que hacer: se marca completa
            listar = mock.patch.object(self.fuente, "listar_por_url", side_effect=AssertionError("¡la listó!"))
            with listar:
                self.assertEqual(self.main("check"), 0)
        self.assertTrue(any("terminada y completa" in linea for linea in self.salida))
