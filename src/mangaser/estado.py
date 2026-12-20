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
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

VERSION_FORMATO = 1
DIAS_RECHAZO = 7          # una versión rota se vuelve a probar pasada una semana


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

    def rechazadas(self, clave: str, ahora: datetime | None = None) -> set[str]:
        """id_fuente de versiones descartadas por su contenido (rotas, tomos disfrazados).

        Las rotas se vuelven a probar pasados DIAS_RECHAZO días (la fuente a veces las
        arregla); las que son un tomo entero, nunca."""
        ahora = ahora or datetime.now()
        vigentes = set()
        for id_fuente, ficha in self.serie(clave).get("rechazadas", {}).items():
            hasta = ficha.get("hasta")
            if hasta is None or datetime.fromisoformat(hasta) > ahora:
                vigentes.add(id_fuente)
        return vigentes

    def bloqueo(self, fuente: str, ahora: datetime | None = None) -> datetime | None:
        """Hasta cuándo no se debe tocar la fuente (porque nos bloqueó), o None."""
        hasta = self.datos.get("fuentes", {}).get(fuente, {}).get("bloqueada_hasta")
        if hasta and datetime.fromisoformat(hasta) > (ahora or datetime.now()):
            return datetime.fromisoformat(hasta)
        return None

    # -- escritura -----------------------------------------------------------

    def _serie_editable(self, clave: str) -> dict[str, Any]:
        return self.datos["series"].setdefault(clave, {})

    def fijar_linea_base(self, clave: str, numero: float) -> None:
        self._serie_editable(clave)["linea_base"] = numero

    def registrar_capitulo(self, clave: str, texto_numero: str, ficha: dict[str, Any]) -> None:
        self._serie_editable(clave).setdefault("capitulos", {})[texto_numero] = ficha

    def registrar_tomo(self, clave: str, tomo: int, ficha: dict[str, Any]) -> None:
        self._serie_editable(clave).setdefault("tomos", {})[str(tomo)] = ficha

    def olvidar_capitulo(self, clave: str, texto_numero: str) -> None:
        self._serie_editable(clave).get("capitulos", {}).pop(texto_numero, None)

    def rechazar(self, clave: str, id_fuente: str, numero: str, motivo: str,
                 permanente: bool = False, dias: float = DIAS_RECHAZO) -> None:
        hasta = None if permanente else (datetime.now() + timedelta(days=dias)).isoformat(timespec="seconds")
        self._serie_editable(clave).setdefault("rechazadas", {})[str(id_fuente)] = {
            "capitulo": numero, "motivo": motivo, "hasta": hasta,
            "fecha": datetime.now().isoformat(timespec="seconds")}

    def descargas_hoy(self, fuente: str | None = None) -> int:
        """Descargas pedidas hoy a una fuente (o a todas), para el tope diario."""
        cuenta = self.datos.get("descargas_dia", {})
        if cuenta.get("fecha") != datetime.now().date().isoformat():
            return 0
        por_fuente = cuenta.get("por_fuente", {})
        return sum(por_fuente.values()) if fuente is None else por_fuente.get(fuente, 0)

    def contar_descarga(self, fuente: str = "") -> None:
        hoy = datetime.now().date().isoformat()
        cuenta = self.datos.get("descargas_dia", {})
        if cuenta.get("fecha") != hoy or "por_fuente" not in cuenta:
            cuenta = {"fecha": hoy, "por_fuente": {}}
        cuenta["por_fuente"][fuente] = cuenta["por_fuente"].get(fuente, 0) + 1
        self.datos["descargas_dia"] = cuenta

    def completa_hasta(self, clave: str, ahora: datetime | None = None) -> datetime | None:
        """Una serie terminada y ya completa no se consulta hasta esta fecha."""
        hasta = self.serie(clave).get("completa_hasta")
        if hasta and datetime.fromisoformat(hasta) > (ahora or datetime.now()):
            return datetime.fromisoformat(hasta)
        return None

    def marcar_completa(self, clave: str, dias: int = 30) -> None:
        hasta = datetime.now() + timedelta(days=dias)
        self._serie_editable(clave)["completa_hasta"] = hasta.isoformat(timespec="seconds")

    def fijar_bloqueo(self, fuente: str, horas: float) -> datetime:
        hasta = datetime.now() + timedelta(hours=horas)
        self.datos.setdefault("fuentes", {})[fuente] = {"bloqueada_hasta": hasta.isoformat(timespec="seconds")}
        return hasta

    def guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = self.ruta.with_name(self.ruta.name + ".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, self.ruta)
