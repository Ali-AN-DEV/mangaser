"""`mangaser add`: propuesta automática y escritura segura en series.toml."""

import tomllib
import unittest
import zipfile

from mangaser.alta import anadir_a_config, bloque_toml, proponer, quitar_de_config
from mangaser.biblioteca import analizar_carpeta, buscar_carpeta, nombre_carpeta
from mangaser.config import ConfigError, cargar, desde_dict
from mangaser.mangadex import FichaMangaDex, interpretar_busqueda

from ayuda import FuenteFalsa, carpeta_temporal

JAADUGAR = FichaMangaDex(
    id="bcfe", titulo="Tenmaku no Jaadugar", otros_titulos=("A Witch's Life in Mongol",),
    estado="ongoing", idioma_original="ja", anilist=158672, mangaupdates="5ztwreu",
)
REPARTO = {str(t): [float(c) for c in range(7 * t - 6, 7 * t + 1)] for t in range(1, 7)}
REPARTO["7"] = [43.0, 44.0, 45.0, 46.0]


def cbz(ruta):
    with zipfile.ZipFile(ruta, "w") as z:
        z.writestr("001.jpg", b"x")


class TestBiblioteca(unittest.TestCase):
    def test_analizar_nombres_de_archivo(self):
        carpeta = carpeta_temporal()
        for nombre in ["X - Volume 01.cbz", "X - Vol. 2.cbz", "X v03.cbr", "X - Chapter 047.cbz",
                       "X - Ch. 15.5.cbz", "notas.txt", "raro.cbz"]:
            (carpeta / nombre).write_bytes(b"")
        c = analizar_carpeta(carpeta)
        self.assertEqual(c.tomos, {1, 2, 3})
        self.assertEqual(c.capitulos, {47.0, 15.5})
        self.assertEqual(c.otros, ["raro.cbz"])

    def test_titulo_con_v_o_c_no_engana(self):
        carpeta = carpeta_temporal()
        for nombre in ["Veil - Volume 01.cbz", "Call of the Night - Volume 05.cbz"]:
            (carpeta / nombre).write_bytes(b"")
        self.assertEqual(analizar_carpeta(carpeta).tomos, {1, 5})

    def test_buscar_carpeta_ignora_signos(self):
        biblioteca = carpeta_temporal()
        (biblioteca / "A Witch's Life in Mongol").mkdir()
        (biblioteca / "Adiós, Eri").mkdir()
        self.assertEqual(buscar_carpeta(biblioteca, ["a witchs life in mongol"]), "A Witch's Life in Mongol")
        self.assertEqual(buscar_carpeta(biblioteca, ["Adios Eri"]), "Adiós, Eri")
        self.assertIsNone(buscar_carpeta(biblioteca, ["One Piece"]))

    def test_nombre_carpeta_seguro(self):
        self.assertEqual(nombre_carpeta('Re:Zero / "Kara"?'), "Re Zero Kara")


class TestMangaDex(unittest.TestCase):
    def test_interpretar_busqueda(self):
        datos = {"data": [{"id": "bcfe", "attributes": {
            "title": {"ja-ro": "Tenmaku no Jaadugar"},
            "altTitles": [{"en": "A Witch's Life in Mongol"}, {"ja": "天幕のジャードゥーガル"}],
            "status": "ongoing", "originalLanguage": "ja",
            "links": {"al": "158672", "mu": "5ztwreu", "raw": "https://..."}}}]}
        f = interpretar_busqueda(datos)[0]
        self.assertEqual((f.id, f.titulo, f.estado, f.anilist, f.mangaupdates),
                         ("bcfe", "Tenmaku no Jaadugar", "ongoing", 158672, "5ztwreu"))
        self.assertIn("A Witch's Life in Mongol", f.otros_titulos)

    def test_links_vacios(self):
        datos = {"data": [{"id": "x", "attributes": {"title": {"en": "X"}, "links": None}}]}
        self.assertIsNone(interpretar_busqueda(datos)[0].anilist)


class TestProponer(unittest.TestCase):
    def setUp(self):
        self.biblioteca = carpeta_temporal()
        self.config = desde_dict({"general": {"biblioteca": str(self.biblioteca)}})

    def proponer(self, titulo, fichas, reparto=None, **kw):
        return proponer(
            "https://mangafire.to/title/abc-x", self.config, FuenteFalsa(titulo=titulo),
            buscar_mangadex=lambda t: fichas, reparto_mangadex=lambda i: reparto or {}, **kw,
        )

    def test_jaadugar_que_ya_tienes_hasta_el_tomo_7(self):
        carpeta = self.biblioteca / "A Witch's Life in Mongol"
        carpeta.mkdir()
        for t in range(1, 8):
            cbz(carpeta / f"A Witch's Life in Mongol - Volume {t:02d}.cbz")
        p = self.proponer("A Witch's Life in Mongol", [JAADUGAR], REPARTO)
        self.assertEqual(p.carpeta, "A Witch's Life in Mongol")          # adopta la existente
        self.assertEqual(p.ajustes["nombre"], "A Witch's Life in Mongol")  # tu nombre, no el de MangaDex
        self.assertEqual(p.ajustes["seguir"], "todo")
        self.assertEqual(p.ajustes["tengo_hasta"], 46.0)                 # tomo 7 acaba en el 46
        self.assertNotIn("organizar", p.ajustes)                         # tomos (por defecto)
        self.assertEqual((p.ajustes["mangadex"], p.ajustes["anilist"], p.ajustes["mangaupdates"]),
                         ("bcfe", 158672, "5ztwreu"))

    def test_serie_terminada_que_no_tienes_va_a_solo_tomos(self):
        tg = FichaMangaDex("tg", "Tokyo Ghoul", estado="completed", idioma_original="ja")
        p = self.proponer("Tokyo Ghoul", [tg])
        self.assertEqual((p.ajustes["seguir"], p.ajustes["organizar"], p.carpeta),
                         ("todo", "solo_tomos", "Tokyo Ghoul"))
        self.assertFalse(p.carpeta_existe)

    def test_en_emision_que_no_tienes(self):
        ichi = FichaMangaDex("ichi", "Ichi the Witch", estado="ongoing", idioma_original="ja")
        p = self.proponer("Ichi the Witch", [ichi])
        self.assertEqual(p.ajustes["seguir"], "todo")
        self.assertNotIn("organizar", p.ajustes)

    def test_manhwa(self):
        sl = FichaMangaDex("sl", "Solo Leveling", estado="completed", idioma_original="ko")
        p = self.proponer("Solo Leveling", [sl])
        self.assertEqual(p.ajustes["tipo"], "manhwa")
        self.assertNotIn("organizar", p.ajustes)                         # manhwa -> capítulos

    def test_la_tienes_pero_no_se_sabe_hasta_donde(self):
        carpeta = self.biblioteca / "Serie Rara"
        carpeta.mkdir()
        cbz(carpeta / "Serie Rara - Volume 03.cbz")
        p = self.proponer("Serie Rara", [FichaMangaDex("r", "Serie Rara", estado="ongoing")], {})
        self.assertEqual(p.ajustes["seguir"], "nuevos")                  # prudente
        self.assertNotIn("tengo_hasta", p.ajustes)

    def test_sin_mangadex(self):
        p = self.proponer("Obra Desconocida", [])
        self.assertNotIn("mangadex", p.ajustes)
        self.assertTrue(any("no la encuentra" in n for n in p.notas))

    def test_titulo_de_la_url_desempata(self):
        # MangaFire dice "Omniscient Reader"; la URL lleva el título completo.
        libro = FichaMangaDex("libro", "Omniscient Reader's Viewpoint (Book Version)", estado="ongoing", idioma_original="ko")
        bueno = FichaMangaDex("orv", "Omniscient Reader's Viewpoint", estado="ongoing", idioma_original="ko", anilist=119257)
        busquedas = []

        def buscar(t):
            busquedas.append(t)
            return [libro] if t == "Omniscient Reader" else [libro, bueno]

        p = proponer("https://mangafire.to/title/5k9q-omniscient-readers-viewpoint", self.config,
                     FuenteFalsa(titulo="Omniscient Reader"), buscar_mangadex=buscar, reparto_mangadex=lambda i: {})
        self.assertEqual(p.ajustes["mangadex"], "orv")
        self.assertEqual(busquedas, ["Omniscient Reader", "omniscient readers viewpoint"])

    def test_url_ya_seguida(self):
        self.config = desde_dict({"general": {"biblioteca": str(self.biblioteca)}, "serie": [
            {"nombre": "X", "carpeta": "X", "url": "https://mangafire.to/title/abc-x"}]})
        with self.assertRaisesRegex(ConfigError, "Ya sigues"):
            self.proponer("X", [])


class TestEscribirConfig(unittest.TestCase):
    def test_anadir_conserva_comentarios_y_es_valido(self):
        ruta = carpeta_temporal() / "series.toml"
        ruta.write_text('# mi comentario\n[general]\nbiblioteca = "/tmp"\n', encoding="utf-8")
        ajustes = {"nombre": "A Witch's Life in Mongol", "carpeta": "A Witch's Life in Mongol",
                   "url": "https://mangafire.to/title/6wv64-x", "seguir": "todo",
                   "tengo_hasta": 46.0, "anilist": 158672}
        anadir_a_config(ruta, ajustes)
        texto = ruta.read_text(encoding="utf-8")
        self.assertTrue(texto.startswith("# mi comentario"))
        self.assertIn("tengo_hasta = 46\n", texto)
        self.assertEqual(cargar(ruta).series[0].carpeta, "A Witch's Life in Mongol")
        self.assertTrue(ruta.with_name("series.toml.bak").exists())

    def test_no_escribe_si_el_resultado_seria_invalido(self):
        ruta = carpeta_temporal() / "series.toml"
        original = '[general]\nbiblioteca = "/tmp"\n'
        ruta.write_text(original, encoding="utf-8")
        with self.assertRaises(ConfigError):
            anadir_a_config(ruta, {"nombre": "X", "carpeta": "X", "url": "no-es-url"})
        self.assertEqual(ruta.read_text(encoding="utf-8"), original)

    def test_quitar_una_serie_deja_el_resto(self):
        ruta = carpeta_temporal() / "series.toml"
        ruta.write_text(
            '# mi config\n[general]\nbiblioteca = "/tmp"\n\n[perfiles.normal]\nidiomas = ["en"]\n\n'
            '[[serie]]\nnombre = "A"\ncarpeta = "A"\nurl = "https://mangafire.to/title/a"\n\n'
            '# comentario de B\n[[serie]]\nnombre = "Omniscient Reader"\ncarpeta = "OR"\n'
            'url = "https://mangafire.to/title/b"\ntipo = "manhwa"\n\n'
            '[[serie]]\nnombre = "C"\ncarpeta = "C"\nurl = "https://mangafire.to/title/c"\n', encoding="utf-8")
        quitado = quitar_de_config(ruta, "Omniscient Reader")
        self.assertIn('tipo = "manhwa"', quitado)
        config = cargar(ruta)
        self.assertEqual([s.nombre for s in config.series], ["A", "C"])
        self.assertTrue(ruta.read_text(encoding="utf-8").startswith("# mi config"))
        self.assertTrue(ruta.with_name("series.toml.bak").exists())
        with self.assertRaisesRegex(ConfigError, "No encuentro"):
            quitar_de_config(ruta, "Omniscient Reader")

    def test_bloque_con_comillas_y_tildes(self):
        bloque = bloque_toml({"nombre": 'Dice "hola" — Adiós', "anilist": 1})
        self.assertEqual(tomllib.loads(bloque)["serie"][0]["nombre"], 'Dice "hola" — Adiós')


if __name__ == "__main__":
    unittest.main()
