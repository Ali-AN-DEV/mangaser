"""ComicInfo.xml: los metadatos dentro del CBZ que leen Komga y Komf.

Un CBZ es un ZIP de imágenes. Para añadir ComicInfo.xml se crea un ZIP
NUEVO copiando las imágenes tal cual (sin recomprimir: ZIP_STORED, porque
JPG/PNG/WebP ya están comprimidos) y se añade el XML.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

# Códigos de idioma de MangaFire -> ISO 639-1 que entienden los lectores.
IDIOMA_ISO = {"es-la": "es", "pt-br": "pt"}

# Tipo de obra -> campo Manga de ComicInfo.
SENTIDO_LECTURA = {
    "manga": "YesAndRightToLeft",   # de derecha a izquierda
    "manhwa": "Yes",                # estilo manga, pero de izquierda a derecha
}


@dataclass(frozen=True)
class Metadatos:
    serie: str
    numero: str                 # "47", "15.5"
    titulo: str = ""
    volumen: int | None = None
    idioma: str = ""
    tipo: str = "manga"
    web: str = ""
    notas: str = ""             # procedencia: útil para depurar y para las mejoras


def xml(meta: Metadatos) -> bytes:
    raiz = ET.Element(
        "ComicInfo",
        {
            "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
            "xmlns:xsd": "http://www.w3.org/2001/XMLSchema",
        },
    )
    campos = [
        ("Title", meta.titulo),
        ("Series", meta.serie),
        ("Number", meta.numero),
        ("Volume", str(meta.volumen) if meta.volumen is not None else ""),
        ("Notes", meta.notas),
        ("Web", meta.web),
        ("LanguageISO", IDIOMA_ISO.get(meta.idioma, meta.idioma)),
        ("Manga", SENTIDO_LECTURA.get(meta.tipo, "Unknown")),
    ]
    for nombre, valor in campos:
        if valor:
            ET.SubElement(raiz, nombre).text = valor
    ET.indent(raiz)
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


def escribir_con_comicinfo(origen: Path, destino: Path, meta: Metadatos) -> int:
    """Copia el CBZ `origen` en `destino` con un ComicInfo.xml nuevo.

    Si el origen ya traía un ComicInfo, se sustituye. Devuelve el número de páginas.
    """
    paginas = 0
    with zipfile.ZipFile(origen) as entrada, zipfile.ZipFile(
        destino, "w", compression=zipfile.ZIP_STORED
    ) as salida:
        for info in sorted(entrada.infolist(), key=lambda i: i.filename):
            if info.is_dir() or Path(info.filename).name.lower() == "comicinfo.xml":
                continue
            salida.writestr(info, entrada.read(info.filename), compress_type=zipfile.ZIP_STORED)
            paginas += 1
        if paginas == 0:
            raise ValueError(f"{origen.name} no contiene ninguna página")
        salida.writestr("ComicInfo.xml", xml(meta), compress_type=zipfile.ZIP_DEFLATED)
    return paginas
