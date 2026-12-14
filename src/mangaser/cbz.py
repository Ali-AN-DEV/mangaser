"""Herramientas de CBZ: montar tomos y poner portadas. Sustituye a cbz-merge y cbz-cover.

Reglas:
  - Las imágenes se copian tal cual (ZIP_STORED, sin recomprimir): calidad intacta.
  - Se escribe en un .tmp y se renombra al final (nunca queda un archivo a medias).
  - Al cambiar una portada, la anterior NO se borra: se mueve al final del
    archivo como "zzzz_portada_anterior_N" (lección aprendida con cbz-cover).
"""

from __future__ import annotations

import os
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .comicinfo import Metadatos, xml

IMAGENES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".jxl", ".bmp")
PORTADA = "0000_portada"
ANTERIOR = "zzzz_portada_anterior"


def es_imagen(nombre: str) -> bool:
    return PurePosixPath(nombre).suffix.lower() in IMAGENES


def paginas(cbz: Path) -> list[str]:
    """Imágenes del CBZ en orden de lectura (orden natural del nombre)."""
    with zipfile.ZipFile(cbz) as z:
        return sorted((i.filename for i in z.infolist() if not i.is_dir() and es_imagen(i.filename)),
                      key=_clave_natural)


def _clave_natural(nombre: str):
    import re
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", nombre)]


def extension_de(nombre_o_url: str) -> str:
    sufijo = PurePosixPath(nombre_o_url.split("?")[0]).suffix.lower()
    return sufijo if sufijo in IMAGENES else ".jpg"


@dataclass(frozen=True)
class Portada:
    datos: bytes
    extension: str = ".jpg"


# -- Montar un tomo ------------------------------------------------------------

def montar_tomo(capitulos: list[Path], destino: Path, meta: Metadatos,
                portada: Portada | None = None) -> int:
    """Junta los capítulos (en el orden dado) en un único CBZ. Devuelve el nº de páginas.

    Páginas renombradas 'CC_PPP.ext' (capítulo, página) para que el orden sea
    inequívoco en cualquier lector. La portada, si la hay, va la primera.
    """
    temporal = destino.with_name(destino.name + ".tmp")
    total = 0
    try:
        with zipfile.ZipFile(temporal, "w", compression=zipfile.ZIP_STORED) as salida:
            if portada:
                salida.writestr(PORTADA + portada.extension, portada.datos)
            for ci, cap in enumerate(capitulos, 1):
                imagenes = paginas(cap)
                if not imagenes:
                    raise ValueError(f"{cap.name} no tiene páginas")
                with zipfile.ZipFile(cap) as entrada:
                    for pi, nombre in enumerate(imagenes, 1):
                        salida.writestr(f"{ci:02d}_{pi:03d}{extension_de(nombre)}", entrada.read(nombre))
                        total += 1
            salida.writestr("ComicInfo.xml", xml(meta), compress_type=zipfile.ZIP_DEFLATED)
        _a_disco(temporal)
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)
    return total


# -- Poner o cambiar la portada de un CBZ existente ------------------------------

def poner_portada(cbz: Path, portada: Portada | None = None, pagina: int | None = None) -> str:
    """Pone como primera página una imagen externa (`portada`) o la página nº `pagina` (1 = primera).

    - Con `pagina`, esa página se MUEVE al principio (no se duplica).
    - Si ya había una portada puesta por esta herramienta, se conserva al final
      del archivo ("zzzz_portada_anterior_N"); nunca se pierde nada.
    Devuelve una descripción de lo hecho.
    """
    if (portada is None) == (pagina is None):
        raise ValueError("indica una imagen o un número de página (solo una de las dos cosas)")

    with zipfile.ZipFile(cbz) as entrada:
        infos = [i for i in entrada.infolist() if not i.is_dir()]
        imagenes = sorted((i.filename for i in infos if es_imagen(i.filename)), key=_clave_natural)
        anteriores = [n for n in imagenes if PurePosixPath(n).stem == PORTADA]
        previas_conservadas = sum(PurePosixPath(n).stem.startswith(ANTERIOR) for n in imagenes)

        if pagina is not None:
            if not 1 <= pagina <= len(imagenes):
                raise ValueError(f"la página {pagina} no existe (hay {len(imagenes)})")
            elegida = imagenes[pagina - 1]
            nueva = Portada(entrada.read(elegida), extension_de(elegida))
            omitir = {elegida}
            descripcion = f"página {pagina} ({PurePosixPath(elegida).name}) movida al principio"
        else:
            nueva, omitir = portada, set()
            descripcion = "imagen externa añadida como portada"

        temporal = cbz.with_name(cbz.name + ".tmp")
        try:
            with zipfile.ZipFile(temporal, "w", compression=zipfile.ZIP_STORED) as salida:
                salida.writestr(PORTADA + nueva.extension, nueva.datos)
                for info in infos:
                    nombre = info.filename
                    if nombre in omitir:
                        continue
                    if nombre in anteriores:      # la portada anterior va al final
                        previas_conservadas += 1
                        conservada = f"{ANTERIOR}_{previas_conservadas}{extension_de(nombre)}"
                        salida.writestr(conservada, entrada.read(nombre))
                        descripcion += f"; la portada anterior se conserva como {conservada}"
                        continue
                    tipo = zipfile.ZIP_STORED if es_imagen(nombre) else zipfile.ZIP_DEFLATED
                    salida.writestr(info, entrada.read(nombre), compress_type=tipo)
            _a_disco(temporal)
            os.replace(temporal, cbz)
        finally:
            temporal.unlink(missing_ok=True)
    return descripcion


def _a_disco(ruta: Path) -> None:
    with open(ruta, "rb") as f:
        os.fsync(f.fileno())
