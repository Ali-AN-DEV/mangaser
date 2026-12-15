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
from dataclasses import dataclass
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


# -- Estimación antes de descargar -------------------------------------------------

MB = 1024**2
MEDIA_POR_TIPO = {"manga": 10 * MB, "manhwa": 20 * MB}   # medias de referencia (Ichi: ~11 MB/cap.)


@dataclass
class Estimacion:
    descargas: int = 0          # capítulos que se van a descargar
    reutilizados: int = 0       # capítulos sueltos que pasan a un tomo (se copian y van a la papelera)
    media: int = 0              # bytes por capítulo
    medida: bool = False        # True: media de tus archivos; False: media de referencia

    @property
    def bytes(self) -> int:
        return (self.descargas + self.reutilizados) * self.media


def media_por_capitulo(serie, config, estado) -> tuple[int, bool]:
    """Tamaño medio de un capítulo de ESTA serie, medido con lo que ya tienes."""
    tamanos = []
    for ficha in estado.capitulos(serie.clave).values():
        if ficha.get("tomo") is None and ficha.get("archivo"):
            ruta = config.biblioteca / ficha["archivo"]
            if ruta.is_file():
                tamanos.append(ruta.stat().st_size)
    if tamanos:
        return sum(tamanos) // len(tamanos), True
    for ficha in estado.tomos(serie.clave).values():          # tomos montados por mangaser
        ruta = config.biblioteca / ficha.get("archivo", "")
        if ruta.is_file() and ficha.get("capitulos"):
            return ruta.stat().st_size // len(ficha["capitulos"]), True
    if serie.tengo_hasta:                                     # tus tomos adoptados
        ocupado = tamano(config.biblioteca / serie.carpeta)
        if ocupado:
            return int(ocupado / serie.tengo_hasta), True
    return MEDIA_POR_TIPO.get(serie.tipo, 10 * MB), False


def estimar(serie, acciones, config, estado) -> Estimacion:
    from .acciones import ConstruirTomo
    from .ejecutor import descargas_necesarias

    e = Estimacion()
    e.media, e.medida = media_por_capitulo(serie, config, estado)
    for accion in acciones:
        n = descargas_necesarias(accion, estado)
        e.descargas += n
        if isinstance(accion, ConstruirTomo):
            e.reutilizados += len(accion.versiones) - n
    return e


def resumen_espacio(total_bytes: int, config) -> list[str]:
    """Líneas para check/run: cuánto ocupará y cuánto quedará libre."""
    if not config.biblioteca.is_dir():
        return []
    libre = shutil.disk_usage(config.biblioteca).free
    despues = libre - total_bytes
    minimo = config.espacio_minimo_gb * 1024**3
    lineas = [f"Espacio: ≈ {legible(total_bytes)} a ocupar · libre ahora {legible(libre)}"
              f" → después ≈ {legible(max(despues, 0))} (mínimo {config.espacio_minimo_gb:g} GB)"]
    if despues < minimo:
        lineas.append(f"⚠ No cabe todo: se descargará hasta que queden {config.espacio_minimo_gb:g} GB libres "
                      "y se parará, avisando. Libera espacio o descarga por partes.")
    return lineas
