"""Lo aprendido con la primera importación real (diciembre de 2026).

Cada prueba reproduce algo que pasó de verdad o una regla que salió de ello:
  - MangaFire nos bloqueó por ir demasiado rápido y se siguió intentando 389 veces.
  - Un "capítulo 0" era un tomo entero (Ichi, NANA); el 87 de Ichi tenía 1 página.
  - Los títulos llegaban sin el número ("th Hunt: Traitor").
  - Regla de idioma: con ≥ 80 % en español, español donde exista; si no, inglés.
"""

from __future__ import annotations

import unittest
import zipfile

from ayuda import FuenteFalsa, carpeta_temporal, config, v

from mangaser.analisis import analizar
from mangaser.contexto import Contexto
from mangaser.ejecutor import Ritmo, ejecutar, problema_contenido
from mangaser.estado import Estado
from mangaser.modelos import titulo_capitulo, tomo_en_titulo
from mangaser.organizadores import planificar

ICHI = "Ichi the Witch"


class Base(unittest.TestCase):
    def setUp(self):
        self.biblioteca = carpeta_temporal()
        self.datos = carpeta_temporal()
        self.papelera = carpeta_temporal()
        self.mensajes: list[str] = []

    def cfg(self, **serie):
        return config(biblioteca=self.biblioteca, datos=self.datos, papelera=self.papelera, **serie)

    def correr(self, fuente, max_descargas=1000, ctx=None, ritmo=None, **serie):
        cfg = self.cfg(**serie)
        estado = Estado.cargar(cfg.datos / "estado.json")
        a = analizar(cfg.series[0], estado, fuente.listar_versiones(cfg.series[0]))
        acciones = planificar(cfg.series[0], a, ctx or Contexto())
        r = ejecutar(acciones, cfg, estado, lambda s: fuente, max_descargas, self.mensajes.append,
                     descargar_imagen=lambda url: b"", ritmo=ritmo)
        return r, Estado.cargar(cfg.datos / "estado.json"), acciones

    def comicinfo(self, nombre):
        with zipfile.ZipFile(self.biblioteca / ICHI / nombre) as z:
            return z.read("ComicInfo.xml").decode()


# -- Bloqueos y fallos de la fuente ------------------------------------------------

class TestBloqueo(Base):
    def test_un_bloqueo_para_en_el_acto(self):
        fuente = FuenteFalsa([v(n) for n in range(1, 11)], bloquea_en=3)
        r, estado, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertTrue(r.fuente_caida)
        self.assertEqual(r.bloqueada, "falsa")
        self.assertEqual(fuente.descargados, [1.0, 2.0])            # ni un intento después del 3
        self.assertEqual(r.pendientes, 8)                           # 3..10 quedan para más tarde
        self.assertEqual(r.fallidas, [])                            # no son "fallos": se reintentan

    def test_tres_fallos_seguidos_paran(self):
        fuente = FuenteFalsa([v(n) for n in range(1, 21)], fallan={4, 5, 6})
        r, _, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertTrue(r.fuente_caida)
        self.assertEqual(len(r.fallidas), 3)
        self.assertEqual(fuente.descargados, [1.0, 2.0, 3.0])       # no siguió con 7..20

    def test_fallos_sueltos_no_paran(self):
        fuente = FuenteFalsa([v(n) for n in range(1, 11)], fallan={3, 6})
        r, _, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertFalse(r.fuente_caida)
        self.assertEqual(len(fuente.descargados), 8)

    def test_siempre_hay_pausa_entre_descargas(self):
        esperas = []
        ritmo = Ritmo((10.0, 10.0), dormir=esperas.append)
        fuente = FuenteFalsa([v(n) for n in range(1, 5)])
        self.correr(fuente, ritmo=ritmo, seguir="todo", organizar="capitulos")
        self.assertEqual(len(esperas), 3)                           # entre 4 descargas, 3 pausas
        self.assertTrue(all(9 < e <= 10 for e in esperas))

    def test_tambien_entre_los_capitulos_de_un_tomo(self):
        esperas = []
        ritmo = Ritmo((10.0, 10.0), dormir=esperas.append)
        fuente = FuenteFalsa([v(n, oficial=True) for n in range(1, 7)])
        ctx = Contexto(reparto={"1": [1, 2, 3], "2": [4, 5, 6], "3": [7]})   # el 3 confirma el 2
        self.correr(fuente, ctx=ctx, ritmo=ritmo, seguir="todo", organizar="solo_tomos")
        self.assertEqual(len(esperas), 5)                           # 6 capítulos, 5 pausas


# -- Contenido de cada descarga ------------------------------------------------------

class TestContenido(Base):
    def test_reglas(self):
        self.assertIsNone(problema_contenido(19, "Traitor", "manga", 19))
        self.assertIn("rota", problema_contenido(1, "Exchange of Blows", "manga", 19)[0])
        self.assertEqual(problema_contenido(179, "Volume 1", "manga", None)[1], True)
        self.assertIn("tomo entero", problema_contenido(181, "", "manga", None)[0])
        self.assertIn("tomo entero", problema_contenido(120, "", "manga", 19)[0])
        self.assertIsNone(problema_contenido(70, "", "manga", 19))       # un primer capítulo largo
        self.assertIsNone(problema_contenido(250, "", "manhwa", 60))     # los webtoon son largos

    def test_version_rota_se_cambia_por_otra(self):
        # El 87 de Ichi: la versión oficial en inglés tenía 1 página.
        rota = v(87, "en", True)
        buena = v(87, "en", False)
        fuente = FuenteFalsa([v(86, "en", True), rota, buena], paginas={rota.id_fuente: 1})
        r, estado, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual(r.fallidas, [])
        ficha = estado.capitulos("ichi-the-witch")["87"]
        self.assertEqual(ficha["id_fuente"], buena.id_fuente)
        self.assertIn(rota.id_fuente, estado.rechazadas("ichi-the-witch"))

    def test_sin_alternativa_queda_apuntada_y_no_se_repite(self):
        rota = v(87, "en", True)
        fuente = FuenteFalsa([v(86, "en", True), rota], paginas={rota.id_fuente: 1})
        r, estado, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual(len(r.fallidas), 1)
        self.assertNotIn("87", estado.capitulos("ichi-the-witch"))
        # Siguiente ejecución: no se vuelve a bajar (hasta dentro de una semana).
        fuente.descargados.clear()
        r, _, acciones = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual((acciones, fuente.descargados), ([], []))

    def test_tomo_disfrazado_de_capitulo_0_ni_se_descarga(self):
        # Ichi y NANA: "capítulo 0" con título "Volume 1" y 180 páginas.
        disfrazado = v(0, "en", False, "Volume 1")
        fuente = FuenteFalsa([disfrazado, v(1, "en", True)], paginas={disfrazado.id_fuente: 179})
        r, estado, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual(sorted(estado.capitulos("ichi-the-witch")), ["1"])
        self.assertEqual(fuente.descargados, [1.0])                  # ni lo bajó
        self.assertEqual(r.fallidas, [])

    def test_tomo_disfrazado_sin_titulo_se_descubre_por_las_paginas(self):
        disfrazado = v(0, "en", False, "")
        fuente = FuenteFalsa([disfrazado, v(1, "en", True)], paginas={disfrazado.id_fuente: 179})
        r, estado, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual(sorted(estado.capitulos("ichi-the-witch")), ["1"])
        self.assertFalse((self.biblioteca / ICHI / f"{ICHI} - Ch. 000.cbz").exists())
        rechazo = estado.serie("ichi-the-witch")["rechazadas"][disfrazado.id_fuente]
        self.assertIsNone(rechazo["hasta"])                          # permanente

    def test_un_capitulo_malo_impide_montar_el_tomo(self):
        rota = v(2, "en", True)
        fuente = FuenteFalsa([v(n, "en", True) for n in (1, 3)] + [rota], paginas={rota.id_fuente: 1})
        ctx = Contexto(reparto={"1": [1, 2, 3], "2": [4]})
        r, estado, _ = self.correr(fuente, ctx=ctx, seguir="todo", organizar="tomos")
        self.assertFalse((self.biblioteca / ICHI / f"{ICHI} - Volume 01.cbz").exists())
        self.assertEqual(len(r.fallidas), 1)
        # Siguiente vez: el tomo ya no se planifica con esa versión (no hay otra): sueltos.
        _, _, acciones = self.correr(fuente, ctx=ctx, seguir="todo", organizar="tomos")
        self.assertFalse(any(type(a).__name__ == "ConstruirTomo" for a in acciones))


class TestTitulos(Base):
    def test_numero_devuelto(self):
        self.assertEqual(titulo_capitulo(80, "th Hunt: Traitor"), "80th Hunt: Traitor")
        self.assertEqual(titulo_capitulo(81, "st Hunt: Put Up"), "81st Hunt: Put Up")
        self.assertEqual(titulo_capitulo(82, "nd Hunt"), "82nd Hunt")
        self.assertEqual(titulo_capitulo(87, "Exchange of Blows"), "Exchange of Blows")
        self.assertEqual(titulo_capitulo(5, ""), "Capítulo 5")
        self.assertEqual(titulo_capitulo(5, "the end"), "the end")       # "the" no es "th"
        self.assertEqual(tomo_en_titulo("Volume 1"), 1)
        self.assertEqual(tomo_en_titulo("Vol. 12"), 12)
        self.assertIsNone(tomo_en_titulo("The Volume Knob"))

    def test_en_el_comicinfo(self):
        fuente = FuenteFalsa([v(80, "en", True, "th Hunt: Traitor")])
        self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertIn("<Title>80th Hunt: Traitor</Title>", self.comicinfo(f"{ICHI} - Ch. 080.cbz"))


# -- Idioma: tu regla del 80 % ------------------------------------------------------------

class TestIdioma(Base):
    def plan(self, versiones, ctx=None, estado=None, **serie):
        cfg = self.cfg(seguir="todo", **serie)
        estado = estado or Estado.cargar(cfg.datos / "estado.json")
        a = analizar(cfg.series[0], estado, versiones)
        return a, planificar(cfg.series[0], a, ctx or Contexto())

    def test_fairy_tail_73_por_ciento_va_en_ingles(self):
        versiones = [v(n, "en", True) for n in range(1, 101)] + [v(n, "es-la") for n in range(1, 74)]
        a, acciones = self.plan(versiones, organizar="capitulos")
        self.assertEqual(a.idioma_principal, "en")
        self.assertEqual({x.version.idioma for x in acciones}, {"en"})

    def test_85_por_ciento_espanol_y_lo_ultimo_en_ingles(self):
        # Caps. 1-85 en es-la (85 %), 86-100 solo en inglés (lo último).
        versiones = [v(n, "en", True) for n in range(1, 101)] + [v(n, "es-la") for n in range(1, 86)]
        a, acciones = self.plan(versiones, organizar="capitulos")
        self.assertEqual(a.idioma_principal, "es")
        idiomas = {x.version.numero: x.version.idioma for x in acciones}
        self.assertEqual({idiomas[n] for n in range(1, 86)}, {"es-la"})
        self.assertEqual({idiomas[n] for n in range(86, 101)}, {"en"})

    def test_tomos_en_espanol_si_estan_completos_y_si_no_en_ingles(self):
        # Tomo 1 (1-3) completo en es-la; tomo 2 (4-6) le falta el 5 en es-la: va en inglés.
        versiones = ([v(n, "en", True) for n in range(1, 10)]
                     + [v(n, "es-la") for n in (1, 2, 3, 4, 6, 7, 8, 9)])
        ctx = Contexto(reparto={"1": [1, 2, 3], "2": [4, 5, 6], "3": [7, 8, 9], "4": [10]})
        a, acciones = self.plan(versiones, ctx=ctx, organizar="tomos")
        self.assertEqual(a.idioma_principal, "es")
        tomos = {x.tomo: x.idioma for x in acciones if hasattr(x, "tomo")}
        self.assertEqual(tomos, {1: "es-la", 2: "en", 3: "es-la"})
        for tomo in acciones:                                         # nunca se mezclan idiomas
            if hasattr(tomo, "tomo"):
                self.assertEqual({x.idioma for x in tomo.versiones}, {tomo.idioma})

    def test_es_peninsular_antes_que_es_la(self):
        versiones = [v(n, "es-la") for n in range(1, 11)] + [v(n, "es", True) for n in range(1, 11)]
        a, acciones = self.plan(versiones, organizar="capitulos")
        self.assertEqual({x.version.idioma for x in acciones}, {"es"})

    def test_el_relleno_en_ingles_se_cambia_cuando_sale_en_espanol(self):
        versiones = [v(n, "en", True) for n in range(1, 11)] + [v(n, "es-la") for n in range(1, 10)]
        r, estado, _ = self.correr(FuenteFalsa(versiones), seguir="todo", organizar="capitulos")
        self.assertEqual(estado.capitulos("ichi-the-witch")["10"]["idioma"], "en")
        # Sale el 10 en español: se cambia; el inglés va a la papelera.
        fuente = FuenteFalsa(versiones + [v(10, "es-la")])
        r, estado, acciones = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual([a.describir().rsplit(" → ", 1)[0] for a in acciones],
                         ["cambiar cap. 10 (en oficial → es-la no oficial)"])
        self.assertEqual(estado.capitulos("ichi-the-witch")["10"]["idioma"], "es-la")
        self.assertIn("<LanguageISO>es</LanguageISO>", self.comicinfo(f"{ICHI} - Ch. 010.cbz"))
        en_papelera = list(self.cfg().papelera.rglob(f"{ICHI} - Ch. 010*.cbz"))
        self.assertEqual(len(en_papelera), 1)

    def test_lo_que_esta_en_un_tomo_no_se_cambia(self):
        estado = Estado.cargar(self.datos / "estado.json")
        estado.registrar_capitulo("ichi-the-witch", "5", {"idioma": "en", "oficial": True, "tomo": 2,
                                                          "archivo": "x", "id_fuente": "y"})
        versiones = [v(n, "es-la") for n in range(1, 11)] + [v(n, "en", True) for n in range(1, 11)]
        a, _ = self.plan(versiones, estado=estado, organizar="capitulos")
        self.assertEqual(a.mejoras, [])


if __name__ == "__main__":
    unittest.main()


class TestNANA(Base):
    def test_reparto_de_los_dos_primeros_tomos(self):
        # Viz: tomo 1 = las dos presentaciones (0.1 y 0.2 en MangaFire), tomo 2 = caps. 1-4.
        # MangaDex los mezcla (reparto dudoso); con el reparto manual quedan bien, y si el
        # tomo 1 ya existe (el "capítulo 0" convertido por `reparar`), no se repite nada.
        from mangaser.reparto import interpretar
        versiones = [v(n, "en", True) for n in (0.1, 0.2, 1, 2, 3, 4, 4.5, 5, 6, 7, 8)]
        mangadex = {"1": [1, 2], "2": [1, 2, 3, 4], "3": [5, 6, 7, 8], "4": [9]}
        for tomo1_existe in (False, True):
            with self.subTest(tomo1_existe=tomo1_existe):
                ctx = Contexto(reparto=mangadex, tomos_existentes={1} if tomo1_existe else set())
                cfg = self.cfg(seguir="todo", reparto="1=0.1-0.2, 2=1-4")
                estado = Estado.cargar(carpeta_temporal() / "e.json")
                a = analizar(cfg.series[0], estado, versiones)
                acciones = planificar(cfg.series[0], a, ctx)
                tomos = {x.tomo: [y.numero for y in x.versiones] for x in acciones if hasattr(x, "tomo")}
                sueltos = [x.version.numero for x in acciones if hasattr(x, "version")]
                esperado = {2: [1, 2, 3, 4, 4.5], 3: [5, 6, 7, 8]}
                if not tomo1_existe:
                    esperado[1] = [0.1, 0.2]
                self.assertEqual(tomos, esperado)
                self.assertEqual(sueltos, [])
        self.assertEqual(interpretar("1=0.1-0.2, 2=1-4"), {1: (0.1, 0.2), 2: (1.0, 4.0)})


class TestSinAtascos(Base):
    def test_capitulos_rotos_en_la_web_no_atascan_la_cola(self):
        from mangaser.fuentes.base import CapituloNoDescargable

        class Rota(FuenteFalsa):
            def descargar(self, serie, version, destino):
                if version.numero in (1, 2, 3):
                    raise CapituloNoDescargable("la web funciona pero este capítulo no")
                super().descargar(serie, version, destino)

        fuente = Rota([v(n) for n in range(1, 11)])
        r, estado, _ = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertFalse(r.fuente_caida)                             # no para
        self.assertEqual(len(fuente.descargados), 7)                 # 4..10 bajan
        # Siguiente hora: no se reintentan (se apartan un día), la cola sigue limpia.
        fuente.descargados.clear()
        _, _, acciones = self.correr(fuente, seguir="todo", organizar="capitulos")
        self.assertEqual(acciones, [])


class TestTopeDiario(Base):
    def test_no_pasa_del_tope_del_dia(self):
        from mangaser.config import desde_dict
        fuente = FuenteFalsa([v(n) for n in range(1, 31)])
        cfg = config(biblioteca=self.biblioteca, datos=self.datos, papelera=self.papelera,
                     seguir="todo", organizar="capitulos")
        cfg = desde_dict({"general": {"biblioteca": str(cfg.biblioteca), "datos": str(cfg.datos),
                                      "papelera": str(cfg.papelera), "max_diario": 12},
                          "serie": [{"nombre": ICHI, "url": "https://mangafire.to/title/x-ichi",
                                     "carpeta": ICHI, "seguir": "todo", "organizar": "capitulos"}]})
        for _ in range(3):                                    # tres pasadas del timer el mismo día
            estado = Estado.cargar(cfg.datos / "estado.json")
            a = analizar(cfg.series[0], estado, fuente.listar_versiones(cfg.series[0]))
            r = ejecutar(planificar(cfg.series[0], a, Contexto()), cfg, estado, lambda s: fuente, 10,
                         self.mensajes.append)
        self.assertEqual(len(fuente.descargados), 12)
        self.assertTrue(r.tope_diario)
        self.assertEqual(Estado.cargar(cfg.datos / "estado.json").descargas_hoy(), 12)

    def test_valores_por_defecto(self):
        cfg = self.cfg()
        self.assertEqual((cfg.max_descargas, cfg.max_diario), (10, 100))
