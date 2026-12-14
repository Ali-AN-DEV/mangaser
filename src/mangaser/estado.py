"""Estado persistente de cada serie.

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

VERSION_FORMATO = 1


class Estado:
    """Envoltorio sencillo sobre un diccionario guardado en estado.json.

    Estructura:
    {
      "version": 1,
      "series": {
        "ichi-the-witch": {
          "linea_base": 110,                 # solo para seguir = "nuevos"
          "capitulos": {
            "111": {"idioma": "en", "oficial": false, "fuente": "mangafire",
                    "id_fuente": "123", "archivo": "Ichi the Witch/Ichi the Witch - Ch. 111.cbz",
                    "fecha": "2026-12-14T21:00:00"}
          }
        }
      }
    }
    """

    def __init__(self, ruta: Path, datos: dict[str, Any]):
        self.ruta = ruta
        self.datos = datos

    @classmethod
    def cargar(cls, ruta: Path) -> "Estado":
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            datos = {"version": VERSION_FORMATO, "series": {}}
        if datos.get("version") != VERSION_FORMATO:
            raise ValueError(
                f"{ruta} tiene un formato desconocido (version={datos.get('version')})"
            )
        return cls(ruta, datos)

    # -- lectura -----------------------------------------------------------

    def serie(self, clave: str) -> dict[str, Any]:
        return self.datos["series"].get(clave, {})

    def capitulos(self, clave: str) -> dict[str, dict[str, Any]]:
        """Capítulos descargados de una serie: {"47": {...}, ...}."""
        return self.serie(clave).get("capitulos", {})

    def ultimo_capitulo(self, clave: str) -> float | None:
        numeros = [float(n) for n in self.capitulos(clave)]
        return max(numeros) if numeros else None

    def tomos(self, clave: str) -> dict[str, dict[str, Any]]:
        """Tomos construidos por mangaser: {"7": {"capitulos": [...], "idioma": ..., ...}}."""
        return self.serie(clave).get("tomos", {})

    def linea_base(self, clave: str) -> float | None:
        return self.serie(clave).get("linea_base")

    # -- escritura -----------------------------------------------------------

    def _serie_editable(self, clave: str) -> dict[str, Any]:
        return self.datos["series"].setdefault(clave, {})

    def fijar_linea_base(self, clave: str, numero: float) -> None:
        self._serie_editable(clave)["linea_base"] = numero

    def registrar_capitulo(self, clave: str, texto_numero: str, ficha: dict[str, Any]) -> None:
        self._serie_editable(clave).setdefault("capitulos", {})[texto_numero] = ficha

    def registrar_tomo(self, clave: str, tomo: int, ficha: dict[str, Any]) -> None:
        self._serie_editable(clave).setdefault("tomos", {})[str(tomo)] = ficha

    def guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.ruta.with_name(self.ruta.name + ".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, self.ruta)
