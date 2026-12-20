import unittest
from pathlib import Path

from mangaser.config import ConfigError, cargar, desde_dict

EJEMPLOS = Path(__file__).resolve().parent.parent / "ejemplos"


def base(**serie):
    datos = {
        "nombre": "Jaadugar",
        "carpeta": "A Witch's Life in Mongol",
        "url": "https://mangafire.to/title/6wv64-a-witchs-life-in-mongol",
    }
    datos.update(serie)
    return {"general": {"biblioteca": "/mnt/media/Manga"}, "serie": [datos]}


class TestConfig(unittest.TestCase):
    def test_los_ejemplos_del_repositorio_son_validos(self):
        real = cargar(EJEMPLOS / "series.toml")
        self.assertEqual(real.series[0].clave, "jaadugar")
        self.assertEqual(real.series[0].tengo_hasta, 46.0)
        self.assertEqual(real.perfiles["normal"].idiomas, ("es", "es-la", "en"))
        pruebas = cargar(EJEMPLOS / "pruebas.toml")
        self.assertEqual(str(pruebas.biblioteca), "/mnt/media/MangaPruebas")
        self.assertEqual([s.organizar for s in pruebas.series], ["tomos", "tomos"])
        self.assertEqual(pruebas.series[1].mangaupdates, "5ztwreu")

    def test_valores_por_defecto(self):
        config = desde_dict(base())
        serie = config.series[0]
        self.assertEqual((str(serie.seguir), serie.organizar, serie.tipo, serie.perfil.nombre),
                         ("nuevos", "tomos", "manga", "normal"))
        self.assertTrue(serie.proteger_adoptados)
        self.assertEqual(config.max_descargas, 10)             # prudencia: 10 por pasada del timer

    def test_manhwa_organiza_por_capitulos_por_defecto(self):
        self.assertEqual(desde_dict(base(tipo="manhwa")).series[0].organizar, "capitulos")

    def test_ajustes_de_espacio(self):
        datos = base()
        datos["general"].update({"espacio_minimo_gb": 50, "papelera_dias": 0})
        config = desde_dict(datos)
        self.assertEqual((config.espacio_minimo_gb, config.papelera_dias), (50.0, 0))
        datos["general"]["papelera_dias"] = -1
        with self.assertRaisesRegex(ConfigError, "papelera_dias"):
            desde_dict(datos)

    def test_perfil_inexistente(self):
        with self.assertRaisesRegex(ConfigError, "no existe el perfil"):
            desde_dict(base(perfil="raro"))

    def test_perfil_con_nombre(self):
        datos = base(perfil="solo_ingles")
        datos["perfiles"] = {"solo_ingles": {"idiomas": ["en"]}}
        self.assertEqual(desde_dict(datos).series[0].perfil.idiomas, ("en",))

    def test_seguir_invalido(self):
        with self.assertRaisesRegex(ConfigError, "seguir"):
            desde_dict(base(seguir="algunos"))

    def test_clave_antigua_mangafire_explica_el_cambio(self):
        with self.assertRaisesRegex(ConfigError, 'ahora se llama "url"'):
            desde_dict(base(mangafire="https://mangafire.to/title/x"))

    def test_clave_desconocida_es_error(self):
        with self.assertRaisesRegex(ConfigError, "mangadx"):
            desde_dict(base(mangadx="x"))

    def test_carpeta_con_ruta_es_error(self):
        with self.assertRaisesRegex(ConfigError, "carpeta"):
            desde_dict(base(carpeta="../Jaadugar"))

    def test_organizar_invalido(self):
        with self.assertRaisesRegex(ConfigError, "organizar"):
            desde_dict(base(organizar="volumenes"))

    def test_booleano_entre_comillas_es_error(self):
        with self.assertRaisesRegex(ConfigError, "true o false"):
            desde_dict(base(proteger_adoptados="true"))

    def test_series_repetidas(self):
        datos = base()
        datos["serie"].append(dict(datos["serie"][0]))
        with self.assertRaisesRegex(ConfigError, "repetidas"):
            desde_dict(datos)

    def test_biblioteca_relativa(self):
        datos = base()
        datos["general"]["biblioteca"] = "Manga"
        with self.assertRaisesRegex(ConfigError, "absoluta"):
            desde_dict(datos)

    def test_buscar_por_trozo_del_nombre(self):
        datos = base()
        datos["serie"].append({"nombre": "Tokyo Ghoul", "carpeta": "Tokyo Ghoul",
                               "url": "https://mangafire.to/title/511q-tokyo-ghoul"})
        config = desde_dict(datos)
        self.assertEqual(config.buscar("tokyo").nombre, "Tokyo Ghoul")
        self.assertEqual(config.buscar("tg").nombre, "Tokyo Ghoul")             # iniciales
        self.assertEqual(config.buscar("JAADUGAR").nombre, "Jaadugar")
        with self.assertRaises(KeyError):
            config.buscar("one piece")

    def test_archivo_inexistente(self):
        with self.assertRaisesRegex(ConfigError, "No existe"):
            cargar(Path("/no/existe/series.toml"))


if __name__ == "__main__":
    unittest.main()
