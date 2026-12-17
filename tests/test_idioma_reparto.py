"""Un idioma por serie y reparto manual en tomos."""

import unittest

from mangaser.acciones import ConstruirTomo, DescargarCapitulo
from mangaser.analisis import analizar
from mangaser.config import ConfigError
from mangaser.contexto import Contexto
from mangaser.estado import Estado
from mangaser.mangaupdates import Publicacion
from mangaser.organizadores import planificar
from mangaser.reparto import RepartoError, dentro, interpretar

from ayuda import carpeta_temporal, config, v


def plan(versiones, ctx=None, estado=None, **serie):
    cfg = config(**serie)
    estado = estado or Estado.cargar(carpeta_temporal() / "e.json")
    a = analizar(cfg.series[0], estado, versiones)
    return a, planificar(cfg.series[0], a, ctx or Contexto())


class TestIdiomaPrincipal(unittest.TestCase):
    def test_orv_espanol_incompleto_va_entero_en_ingles(self):
        versiones = [v(n) for n in range(1, 101)] + [v(n, "es-la") for n in range(1, 57)]
        a, acciones = plan(versiones, seguir="todo", organizar="capitulos")
        self.assertEqual(a.idioma_principal, "en")
        self.assertEqual({x.version.idioma for x in acciones}, {"en"})

    def test_real_le_falta_uno_se_queda_en_espanol_y_rellena(self):
        versiones = [v(n) for n in range(1, 101)] + [v(n, "es-la") for n in range(1, 101) if n != 50]
        a, acciones = plan(versiones, seguir="todo", organizar="capitulos")
        self.assertEqual(a.idioma_principal, "es")                         # español (es-la): 99 % ≥ 80 %
        idiomas = {x.version.numero: x.version.idioma for x in acciones}
        self.assertEqual(idiomas[50], "en")                                # hueco rellenado
        self.assertEqual(sum(i == "es-la" for i in idiomas.values()), 99)

    def test_el_hueco_se_mejora_cuando_sale_en_el_principal(self):
        estado = Estado.cargar(carpeta_temporal() / "e.json")
        estado.registrar_capitulo("ichi-the-witch", "50", {"idioma": "en", "oficial": False})
        versiones = [v(n, "es-la") for n in range(1, 101)] + [v(n) for n in range(1, 101)]
        a, _ = plan(versiones, estado=estado, seguir="todo", organizar="capitulos")
        self.assertEqual([(m.numero, m.mejor.idioma) for m in a.mejoras], [(50, "es-la")])

    def test_en_serie_inglesa_no_propone_cambiar_a_espanol(self):
        estado = Estado.cargar(carpeta_temporal() / "e.json")
        estado.registrar_capitulo("ichi-the-witch", "3", {"idioma": "en", "oficial": False})
        versiones = [v(n) for n in range(1, 101)] + [v(3, "es-la")]
        a, _ = plan(versiones, estado=estado, seguir="todo", organizar="capitulos")
        self.assertEqual(a.idioma_principal, "en")
        self.assertEqual(a.mejoras, [])

    def test_se_mide_sobre_lo_que_te_interesa(self):
        versiones = [v(n) for n in range(1, 111)] + [v(n, "es") for n in range(104, 111)]
        a, _ = plan(versiones, seguir="desde:105", organizar="capitulos")
        self.assertEqual(a.idioma_principal, "es")                         # Ichi: 105-110 completos


class TestReparto(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(interpretar("1-9, 10-18"), {1: (1, 9), 2: (10, 18)})
        self.assertEqual(interpretar("1=0-2, 2=3-4.5"), {1: (0, 2), 2: (3, 4.5)})
        self.assertEqual(interpretar("1-9, 5=37-45, 46-54"), {1: (1, 9), 5: (37, 45), 6: (46, 54)})
        for malo in ("1-a", "9-1", "1-9, 1=10-18", ""):
            with self.subTest(malo=malo), self.assertRaises(RepartoError):
                interpretar(malo)

    def test_extras_van_con_su_capitulo(self):
        self.assertTrue(dentro(9.5, 1, 9))
        self.assertTrue(dentro(4.5, 3, 4))
        self.assertFalse(dentro(0.5, 1, 9))
        self.assertFalse(dentro(10, 1, 9))

    def test_config_invalida(self):
        with self.assertRaisesRegex(ConfigError, "reparto"):
            config(reparto="1-x")
        with self.assertRaisesRegex(ConfigError, "capitulos_por_tomo"):
            config(capitulos_por_tomo=0)

    def test_fairy_tail_capitulos_por_tomo(self):
        versiones = [v(n) for n in range(1, 30)] + [v(9.5), v(18.5)]
        ctx = Contexto(publicacion=Publicacion(3, False))
        _, acciones = plan(versiones, ctx, seguir="todo", capitulos_por_tomo=9)
        tomos = [a for a in acciones if isinstance(a, ConstruirTomo)]
        self.assertEqual([t.tomo for t in tomos], [1, 2, 3])
        self.assertEqual([x.numero for x in tomos[0].versiones], [*range(1, 10), 9.5])
        sueltos = [a.version.numero for a in acciones if isinstance(a, DescargarCapitulo)]
        self.assertEqual(sueltos, [28, 29])                                # después del tomo 3

    def test_extra_solo_en_frances_no_bloquea_el_tomo(self):
        versiones = [v(n) for n in range(82, 91)] + [v(85.5, "fr"), v(86.5)]
        ctx = Contexto()
        _, acciones = plan(versiones, ctx, seguir="todo", reparto="10=82-90")
        tomo = next(a for a in acciones if isinstance(a, ConstruirTomo))
        self.assertEqual([x.numero for x in tomo.versiones], [*range(82, 86), *range(86, 87), 86.5, *range(87, 91)])
        self.assertNotIn(85.5, [x.numero for x in tomo.versiones])

    def test_fairy_tail_reparto_real(self):
        tramos = ", ".join(f"{9*n-8}-{9*n}" for n in range(1, 23)) + ", 199-206, 207-215, 216-224"
        versiones = [v(n) for n in range(1, 227)] + [v(9.5), v(85.5, "fr")]
        ctx = Contexto(publicacion=Publicacion(24, False))     # MangaUpdates aún no cuenta el 25
        _, acciones = plan(versiones, ctx, seguir="todo", reparto=tramos)
        tomos = {a.tomo: [x.numero for x in a.versiones] for a in acciones if isinstance(a, ConstruirTomo)}
        self.assertEqual(sorted(tomos), list(range(1, 26)))          # tu reparto manda: también el 25
        self.assertEqual(tomos[23][-1], 206)
        self.assertEqual((tomos[24][0], tomos[24][-1]), (207, 215))
        self.assertIn(9.5, tomos[1])
        sueltos = [a.version.numero for a in acciones if isinstance(a, DescargarCapitulo)]
        self.assertEqual(sueltos, [225, 226])

    def test_capitulos_por_tomo_sin_mangaupdates_avisa(self):
        ctx = Contexto()
        _, acciones = plan([v(n) for n in range(1, 20)], ctx, seguir="todo", capitulos_por_tomo=9)
        self.assertFalse(any(isinstance(a, ConstruirTomo) for a in acciones))
        self.assertTrue(any("capitulos_por_tomo necesita" in x for x in ctx.avisos))

    def test_tramo_incompleto_no_se_monta(self):
        versiones = [v(n) for n in range(1, 19) if n != 12]
        ctx = Contexto()
        _, acciones = plan(versiones, ctx, seguir="todo", reparto="1-9, 10-18")
        self.assertEqual([a.tomo for a in acciones if isinstance(a, ConstruirTomo)], [1])
        self.assertTrue(any("faltan en la fuente los caps. 12" in x for x in ctx.avisos))

    def test_nana_corriges_solo_los_tomos_dudosos(self):
        reparto_md = {"1": [1, 2], "2": [1, 2, 3, 4, 4.5], "3": [5, 6], "4": [7]}
        versiones = [v(n) for n in (0, 0.1, 0.2, 1, 2, 3, 4, 4.5, 5, 6, 7)]
        ctx = Contexto(reparto=reparto_md)
        _, acciones = plan(versiones, ctx, seguir="todo", reparto="1=0-2, 2=3-4")
        tomos = {a.tomo: [x.numero for x in a.versiones] for a in acciones if isinstance(a, ConstruirTomo)}
        self.assertEqual(tomos[1], [0, 0.1, 0.2, 1, 2])
        self.assertEqual(tomos[2], [3, 4, 4.5])
        self.assertEqual(tomos[3], [5, 6])                                 # el 3 sigue de MangaDex
        self.assertEqual(ctx.confirmados, [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
