"""Gestión de espacio: cuánto ocupa cada serie, que nunca se llene el disco
y que la papelera no crezca para siempre.

- Espacio mínimo: antes de cada descarga se mira el espacio libre del disco de
  la biblioteca. Por debajo de `espacio_minimo_gb`, no se descarga nada más
  (se avisa y se sigue en otra ejecución, cuando haya sitio).
- Papelera: lo que mangaser sustituye va a <papelera>/<AAAA-MM-DD>/. Las
  carpetas de fecha con más de `papelera_dias` días se vacían solas.
  SOLO se tocan carpetas con nombre de fecha dentro de la papelera de mangaser.
"""

from __future__ import annotations

import re
import shutil
from datetime import date, datetime
from pathlib import Path

_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def libre_gb(ruta: Path) -> float:
    return shutil.disk_usage(ruta).free / 1024**3


def hay_espacio(ruta: Path, minimo_gb: float) -> bool:
    return libre_gb(ruta) >= minimo_gb


def tamano(ruta: Path) -> int:
    """Bytes de un archivo o de todo lo que hay dentro de una carpeta."""
    if ruta.is_file():
        return ruta.stat().st_size
    if not ruta.is_dir():
        return 0
    return sum(f.stat().st_size for f in ruta.rglob("*") if f.is_file())


def legible(n: float) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad in ("B", "KB") else f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} TB"


def vaciar_papelera(papelera: Path, dias: int, hoy: date | None = None) -> list[Path]:
    """Elimina las carpetas de fecha más antiguas que `dias`. Devuelve las eliminadas.
    dias = 0 desactiva el vaciado."""
    if dias <= 0 or not papelera.is_dir():
        return []
    hoy = hoy or date.today()
    eliminadas = []
    for carpeta in sorted(papelera.iterdir()):
        if not (carpeta.is_dir() and _FECHA.match(carpeta.name)):
            continue                      # nada que no sea una carpeta de fecha
        try:
            fecha = datetime.strptime(carpeta.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if (hoy - fecha).days > dias:
            shutil.rmtree(carpeta)
            eliminadas.append(carpeta)
    return eliminadas
