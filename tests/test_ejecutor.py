"""Ejecutor y ComicInfo, con una fuente falsa y carpetas temporales reales."""

import unittest
import zipfile
from xml.etree import ElementTree as ET

from mangaser.acciones import DescargarCapitulo
from mangaser.analisis import analizar
from mangaser.ejecutor import ejecutar
from mangaser.estado import Estado
from mangaser.organizadores import planificar

from ayuda import FuenteFalsa, carpeta_temporal, config, v


class TestEjecutor(unittest.TestCase):
    def setUp(self):
        self.biblioteca = carpeta_temporal()
        self.datos = carpeta_temporal()
        self.mensajes = []

    def correr(self, fuente, max_descargas=20, **serie):
        cfg = config(biblioteca=self.biblioteca, datos=self.datos, **serie)
        estado = Estado.cargar(cfg.datos / "estado.json")
        acciones = planificar(cfg.series[0], analizar(cfg.series[0], estado, fuente.listar_versiones(cfg.series[0])))
        r = ejecutar(acciones, cfg, estado, lambda s: fuente, max_descargas, self.mensajes.append)
        return r, Estado.cargar(cfg.datos / "estado.json")

    def test_descarga_con_comicinfo_y_estado(self):
        fuente = FuenteFalsa([v(105, "es", True, "La bruja"), v(105), v(106), v(106, "es", True)])
        r, estado = self.correr(fuente, seguir="desde:105")
        self.assertEqual((len(r.hechas), r.fallidas, r.pendientes), (2, [], 0))

        archivo = self.biblioteca / "Ichi the Witch" / "Ichi the Witch - Ch. 105.cbz"
        with zipfile.ZipFile(archivo) as z:
            nombres = z.namelist()
            info = ET.fromstring(z.read("ComicInfo.xml"))
        self.assertEqual(nombres, ["001.jpg", "002.jpg", "003.jpg", "ComicInfo.xml"])  # el viejo se sustituye
        self.assertEqual(info.findtext("Series"), "Ichi the Witch")
        self.assertEqual(info.findtext("Number"), "105")
        self.assertEqual(info.findtext("Title"), "La bruja")
        self.assertEqual(info.findtext("LanguageISO"), "es")
        self.assertEqual(info.findtext("Manga"), "YesAndRightToLeft")

        ficha = estado.capitulos("ichi-the-witch")["105"]
        self.assertEqual((ficha["idioma"], ficha["oficial"], ficha["paginas"]), ("es", True, 3))
        self.assertEqual(list((self.datos / "staging").iterdir()), [])          # sin restos
        self.assertEqual([p.name for p in (self.biblioteca / "Ichi the Witch").iterdir()
                          if p.suffix == ".tmp"], [])

    def test_segunda_ejecucion_no_repite(self):
        fuente = FuenteFalsa([v(1), v(2)])
        self.correr(fuente, seguir="todo")
        r, _ = self.correr(fuente, seguir="todo")
        self.assertEqual(r.hechas, [])
        self.assertEqual(fuente.descargados, [1, 2])

    def test_no_sobrescribe_archivos_ajenos(self):
        carpeta = self.biblioteca / "Ichi the Witch"
        carpeta.mkdir()
        ajeno = carpeta / "Ichi the Witch - Ch. 001.cbz"
        ajeno.write_bytes(b"mio")
        r, estado = self.correr(FuenteFalsa([v(1), v(2)]), seguir="todo")
        self.assertEqual(len(r.fallidas), 1)
        self.assertIn("no lo creó mangaser", r.fallidas[0])
        self.assertEqual(ajeno.read_bytes(), b"mio")
        self.assertEqual(list(estado.capitulos("ichi-the-witch")), ["2"])     # el 2 sí se hizo

    def test_progreso(self):
        from mangaser.ejecutor import progreso
        self.assertEqual(progreso(0, 10, 0), "")
        self.assertEqual(progreso(1, 1, 5), "")
        self.assertEqual(progreso(5, 10, 300), "  · 5/10 caps. · quedan ~5 min")
        self.assertEqual(progreso(10, 143, 600), "  · 10/143 caps. · quedan ~2.2 h")
        self.assertEqual(progreso(10, 10, 600), "  · 10/10 caps.")
        r, _ = self.correr(FuenteFalsa([v(1), v(2), v(3)]), seguir="todo")
        self.assertIn("3/3 caps.", self.mensajes[-1])

    def test_limite_de_descargas(self):
        r, _ = self.correr(FuenteFalsa([v(n) for n in range(1, 8)]), max_descargas=3, seguir="todo")
        self.assertEqual((len(r.hechas), r.pendientes), (3, 4))

    def test_un_fallo_no_para_el_resto(self):
        r, estado = self.correr(FuenteFalsa([v(1), v(2), v(3)], falla_en=2), seguir="todo")
        self.assertEqual(len(r.fallidas), 1)
        self.assertEqual(sorted(estado.capitulos("ichi-the-witch")), ["1", "3"])

    def test_fuente_que_se_cae_a_mitad(self):
        r, estado = self.correr(FuenteFalsa([v(1), v(2), v(3), v(4)], caida_en=2), seguir="todo")
        self.assertTrue(r.fuente_caida)
        self.assertEqual(r.pendientes, 3)            # el 2 no se hizo: se reintentará
        self.assertEqual(list(estado.capitulos("ichi-the-witch")), ["1"])

    def test_nuevos_primera_vez_solo_recuerda(self):
        r, estado = self.correr(FuenteFalsa([v(n) for n in range(1, 11)]))
        self.assertEqual(len(r.hechas), 1)
        self.assertEqual(estado.linea_base("ichi-the-witch"), 10)
        self.assertFalse((self.biblioteca / "Ichi the Witch").exists())

    def test_nunca_escribe_fuera_de_la_biblioteca(self):
        cfg = config(biblioteca=self.biblioteca, datos=self.datos)
        estado = Estado.cargar(cfg.datos / "estado.json")
        malo = DescargarCapitulo(cfg.series[0], v(1), "../fuera.cbz")
        r = ejecutar([malo], cfg, estado, lambda s: FuenteFalsa(), 5, self.mensajes.append)
        self.assertIn("fuera de la biblioteca", r.fallidas[0])
        self.assertFalse((self.biblioteca.parent / "fuera.cbz").exists())


if __name__ == "__main__":
    unittest.main()
