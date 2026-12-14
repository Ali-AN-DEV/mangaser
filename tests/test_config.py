import tomllib
import unittest
from pathlib import Path

from mangaser.config import ConfigError, cargar, desde_dict

EJEMPLO = Path(__file__).resolve().parent.parent / "ejemplos" / "series.toml"


def base(**serie):
    datos = {
        "nombre": "Jaadugar",
        "carpeta": "A Witch's Life in Mongol",
        "mangafire": "https://mangafire.to/title/6wv64-a-witchs-life-in-mongol",
    }
    datos.update(serie)
    return {"general": {"biblioteca": "/mnt/media/Manga"}, "serie": [datos]}


class TestConfig(unittest.TestCase):
    def test_el_ejemplo_del_repositorio_es_valido(self):
        config = cargar(EJEMPLO)
        serie = config.series[0]
        self.assertEqual(serie.clave, "jaadugar")
        self.assertEqual(serie.tengo_hasta, 46.0)
        self.assertEqual(serie.tomo_en_curso, 7)
        self.assertEqual(config.perfil.idiomas, ("es-la", "en"))

    def test_valores_por_defecto(self):
        config = desde_dict(base())
        self.assertTrue(config.series[0].proteger_adoptados)
        self.assertTrue(config.perfil.mejorar)

    def test_clave_desconocida_es_error(self):
        with self.assertRaisesRegex(ConfigError, "mangadx"):
            desde_dict(base(mangadx="x"))

    def test_carpeta_con_ruta_es_error(self):
        with self.assertRaisesRegex(ConfigError, "carpeta"):
            desde_dict(base(carpeta="/mnt/media/Manga/Jaadugar"))

    def test_url_que_no_es_de_mangafire(self):
        with self.assertRaisesRegex(ConfigError, "mangafire"):
            desde_dict(base(mangafire="https://otra.web/x"))

    def test_booleano_entre_comillas_es_error(self):
        with self.assertRaisesRegex(ConfigError, "true o false"):
            desde_dict(base(proteger_adoptados="true"))

    def test_series_repetidas(self):
        datos = base()
        datos["serie"].append(dict(datos["serie"][0]))
        with self.assertRaisesRegex(ConfigError, "repetidas"):
            desde_dict(datos)

    def test_falta_biblioteca(self):
        with self.assertRaisesRegex(ConfigError, "biblioteca"):
            desde_dict({"serie": []})

    def test_archivo_inexistente(self):
        with self.assertRaisesRegex(ConfigError, "No existe"):
            cargar(Path("/no/existe/series.toml"))

    def test_toml_roto(self):
        with self.assertRaises(tomllib.TOMLDecodeError):
            tomllib.loads("[general\n")


if __name__ == "__main__":
    unittest.main()
