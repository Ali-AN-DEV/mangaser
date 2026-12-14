"""Seguimiento, perfil, análisis y planificación: todo sin red ni disco."""

import unittest

from mangaser.acciones import DescargarCapitulo, FijarLineaBase
from mangaser.analisis import analizar
from mangaser.estado import Estado
from mangaser.mangadex import interpretar_aggregate
from mangaser.modelos import Perfil, numero_en_archivo, numero_normal, slug
from mangaser.organizadores import planificar
from mangaser.perfil import mejor, puntuacion
from mangaser.seguimiento import SeguimientoError, interpretar

from ayuda import carpeta_temporal, config, v


class TestSeguimiento(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(str(interpretar("todo")), "todo")
        self.assertEqual(str(interpretar("desde:120")), "desde:120")
        self.assertEqual(str(interpretar("lista: 1-10, 35 +nuevos")), "lista:1-10,35+nuevos")

    def test_interesa(self):
        self.assertTrue(interpretar("desde:120").interesa(120, None))
        self.assertFalse(interpretar("desde:120").interesa(119.5, None))
        lista = interpretar("lista:1-3,7")
        self.assertEqual([n for n in range(1, 10) if lista.interesa(n, 5)], [1, 2, 3, 7])
        lista_mas = interpretar("lista:1-3+nuevos")
        self.assertEqual([n for n in range(1, 10) if lista_mas.interesa(n, 7)], [1, 2, 3, 8, 9])
        self.assertFalse(interpretar("pausa").interesa(1, None))
        self.assertFalse(interpretar("nuevos").interesa(50, None))   # sin línea base, nada

    def test_errores(self):
        for malo in ("algunos", "desde:x", "lista:", "lista:10-1", "lista:a-b"):
            with self.subTest(malo=malo), self.assertRaises(SeguimientoError):
                interpretar(malo)


class TestPerfil(unittest.TestCase):
    perfil = Perfil(idiomas=("es", "es-la", "en"))

    def test_orden_de_preferencia(self):
        orden = sorted(
            [v(1, "en"), v(1, "es-la"), v(1, "en", True), v(1, "es", True), v(1, "es")],
            key=lambda x: puntuacion(x, self.perfil), reverse=True,
        )
        self.assertEqual([(x.idioma, x.oficial) for x in orden],
                         [("es", True), ("es", False), ("es-la", False), ("en", True), ("en", False)])

    def test_idioma_fuera_del_perfil_no_se_elige(self):
        self.assertIsNone(mejor([v(1, "pt-br"), v(1, "ja")], self.perfil))


class TestAnalisisYPlan(unittest.TestCase):
    def setUp(self):
        self.estado = Estado.cargar(carpeta_temporal() / "estado.json")

    def plan(self, versiones, **serie):
        cfg = config(**serie)
        a = analizar(cfg.series[0], self.estado, versiones)
        return a, planificar(cfg.series[0], a)

    def test_jaadugar_al_dia_no_hace_nada(self):
        versiones = [v(n) for n in range(1, 47)] + [v(15.5)] + [v(n, "pt-br") for n in range(1, 18)]
        a, acciones = self.plan(versiones, tengo_hasta=46)
        self.assertEqual(acciones, [])
        self.assertEqual(a.capitulos_por_idioma, {"en": 47, "pt-br": 17})

    def test_nuevos_sin_linea_base_solo_la_fija(self):
        a, acciones = self.plan([v(n) for n in range(1, 111)])
        self.assertEqual(len(acciones), 1)
        self.assertIsInstance(acciones[0], FijarLineaBase)
        self.assertEqual(acciones[0].numero, 110)

    def test_nuevos_con_linea_base_guardada(self):
        self.estado.fijar_linea_base("ichi-the-witch", 108)
        _, acciones = self.plan([v(n) for n in range(1, 111)])
        self.assertEqual([a.version.numero for a in acciones], [109, 110])

    def test_desde_elige_espanol_si_existe(self):
        versiones = [v(n) for n in range(100, 111)] + [v(n, "es") for n in range(104, 111)]
        _, acciones = self.plan(versiones, seguir="desde:105")
        self.assertTrue(all(isinstance(a, DescargarCapitulo) for a in acciones))
        self.assertEqual([(a.version.numero, a.version.idioma) for a in acciones],
                         [(n, "es") for n in range(105, 111)])
        self.assertEqual(acciones[0].relativo, "Ichi the Witch/Ichi the Witch - Ch. 105.cbz")

    def test_numeracion_rara_de_tokyo_ghoul_se_ignora(self):
        versiones = [v(9), v(9.001), v(9.134), v(9.5), v(10), v(19.1)]
        a, acciones = self.plan(versiones, seguir="todo")
        self.assertEqual(a.ignorados_raros, [9.001, 9.134])
        self.assertEqual([x.version.numero for x in acciones], [9, 9.5, 10, 19.1])

    def test_ya_descargados_no_se_repiten(self):
        self.estado.registrar_capitulo("ichi-the-witch", "1", {"idioma": "en", "oficial": False})
        _, acciones = self.plan([v(1), v(2)], seguir="todo")
        self.assertEqual([a.version.numero for a in acciones], [2])

    def test_mejora_se_informa(self):
        self.estado.registrar_capitulo("ichi-the-witch", "1", {"idioma": "en", "oficial": False})
        a, _ = self.plan([v(1), v(1, "es")], seguir="todo")
        self.assertEqual(len(a.mejoras), 1)
        self.assertEqual(a.mejoras[0].mejor.idioma, "es")

    def test_solo_tomos_aun_no_hace_nada(self):
        _, acciones = self.plan([v(1), v(2)], seguir="todo", organizar="solo_tomos")
        self.assertEqual(acciones, [])

    def test_pausa(self):
        _, acciones = self.plan([v(1), v(2)], seguir="pausa")
        self.assertEqual(acciones, [])


class TestVarios(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(slug("A Witch's Life in Mongol"), "a-witchs-life-in-mongol")
        self.assertEqual(slug("Adiós, Eri"), "adios-eri")

    def test_numeros(self):
        self.assertEqual(numero_en_archivo(47), "047")
        self.assertEqual(numero_en_archivo(15.5), "015.5")
        self.assertEqual(numero_en_archivo(1100), "1100")
        self.assertTrue(numero_normal(46.5))
        self.assertFalse(numero_normal(9.001))

    def test_aggregate_con_listas_vacias(self):
        self.assertEqual(interpretar_aggregate({"volumes": []}), {})
        datos = {"volumes": {"1": {"chapters": {"1": {"chapter": "1"}, "1.5": {"chapter": "1.5"}}},
                             "none": {"chapters": []}}}
        self.assertEqual(interpretar_aggregate(datos), {"1": [1.0, 1.5], "none": []})


if __name__ == "__main__":
    unittest.main()
