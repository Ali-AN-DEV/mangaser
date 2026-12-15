"""Fase 4: tomos (confirmación, idioma, montaje, papelera) y herramientas CBZ."""

import unittest
import zipfile
from xml.etree import ElementTree as ET

from mangaser.acciones import ConstruirTomo, DescargarCapitulo
from mangaser.analisis import analizar
from mangaser.cbz import Portada, montar_tomo, paginas, poner_portada
from mangaser.comicinfo import Metadatos
from mangaser.contexto import Contexto
from mangaser.ejecutor import ejecutar
from mangaser.estado import Estado
from mangaser.mangadex import elegir_portada, interpretar_portadas
from mangaser.mangaupdates import Publicacion, id_api, interpretar
from mangaser.organizadores import planificar
from mangaser.organizadores.volumenes import confirmados

from ayuda import FuenteFalsa, carpeta_temporal, config, imagen, v

PORTADA_PNG = imagen(600, 900, "PNG", semilla=1)

# Jaadugar real (fase 1): tomos de 7 caps, el 3 con el 15.5, y un "tomo 7" de 4.
REPARTO_JAADUGAR = {
    "1": [1, 2, 3, 4, 5, 6, 7], "2": [8, 9, 10, 11, 12, 13, 14],
    "3": [15, 15.5, 16, 17, 18, 19, 20, 21], "4": [22, 23, 24, 25, 26, 27, 28],
    "5": [29, 30, 31, 32, 33, 34, 35], "6": [36, 37, 38, 39, 40, 41, 42], "7": [43, 44, 45, 46],
}
VERSIONES_JAADUGAR = [v(n) for n in [*range(1, 47), 15.5]] + [v(n, "es-la") for n in [*range(8, 15), *range(18, 27)]]


class TestConfirmacion(unittest.TestCase):
    def test_jaadugar_el_7_no_se_confirma(self):
        ctx = Contexto(reparto=REPARTO_JAADUGAR, publicacion=Publicacion(6, False))
        self.assertEqual(confirmados(ctx), [1, 2, 3, 4, 5, 6])

    def test_sin_mangaupdates_basta_con_un_tomo_posterior(self):
        self.assertEqual(confirmados(Contexto(reparto=REPARTO_JAADUGAR)), [1, 2, 3, 4, 5, 6])

    def test_mangaupdates_limita(self):
        ctx = Contexto(reparto=REPARTO_JAADUGAR, publicacion=Publicacion(4, False))
        self.assertEqual(confirmados(ctx), [1, 2, 3, 4])

    def test_serie_terminada_incluye_el_ultimo(self):
        ctx = Contexto(reparto={"1": [1, 2], "2": [3, 4]}, publicacion=Publicacion(2, True))
        self.assertEqual(confirmados(ctx), [1, 2])

    def test_capitulo_repetido_en_dos_tomos_queda_en_el_posterior(self):
        from mangaser.organizadores.volumenes import reparto_limpio
        reparto = {"8": [69, 70, 79, 79.5, 80], "9": [80, 81, 89], "10": [90]}
        limpio, avisos, dudosos = reparto_limpio(reparto)
        self.assertEqual(limpio[8], [69, 70, 79, 79.5])
        self.assertEqual(limpio[9], [80, 81, 89])
        self.assertIn("cap. 80", avisos[0])
        self.assertEqual(dudosos, set())

    def test_nana_solapamiento_dudoso_no_se_monta(self):
        from mangaser.organizadores.volumenes import reparto_limpio
        reparto = {"1": [1, 2], "2": [1, 2, 3, 4, 4.5], "3": [5, 6], "4": [7]}
        _, avisos, dudosos = reparto_limpio(reparto)
        self.assertEqual(dudosos, {1, 2})
        self.assertIn("dudoso", avisos[0])
        self.assertEqual(confirmados(Contexto(reparto=reparto)), [3])

    def test_tokyo_ghoul_no_repite_el_80(self):
        estado = Estado.cargar(carpeta_temporal() / "e.json")
        cfg = config(seguir="todo", organizar="solo_tomos")
        versiones = [v(n, "en", True) for n in range(60, 100)]
        ctx = Contexto(reparto={"8": list(range(69, 81)), "9": list(range(80, 90)), "10": list(range(90, 100))},
                       publicacion=Publicacion(10, True))
        tomos = planificar(cfg.series[0], analizar(cfg.series[0], estado, versiones), ctx)
        numeros = [v.numero for t in tomos for v in t.versiones]
        self.assertEqual(len(numeros), len(set(numeros)))
        self.assertEqual(tomos[0].versiones[-1].numero, 79)

    def test_ignora_none_y_tomo_cero(self):
        ctx = Contexto(reparto={"0": [0.5], "1": [1], "2": [2], "none": [3]})
        self.assertEqual(confirmados(ctx), [1])


class TestPlanTomos(unittest.TestCase):
    def setUp(self):
        self.estado = Estado.cargar(carpeta_temporal() / "estado.json")

    def plan(self, versiones, ctx, **serie):
        cfg = config(**serie)
        return planificar(cfg.series[0], analizar(cfg.series[0], self.estado, versiones), ctx)

    def test_jaadugar_desde_cero(self):
        ctx = Contexto(reparto=REPARTO_JAADUGAR, publicacion=Publicacion(6, False),
                       portadas_de=lambda t, idioma: [(idioma, f"https://x/{t}.jpg")])
        acciones = self.plan(VERSIONES_JAADUGAR, ctx, seguir="todo", carpeta="Jaadugar", nombre="Jaadugar")
        tomos = [a for a in acciones if isinstance(a, ConstruirTomo)]
        sueltos = [a.version.numero for a in acciones if isinstance(a, DescargarCapitulo)]
        self.assertEqual([t.tomo for t in tomos], [1, 2, 3, 4, 5, 6])
        # es-la solo tiene 16 de 47 capítulos: la serie entera va en inglés (un idioma por serie),
        # aunque el tomo 2 esté completo en es-la.
        self.assertEqual([t.idioma for t in tomos], ["en"] * 6)
        self.assertEqual([x.numero for x in tomos[2].versiones], [15, 15.5, 16, 17, 18, 19, 20, 21])
        self.assertEqual(tomos[0].portadas, (("en", "https://x/1.jpg"),))
        self.assertEqual(tomos[1].portadas[0][0], "en")          # portada del idioma del tomo
        self.assertEqual(tomos[0].relativo, "Jaadugar/Jaadugar - Volume 01.cbz")
        self.assertEqual(sueltos, [43, 44, 45, 46])                # el 7 sigue suelto

    def test_tu_jaadugar_actual_no_hace_nada(self):
        ctx = Contexto(reparto=REPARTO_JAADUGAR, tomos_existentes={1, 2, 3, 4, 5, 6, 7})
        self.assertEqual(self.plan(VERSIONES_JAADUGAR, ctx, seguir="todo", tengo_hasta=46), [])

    def test_solo_tomos_no_deja_sueltos(self):
        ctx = Contexto(reparto={"1": [1, 2], "2": [3, 4]}, publicacion=Publicacion(2, True))
        acciones = self.plan([v(n) for n in range(1, 6)], ctx, seguir="todo", organizar="solo_tomos")
        self.assertTrue(all(isinstance(a, ConstruirTomo) for a in acciones))
        self.assertEqual([a.tomo for a in acciones], [1, 2])         # el cap. 5 espera

    def test_tomo_sin_idioma_completo_se_queda_suelto(self):
        ctx = Contexto(reparto={"1": [1, 2], "2": [3]})
        acciones = self.plan([v(1, "en"), v(2, "es"), v(3)], ctx, seguir="todo")
        self.assertFalse(any(isinstance(a, ConstruirTomo) and a.tomo == 1 for a in acciones))
        self.assertIn("ningún idioma", ctx.avisos[0])
        self.assertEqual([a.version.numero for a in acciones if isinstance(a, DescargarCapitulo)], [1, 2, 3])


class TestEjecutarTomo(unittest.TestCase):
    def setUp(self):
        self.biblioteca = carpeta_temporal()
        self.datos = carpeta_temporal()
        self.papelera = carpeta_temporal()

    def correr(self, fuente, ctx, max_descargas=50, **serie):
        from mangaser.config import desde_dict
        cfg = config(biblioteca=self.biblioteca, datos=self.datos, **serie)
        cfg = cfg.__class__(**{**cfg.__dict__, "papelera": self.papelera})
        estado = Estado.cargar(cfg.datos / "estado.json")
        acciones = planificar(cfg.series[0], analizar(cfg.series[0], estado, fuente.listar_versiones(cfg.series[0])), ctx)
        r = ejecutar(acciones, cfg, estado, lambda s: fuente, max_descargas, lambda m: None,
                     descargar_imagen=lambda url: PORTADA_PNG)
        return r, Estado.cargar(cfg.datos / "estado.json")

    def test_sueltos_y_luego_tomo_reutilizando_y_a_papelera(self):
        fuente = FuenteFalsa([v(1), v(2), v(3)])
        # 1ª ejecución: aún no hay reparto -> capítulos sueltos.
        self.correr(fuente, Contexto(), seguir="todo")
        carpeta = self.biblioteca / "Ichi the Witch"
        self.assertEqual(len(list(carpeta.glob("*Ch.*"))), 3)
        # 2ª: MangaDex confirma el tomo 1 (caps 1-2) porque ya hay un tomo 2.
        ctx = Contexto(reparto={"1": [1, 2], "2": [3]}, portadas_de=lambda t, i: [("en", "https://x/c.png")])
        r, estado = self.correr(fuente, ctx, seguir="todo")
        self.assertEqual(r.fallidas, [])
        tomo = carpeta / "Ichi the Witch - Volume 01.cbz"
        self.assertEqual(paginas(tomo), ["0000_portada.png", "01_001.jpg", "01_002.jpg", "01_003.jpg",
                                          "02_001.jpg", "02_002.jpg", "02_003.jpg"])
        with zipfile.ZipFile(tomo) as z:
            info = ET.fromstring(z.read("ComicInfo.xml"))
            self.assertEqual(z.read("0000_portada.png"), PORTADA_PNG)
        self.assertEqual((info.findtext("Volume"), info.findtext("Number")), ("1", "1"))
        self.assertEqual(fuente.descargados, [1, 2, 3])                 # reutilizó los sueltos
        self.assertEqual(sorted(p.name for p in carpeta.iterdir()),
                         ["Ichi the Witch - Ch. 003.cbz", "Ichi the Witch - Volume 01.cbz"])
        en_papelera = sorted(p.name for p in self.papelera.rglob("*.cbz"))
        self.assertEqual(en_papelera, ["Ichi the Witch - Ch. 001.cbz", "Ichi the Witch - Ch. 002.cbz"])
        self.assertEqual(estado.tomos("ichi-the-witch")["1"]["capitulos"], [1.0, 2.0])
        self.assertEqual(estado.capitulos("ichi-the-witch")["1"]["tomo"], 1)
        # 3ª: no repite nada.
        r, _ = self.correr(fuente, ctx, seguir="todo")
        self.assertEqual(r.hechas, [])

    def test_tomo_directo_descarga_a_temporal_y_no_deja_restos(self):
        fuente = FuenteFalsa([v(1), v(2), v(3), v(4)])
        ctx = Contexto(reparto={"1": [1, 2], "2": [3, 4]}, publicacion=Publicacion(2, True))
        r, _ = self.correr(fuente, ctx, seguir="todo", organizar="solo_tomos")
        self.assertEqual(len(r.hechas), 2)
        self.assertEqual(sorted(p.name for p in (self.biblioteca / "Ichi the Witch").iterdir()),
                         ["Ichi the Witch - Volume 01.cbz", "Ichi the Witch - Volume 02.cbz"])
        self.assertEqual(list((self.datos / "staging").iterdir()), [])

    def test_un_tomo_no_se_parte_por_el_limite(self):
        fuente = FuenteFalsa([v(n) for n in range(1, 7)])
        ctx = Contexto(reparto={"1": [1, 2, 3], "2": [4, 5, 6]}, publicacion=Publicacion(2, True))
        r, _ = self.correr(fuente, ctx, max_descargas=2, seguir="todo", organizar="solo_tomos")
        self.assertEqual((len(r.hechas), r.pendientes), (1, 1))         # el 1º entero; el 2º, luego

    def test_no_pisa_un_tomo_que_ya_tienes(self):
        carpeta = self.biblioteca / "Ichi the Witch"
        carpeta.mkdir()
        (carpeta / "Ichi the Witch - Volume 01.cbz").write_bytes(b"mio")
        ctx = Contexto(reparto={"1": [1], "2": [2]})
        r, _ = self.correr(FuenteFalsa([v(1), v(2)]), ctx, seguir="todo")
        self.assertTrue(any("no lo creó mangaser" in f for f in r.fallidas))
        self.assertEqual((carpeta / "Ichi the Witch - Volume 01.cbz").read_bytes(), b"mio")


class TestPortadas(unittest.TestCase):
    def test_preferencia_por_idioma_del_tomo(self):
        from mangaser.mangadex import candidatas_portada, preferencia_portada
        portadas = {"3": {"ja": "J", "en": "E", "es": "S", "fr": "F"}}
        self.assertEqual([i for i, _ in candidatas_portada(portadas, 3, preferencia_portada("es-la"))],
                         ["es", "en", "ja", "fr"])
        self.assertEqual([i for i, _ in candidatas_portada(portadas, 3, preferencia_portada("en"))],
                         ["en", "ja", "es", "fr"])

    def test_no_pone_portada_si_el_tomo_ya_la_trae(self):
        from mangaser.ejecutor import decidir_portada
        portada_en = imagen(800, 1200, semilla=7)
        misma_mas_pequena = imagen(400, 600, semilla=7)          # la misma, escaneada a otro tamaño
        p, nota = decidir_portada([("en", "u.jpg")], misma_mas_pequena, lambda u: portada_en)
        self.assertIsNone(p)
        self.assertIn("ya traía", nota)

    def test_pone_la_del_idioma_si_no_la_trae(self):
        from mangaser.ejecutor import decidir_portada
        imgs = {"es.jpg": imagen(700, 1000, semilla=2), "en.jpg": imagen(700, 1000, semilla=3)}
        p, nota = decidir_portada([("es", "es.jpg"), ("en", "en.jpg")], imagen(700, 1000, semilla=9),
                                  imgs.__getitem__)
        self.assertEqual(p.datos, imgs["es.jpg"])
        self.assertIn("portada es", nota)

    def test_descarta_mala_calidad_y_pasa_a_la_siguiente(self):
        from mangaser.ejecutor import decidir_portada
        imgs = {"es.jpg": imagen(200, 300, semilla=2),            # miniatura
                "en.jpg": imagen(1400, 1000, semilla=3),          # sobrecubierta horizontal
                "ja.jpg": imagen(700, 1000, semilla=4)}
        p, nota = decidir_portada([("es", "es.jpg"), ("en", "en.jpg"), ("ja", "ja.jpg")], None, imgs.__getitem__)
        self.assertEqual(p.datos, imgs["ja.jpg"])

    def test_recortar_sobrecubierta(self):
        import io
        from PIL import Image
        from mangaser.imagenes import recortar
        extendida = imagen(2000, 1000, semilla=5)
        datos, ext = recortar(extendida, 0.7, "derecha")
        self.assertEqual((Image.open(io.BytesIO(datos)).size, ext), ((700, 1000), ".jpg"))
        vertical = imagen(700, 1000, semilla=5)
        self.assertEqual(recortar(vertical, 0.7)[0], vertical)  # ya es vertical: intacta


class TestCbz(unittest.TestCase):
    def crear(self, nombres):
        ruta = carpeta_temporal() / "x.cbz"
        with zipfile.ZipFile(ruta, "w") as z:
            for n in nombres:
                z.writestr(n, n.encode())
        return ruta

    def test_orden_natural(self):
        self.assertEqual(paginas(self.crear(["p10.jpg", "p2.jpg", "p1.jpg", "ComicInfo.xml"])),
                         ["p1.jpg", "p2.jpg", "p10.jpg"])

    def test_portada_por_pagina_no_duplica(self):
        ruta = self.crear(["001.jpg", "002.jpg", "003.jpg", "ComicInfo.xml"])
        poner_portada(ruta, pagina=3)
        self.assertEqual(paginas(ruta), ["0000_portada.jpg", "001.jpg", "002.jpg"])

    def test_cambiar_portada_conserva_la_anterior(self):
        ruta = self.crear(["001.jpg", "002.jpg"])
        poner_portada(ruta, Portada(b"A", ".png"))
        poner_portada(ruta, Portada(b"B", ".jpg"))
        with zipfile.ZipFile(ruta) as z:
            self.assertEqual(z.read("0000_portada.jpg"), b"B")
            self.assertEqual(z.read("zzzz_portada_anterior_1.png"), b"A")
        self.assertEqual(len(paginas(ruta)), 4)                         # nada perdido

    def test_montar_tomo_con_capitulo_vacio_falla_sin_dejar_restos(self):
        bueno, vacio = self.crear(["1.jpg"]), self.crear(["ComicInfo.xml"])
        destino = carpeta_temporal() / "tomo.cbz"
        with self.assertRaises(ValueError):
            montar_tomo([bueno, vacio], destino, Metadatos(serie="X", numero="1"))
        self.assertFalse(destino.exists())
        self.assertFalse(destino.with_name("tomo.cbz.tmp").exists())


class TestApis(unittest.TestCase):
    def test_mangaupdates(self):
        self.assertEqual(id_api("5ztwreu"), int("5ztwreu", 36))
        self.assertEqual(id_api("23606352927"), 23606352927)
        self.assertEqual(interpretar({"status": "16 Volumes (Ongoing)", "completed": False}), Publicacion(16, False))
        self.assertEqual(interpretar({"status": "14 Volumes (Complete)\n+ extras", "completed": True}), Publicacion(14, True))
        self.assertEqual(interpretar({"status": ""}), Publicacion(None, False))

    def test_portadas_mangadex(self):
        datos = {"data": [
            {"attributes": {"volume": "1", "fileName": "a.jpg", "locale": "ja"}},
            {"attributes": {"volume": "1", "fileName": "b.png", "locale": "en"}},
            {"attributes": {"volume": "2", "fileName": "c.jpg", "locale": "en"}},
            {"attributes": {"volume": None, "fileName": "d.jpg", "locale": "ja"}}]}
        p = interpretar_portadas("ID", datos)
        self.assertEqual(elegir_portada(p, 1), "https://uploads.mangadex.org/covers/ID/a.jpg")
        self.assertEqual(elegir_portada(p, 2), "https://uploads.mangadex.org/covers/ID/c.jpg")
        self.assertIsNone(elegir_portada(p, 3))


if __name__ == "__main__":
    unittest.main()
