"""Fase 6: secretos, Discord, Kuma, Komga y su uso en `run` (sin red: todo simulado)."""

import os
import unittest
from unittest import mock

from mangaser import avisos
from mangaser.avisos import cargar_secretos, discord_enviar, kuma_latido, resumen

from ayuda import FuenteFalsa, carpeta_temporal, v


class Respuesta:
    def raise_for_status(self):
        pass

    def json(self):
        return {"name": "Manga"}


class TestSecretos(unittest.TestCase):
    def test_leer_env_y_permisos(self):
        ruta = carpeta_temporal() / ".env"
        ruta.write_text('# comentario\nKOMGA_API_KEY=abc\nDISCORD_WEBHOOK="https://d/x"\n\nKUMA_PUSH=http://k/api/push/T\n')
        os.chmod(ruta, 0o600)
        s = cargar_secretos(ruta)
        self.assertEqual((s.komga_api_key, s.discord_webhook, s.kuma_push, s.aviso_permisos),
                         ("abc", "https://d/x", "http://k/api/push/T", ""))
        os.chmod(ruta, 0o644)
        self.assertIn("chmod 600", cargar_secretos(ruta).aviso_permisos)

    def test_sin_env(self):
        self.assertEqual(cargar_secretos(carpeta_temporal() / ".env").discord_webhook, "")


class TestIntegraciones(unittest.TestCase):
    def test_kuma_admite_la_url_copiada_de_kuma(self):
        with mock.patch.object(avisos.requests, "get", return_value=Respuesta()) as get:
            kuma_latido("http://localhost:3001/api/push/TOKEN?status=up&msg=OK&ping=", False, "sin espacio")
        url, = get.call_args.args
        self.assertEqual(url, "http://localhost:3001/api/push/TOKEN")
        self.assertEqual(get.call_args.kwargs["params"]["status"], "down")

    def test_discord_parte_mensajes_largos(self):
        with mock.patch.object(avisos.requests, "post", return_value=Respuesta()) as post:
            discord_enviar("https://d/x", "\n".join(f"línea {i} " + "x" * 80 for i in range(60)))
        self.assertGreater(post.call_count, 1)
        self.assertTrue(all(len(c.kwargs["json"]["content"]) <= 2000 for c in post.call_args_list))

    def test_resumen(self):
        texto = resumen({"Jaadugar": ["cap. 47 (en no oficial, 25 págs.)"]}, ["cap. 48: error"], 3)
        self.assertIn("**Jaadugar**", texto)
        self.assertIn("1 fallida", texto)
        self.assertIn("3 pendiente", texto)


class TestRunConAvisos(unittest.TestCase):
    """`mangaser run` de principio a fin con fuente falsa e integraciones simuladas."""

    def preparar(self, versiones, caida=False):
        import mangaser.fuentes as F
        self.dir = carpeta_temporal()
        (self.dir / "M").mkdir()
        self.config = self.dir / "series.toml"
        self.config.write_text(
            f'[general]\nbiblioteca = "{self.dir}/M"\ndatos = "{self.dir}/d"\n'
            f'[komga]\nurl = "http://komga:25600"\nbiblioteca_id = "LIB"\n'
            '[[serie]]\nnombre = "Ichi"\ncarpeta = "Ichi"\nurl = "https://mangafire.to/title/x-ichi"\n'
            'seguir = "todo"\norganizar = "capitulos"\n')
        env = self.dir / ".env"
        env.write_text("KOMGA_API_KEY=k\nDISCORD_WEBHOOK=https://d/x\nKUMA_PUSH=http://kuma/api/push/T\n")
        os.chmod(env, 0o600)
        falsa = FuenteFalsa(versiones, caida=caida)
        falsa.nombre = "mangafire"
        F._creadas["mangafire.to"] = falsa

    def correr(self, *extra):
        from mangaser.cli import main
        llamadas = {"komga": [], "discord": [], "kuma": []}
        with mock.patch.object(avisos, "komga_escanear", lambda *a: llamadas["komga"].append(a)), \
             mock.patch.object(avisos, "discord_enviar", lambda w, t: llamadas["discord"].append(t)), \
             mock.patch.object(avisos, "kuma_latido", lambda p, ok, m: llamadas["kuma"].append((ok, m))), \
             mock.patch("builtins.print"):
            codigo = main(["--config", str(self.config), "run", *extra])
        return codigo, llamadas

    def tearDown(self):
        import mangaser.fuentes as F
        F._creadas.clear()

    def test_con_novedades_escanea_avisa_y_late(self):
        self.preparar([v(1), v(2)])
        codigo, ll = self.correr()
        self.assertEqual(codigo, 0)
        self.assertEqual(ll["komga"], [("http://komga:25600", "LIB", "k")])
        self.assertIn("**Ichi**", ll["discord"][0])
        self.assertEqual(ll["kuma"], [(True, "2 novedad(es)")])

    def test_sin_novedades_solo_late(self):
        self.preparar([v(1)])
        self.correr()
        codigo, ll = self.correr()
        self.assertEqual((codigo, ll["komga"], ll["discord"]), (0, [], []))
        self.assertEqual(ll["kuma"], [(True, "sin novedades")])

    def test_fuente_caida_no_late(self):
        self.preparar([v(1)], caida=True)
        codigo, ll = self.correr()
        self.assertEqual((codigo, ll["kuma"], ll["discord"]), (3, [], []))

    def test_silencioso(self):
        self.preparar([v(1)])
        codigo, ll = self.correr("--silencioso")
        self.assertEqual((codigo, ll["komga"], ll["discord"], ll["kuma"]), (0, [], [], []))

    def test_importar_sin_limite_y_con_avisos(self):
        from mangaser.cli import main
        import mangaser.mangadex as MD
        self.preparar([v(n) for n in range(1, 31)])
        falsa = __import__("mangaser.fuentes", fromlist=["x"])._creadas["mangafire.to"]
        llamadas = {"discord": [], "kuma": []}
        with mock.patch.object(avisos, "komga_escanear", lambda *a: None), \
             mock.patch.object(avisos, "discord_enviar", lambda w, t: llamadas["discord"].append(t)), \
             mock.patch.object(avisos, "kuma_latido", lambda p, ok, m: llamadas["kuma"].append(ok)), \
             mock.patch.object(MD, "buscar", lambda t: []), mock.patch("builtins.print"):
            codigo = main(["--config", str(self.config), "importar", "--si",
                           "https://mangafire.to/title/x-ichi"])            # ya la sigue: se incluye
        self.assertEqual(codigo, 0)
        self.assertEqual(len(falsa.descargados), 30)                      # más de 20: sin límite
        self.assertTrue(llamadas["discord"] and llamadas["kuma"] == [True])

    def test_sin_espacio_avisa_ya(self):
        self.preparar([v(1)])
        with mock.patch("mangaser.espacio.hay_espacio", return_value=False):
            codigo, ll = self.correr()
        self.assertEqual(codigo, 6)
        self.assertEqual(ll["kuma"], [(False, "sin espacio en el disco")])
        self.assertIn("libres", ll["discord"][0])


if __name__ == "__main__":
    unittest.main()
