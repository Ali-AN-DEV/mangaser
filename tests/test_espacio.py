"""Gestión de espacio: papelera con caducidad y límite de espacio libre."""

import unittest
from datetime import date

from mangaser.contexto import Contexto
from mangaser.analisis import analizar
from mangaser.ejecutor import ejecutar
from mangaser.espacio import legible, tamano, vaciar_papelera
from mangaser.estado import Estado
from mangaser.organizadores import planificar

from ayuda import FuenteFalsa, carpeta_temporal, config, v


class TestPapelera(unittest.TestCase):
    def test_vacia_solo_carpetas_de_fecha_antiguas(self):
        papelera = carpeta_temporal()
        for nombre in ["2026-10-01", "2026-12-01", "notas", "2026-13-99"]:
            (papelera / nombre).mkdir()
            (papelera / nombre / "x.cbz").write_bytes(b"x" * 10)
        (papelera / "suelto.txt").write_text("no tocar")
        eliminadas = vaciar_papelera(papelera, 30, hoy=date(2026, 12, 15))
        self.assertEqual([c.name for c in eliminadas], ["2026-10-01"])
        self.assertEqual(sorted(p.name for p in papelera.iterdir()),
                         ["2026-12-01", "2026-13-99", "notas", "suelto.txt"])

    def test_cero_dias_no_vacia(self):
        papelera = carpeta_temporal()
        (papelera / "2000-01-01").mkdir()
        self.assertEqual(vaciar_papelera(papelera, 0), [])

    def test_tamano_y_formato(self):
        carpeta = carpeta_temporal()
        (carpeta / "a").write_bytes(b"x" * 1500)
        (carpeta / "sub").mkdir()
        (carpeta / "sub" / "b").write_bytes(b"x" * 500)
        self.assertEqual(tamano(carpeta), 2000)
        self.assertEqual(legible(2000), "2 KB")
        self.assertEqual(legible(3 * 1024**3), "3.0 GB")


class TestSinEspacio(unittest.TestCase):
    def test_se_para_al_quedarse_sin_espacio(self):
        cfg = config(biblioteca=carpeta_temporal(), datos=carpeta_temporal(), seguir="todo")
        estado = Estado.cargar(cfg.datos / "estado.json")
        fuente = FuenteFalsa([v(1), v(2), v(3)])
        acciones = planificar(cfg.series[0], analizar(cfg.series[0], estado, fuente.versiones), Contexto())
        libres = iter([True, False])               # hay sitio para el 1º, luego no
        r = ejecutar(acciones, cfg, estado, lambda s: fuente, 10, lambda m: None,
                     hay_espacio=lambda: next(libres))
        self.assertTrue(r.sin_espacio)
        self.assertEqual((len(r.hechas), r.pendientes), (1, 2))


if __name__ == "__main__":
    unittest.main()
