"""Pruebas del perfil y de la comprobación con una fuente FALSA (sin red)."""

import tempfile
import unittest
from pathlib import Path

from mangaser.comprobar import comprobar
from mangaser.config import desde_dict
from mangaser.estado import Estado
from mangaser.fuentes.base import Fuente, FuenteNoDisponible
from mangaser.mangadex import interpretar_aggregate
from mangaser.modelos import Perfil, Version, slug
from mangaser.perfil import mejor, puntuacion


def v(numero, idioma="en", oficial=False):
    return Version(numero, idioma, oficial, "falsa", f"{idioma}-{numero}-{oficial}")


class FuenteFalsa(Fuente):
    nombre = "falsa"

    def __init__(self, versiones, falla=False):
        self.versiones = versiones
        self.falla = falla

    def disponible(self):
        return not self.falla

    def listar_versiones(self, serie):
        if self.falla:
            raise FuenteNoDisponible("bloqueada")
        return self.versiones


def config(**serie):
    datos = {
        "nombre": "Jaadugar",
        "carpeta": "A Witch's Life in Mongol",
        "mangafire": "https://mangafire.to/title/6wv64-a-witchs-life-in-mongol",
    }
    datos.update(serie)
    return desde_dict({"general": {"biblioteca": "/tmp"}, "serie": [datos]})


class TestPerfil(unittest.TestCase):
    perfil = Perfil(idiomas=("es-la", "en"))

    def test_orden_de_preferencia(self):
        orden = sorted(
            [v(1, "en"), v(1, "es-la"), v(1, "en", True), v(1, "es-la", True)],
            key=lambda x: puntuacion(x, self.perfil),
            reverse=True,
        )
        self.assertEqual(
            [(x.idioma, x.oficial) for x in orden],
            [("es-la", True), ("es-la", False), ("en", True), ("en", False)],
        )

    def test_idioma_fuera_del_perfil_no_se_elige(self):
        self.assertIsNone(mejor([v(1, "pt-br")], self.perfil))

    def test_sin_oficial_primero(self):
        perfil = Perfil(idiomas=("en",), oficial_primero=False)
        self.assertEqual(puntuacion(v(1, "en", True), perfil), puntuacion(v(1, "en"), perfil))


class TestComprobar(unittest.TestCase):
    def setUp(self):
        self.estado = Estado.cargar(Path(tempfile.mkdtemp()) / "estado.json")

    def test_jaadugar_hoy_no_hay_nada_nuevo(self):
        # Situación real de la fase 1: en 1-46 (+15.5), es-la parcial, pt-br 1-17.
        versiones = [v(n) for n in range(1, 47)] + [v(15.5)]
        versiones += [v(n, "es-la") for n in range(8, 15)] + [v(n, "pt-br") for n in range(1, 18)]
        cfg = config(tengo_hasta=46)
        inf = comprobar(cfg.series[0], cfg.perfil, self.estado, FuenteFalsa(versiones))
        self.assertEqual(inf.nuevos, [])
        self.assertEqual(inf.ultimo_fuente, 46.0)
        self.assertEqual(inf.capitulos_por_idioma, {"en": 47, "es-la": 7, "pt-br": 17})

    def test_capitulos_nuevos_eligen_la_mejor_version_disponible(self):
        versiones = [v(46), v(47), v(47, "es-la"), v(47.5), v(48, "pt-br")]
        cfg = config(tengo_hasta=46)
        inf = comprobar(cfg.series[0], cfg.perfil, self.estado, FuenteFalsa(versiones))
        self.assertEqual([(n.numero, n.elegida.idioma) for n in inf.nuevos], [(47, "es-la"), (47.5, "en")])
        self.assertEqual(inf.nuevos[0].alternativas, [v(47)])
        self.assertEqual(inf.sin_version_aceptable, [48.0])

    def test_serie_desde_cero_todo_es_nuevo(self):
        cfg = config()
        inf = comprobar(cfg.series[0], cfg.perfil, self.estado, FuenteFalsa([v(1), v(2)]))
        self.assertEqual(len(inf.nuevos), 2)

    def test_mejora_cuando_aparece_version_oficial(self):
        self.estado.datos["series"]["jaadugar"] = {
            "capitulos": {"47": {"idioma": "en", "oficial": False, "fuente": "falsa", "id_fuente": "x"}}
        }
        cfg = config(tengo_hasta=46)
        inf = comprobar(cfg.series[0], cfg.perfil, self.estado, FuenteFalsa([v(47), v(47, "en", True)]))
        self.assertEqual(len(inf.mejoras), 1)
        self.assertTrue(inf.mejoras[0].mejor.oficial)
        self.assertEqual(inf.nuevos, [])  # el 47 ya lo tengo

    def test_fuente_bloqueada(self):
        cfg = config()
        inf = comprobar(cfg.series[0], cfg.perfil, self.estado, FuenteFalsa([], falla=True))
        self.assertIn("bloqueada", inf.error)


class TestVarios(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(slug("A Witch's Life in Mongol"), "a-witchs-life-in-mongol")
        self.assertEqual(slug("Adiós, Eri"), "adios-eri")

    def test_aggregate_con_listas_vacias(self):
        self.assertEqual(interpretar_aggregate({"volumes": []}), {})
        datos = {"volumes": {"1": {"chapters": {"1": {"chapter": "1"}, "1.5": {"chapter": "1.5"}}},
                             "none": {"chapters": []}}}
        self.assertEqual(interpretar_aggregate(datos), {"1": [1.0, 1.5], "none": []})


if __name__ == "__main__":
    unittest.main()
