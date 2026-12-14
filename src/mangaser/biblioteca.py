"""Lo que ya hay en la biblioteca: carpetas de series y qué tomos/capítulos contienen.

Solo LEE. Lo usa `mangaser add` para adoptar una serie que ya tienes sin
preguntarte nada: encuentra su carpeta y deduce hasta dónde la tienes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .modelos import slug

# "Volume 07", "Vol. 7", "Vol.07", "Tomo 7", "v07" (al final o separado)
_TOMO = re.compile(r"(?:\bvolume|\bvol\.?|\btomo|\bv)\s*0*(\d+)(?!\d)", re.IGNORECASE)
# "Chapter 047", "Ch. 47", "Ch.15.5", "Capítulo 3", "c047"
_CAPITULO = re.compile(r"(?:\bchapter|\bch\.?|\bcap[ií]tulo|\bc)\s*0*(\d+(?:\.\d)?)(?![\d])", re.IGNORECASE)

# Caracteres que dan problemas en Samba/Windows en nombres de carpeta.
_PROHIBIDOS = re.compile(r'[\\/:*?"<>|]')


@dataclass
class Contenido:
    tomos: set[int] = field(default_factory=set)
    capitulos: set[float] = field(default_factory=set)
    otros: list[str] = field(default_factory=list)      # archivos que no se han podido interpretar

    @property
    def vacio(self) -> bool:
        return not (self.tomos or self.capitulos or self.otros)


def analizar_carpeta(carpeta: Path) -> Contenido:
    c = Contenido()
    if not carpeta.is_dir():
        return c
    for archivo in sorted(carpeta.iterdir()):
        if archivo.suffix.lower() not in (".cbz", ".cbr", ".zip", ".epub", ".pdf"):
            continue
        nombre = archivo.stem
        if m := _CAPITULO.search(nombre):
            c.capitulos.add(float(m.group(1)))
        elif m := _TOMO.search(nombre):
            c.tomos.add(int(m.group(1)))
        else:
            c.otros.append(archivo.name)
    return c


def buscar_carpeta(biblioteca: Path, titulos: list[str]) -> str | None:
    """Carpeta existente cuyo nombre coincide (ignorando mayúsculas, tildes y signos)
    con alguno de los títulos. Si hay varias, la de coincidencia exacta."""
    if not biblioteca.is_dir():
        return None
    buscados = {slug(t) for t in titulos if t}
    for carpeta in sorted(biblioteca.iterdir()):
        if carpeta.is_dir() and slug(carpeta.name) in buscados:
            return carpeta.name
    return None


def nombre_carpeta(titulo: str) -> str:
    """Nombre seguro para una carpeta nueva: 'Re:Zero' -> 'Re Zero'."""
    limpio = _PROHIBIDOS.sub(" ", titulo)
    return re.sub(r"\s+", " ", limpio).strip(" .") or "Serie sin nombre"
