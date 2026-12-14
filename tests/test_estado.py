import json
import unittest

from mangaser.estado import Estado

from ayuda import carpeta_temporal


class TestEstado(unittest.TestCase):
    def setUp(self):
        self.ruta = carpeta_temporal() / "sub" / "estado.json"

    def test_sin_archivo_empieza_vacio(self):
        estado = Estado.cargar(self.ruta)
        self.assertEqual(estado.capitulos("x"), {})
        self.assertIsNone(estado.ultimo_capitulo("x"))
        self.assertIsNone(estado.linea_base("x"))

    def test_guardar_y_volver_a_cargar(self):
        estado = Estado.cargar(self.ruta)
        estado.registrar_capitulo("x", "47", {"idioma": "en", "oficial": False})
        estado.registrar_capitulo("x", "46.5", {"idioma": "en", "oficial": False})
        estado.fijar_linea_base("x", 46)
        estado.guardar()
        self.assertFalse(self.ruta.with_name("estado.json.tmp").exists())  # no queda el temporal
        otra = Estado.cargar(self.ruta)
        self.assertEqual(otra.ultimo_capitulo("x"), 47.0)
        self.assertEqual(otra.linea_base("x"), 46)

    def test_formato_desconocido(self):
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text(json.dumps({"version": 99}))
        with self.assertRaises(ValueError):
            Estado.cargar(self.ruta)


if __name__ == "__main__":
    unittest.main()
