"""Estado persistente: qué capítulos hay en el almacén y en qué tomo va cada uno.

Se guarda en JSON con escritura ATÓMICA:
  1. se escribe un archivo .tmp en la misma carpeta,
  2. se fuerza a disco (fsync),
  3. se renombra encima del original (os.replace).
Un renombrado dentro del mismo disco es atómico: si se va la luz a mitad,
queda el archivo viejo o el nuevo, nunca uno a medias.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

RUTA_DATOS_POR_DEFECTO = Path("~/.local/share/mangaser").expanduser()
VERSION_FORMATO = 1


def carpeta_datos() -> Path:
    """MANGASER_DATA permite usar otra carpeta (útil en pruebas)."""
    return Path(os.environ.get("MANGASER_DATA", RUTA_DATOS_POR_DEFECTO)).expanduser()


class Estado:
    """Envoltorio sencillo sobre un diccionario guardado en estado.json.

    Estructura:
    {
      "version": 1,
      "series": {
        "jaadugar": {
          "capitulos": {
            "47": {"idioma": "en", "oficial": false, "fuente": "mangafire",
                   "id_fuente": "123", "tomo": 7, "fecha": "2026-12-14T10:00:00"}
          }
        }
      }
    }
    """

    def __init__(self, ruta: Path, datos: dict[str, Any]):
        self.ruta = ruta
        self.datos = datos

    # -- lectura -----------------------------------------------------------

    @classmethod
    def cargar(cls, ruta: Path | None = None) -> "Estado":
        ruta = ruta or carpeta_datos() / "estado.json"
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            datos = {"version": VERSION_FORMATO, "series": {}}
        if datos.get("version") != VERSION_FORMATO:
            raise ValueError(
                f"{ruta} tiene un formato desconocido (version={datos.get('version')})"
            )
        return cls(ruta, datos)

    def capitulos(self, clave_serie: str) -> dict[str, dict[str, Any]]:
        """Capítulos de una serie en el almacén: {"47": {...}, ...}."""
        return self.datos["series"].get(clave_serie, {}).get("capitulos", {})

    def ultimo_capitulo(self, clave_serie: str) -> float | None:
        numeros = [float(n) for n in self.capitulos(clave_serie)]
        return max(numeros) if numeros else None

    # -- escritura (se usará desde la fase 3) ---------------------------------

    def guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.ruta.with_name(self.ruta.name + ".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, self.ruta)
