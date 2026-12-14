import json
import tempfile
import unittest
from pathlib import Path

from mangaser.estado import Estado


class TestEstado(unittest.TestCase):
    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp())
        self.ruta = self.carpeta / "sub" / "estado.json"

    def test_sin_archivo_empieza_vacio(self):
        estado = Estado.cargar(self.ruta)
        self.assertEqual(estado.capitulos("jaadugar"), {})
        self.assertIsNone(estado.ultimo_capitulo("jaadugar"))

    def test_guardar_y_volver_a_cargar(self):
        estado = Estado.cargar(self.ruta)
        estado.datos["series"]["jaadugar"] = {
            "capitulos": {"47": {"idioma": "en", "oficial": False}, "46.5": {"idioma": "en", "oficial": False}}
        }
        estado.guardar()
        self.assertFalse(self.ruta.with_name("estado.json.tmp").exists())  # no queda el temporal
        otra = Estado.cargar(self.ruta)
        self.assertEqual(otra.ultimo_capitulo("jaadugar"), 47.0)

    def test_formato_desconocido(self):
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text(json.dumps({"version": 99}))
        with self.assertRaises(ValueError):
            Estado.cargar(self.ruta)


if __name__ == "__main__":
    unittest.main()
