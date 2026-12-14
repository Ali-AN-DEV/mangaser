"""Utilidades comunes de las pruebas: fuente falsa y configuraciones de ejemplo."""

from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path

from mangaser.config import desde_dict
from mangaser.fuentes.base import Fuente, FuenteNoDisponible
from mangaser.modelos import Version


def v(numero, idioma="en", oficial=False, titulo=""):
    return Version(float(numero), idioma, oficial, "falsa", f"{idioma}-{numero}-{int(oficial)}", titulo)


class FuenteFalsa(Fuente):
    """Fuente sin red: lista las versiones dadas y "descarga" un CBZ de 3 páginas."""

    nombre = "falsa"

    def __init__(self, versiones=(), caida=False, falla_en=None, caida_en=None, titulo="Serie",
                 primera_pagina=None):
        self._titulo = titulo
        self.primera_pagina = primera_pagina      # bytes de la 1ª página de cada capítulo
        self.versiones = list(versiones)
        self.caida = caida
        self.falla_en = falla_en        # número de capítulo cuya descarga lanza un error
        self.caida_en = caida_en        # número de capítulo en el que "se cae" la fuente
        self.descargados = []

    def disponible(self):
        return not self.caida

    def listar_por_url(self, url):
        if self.caida:
            raise FuenteNoDisponible("bloqueada")
        return self.versiones

    def titulo(self, url):
        return self._titulo

    def descargar(self, serie, version, destino):
        if version.numero == self.caida_en:
            raise FuenteNoDisponible("se cayó a mitad")
        if version.numero == self.falla_en:
            raise RuntimeError("descarga rota")
        with zipfile.ZipFile(destino, "w") as z:
            for i in range(1, 4):
                z.writestr(f"{i:03d}.jpg", self.primera_pagina if (i == 1 and self.primera_pagina) else b"imagen")
            z.writestr("ComicInfo.xml", "<ComicInfo><Title>viejo</Title></ComicInfo>")
        self.descargados.append(version.numero)


def config(biblioteca="/tmp", datos=None, perfil=None, **serie):
    base = {
        "nombre": "Ichi the Witch",
        "carpeta": "Ichi the Witch",
        "url": "https://mangafire.to/title/w5x17-ichi-the-witch",
    }
    base.update(serie)
    general = {"biblioteca": str(biblioteca)}
    if datos:
        general["datos"] = str(datos)
    datos_toml = {"general": general, "serie": [base]}
    if perfil:
        datos_toml["perfiles"] = {"normal": perfil}
    return desde_dict(datos_toml)


def imagen(ancho, alto, formato="JPEG", semilla=0) -> bytes:
    """Imagen de prueba con un dibujo propio (para que el dHash la distinga de otras)."""
    import io
    import random
    from PIL import Image, ImageDraw
    rnd = random.Random(semilla)
    img = Image.new("RGB", (ancho, alto), (255, 255, 255))
    dibujo = ImageDraw.Draw(img)
    for _ in range(12):
        x, y = rnd.randrange(ancho), rnd.randrange(alto)
        color = tuple(rnd.randrange(256) for _ in range(3))
        dibujo.rectangle([x, y, x + ancho // 3, y + alto // 4], fill=color)
    salida = io.BytesIO()
    img.save(salida, formato)
    return salida.getvalue()


def carpeta_temporal() -> Path:
    return Path(tempfile.mkdtemp())
