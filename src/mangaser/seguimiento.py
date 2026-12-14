"""El ajuste `seguir`: qué capítulos interesan de una serie (como "Monitor" en Sonarr).

Formatos admitidos:
  "nuevos"              solo los que salgan a partir de ahora (o de `tengo_hasta`)
  "todo"                todos desde el principio
  "desde:120"           del 120 en adelante
  "lista:1-10,35"       solo esos
  "lista:1-10,35+nuevos"  esos y los que salgan a partir de ahora
  "pausa"               ninguno
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MODOS = ("nuevos", "todo", "desde", "lista", "pausa")


class SeguimientoError(ValueError):
    pass


@dataclass(frozen=True)
class Seguimiento:
    modo: str = "nuevos"
    desde: float | None = None
    rangos: tuple[tuple[float, float], ...] = field(default_factory=tuple)
    mas_nuevos: bool = False

    @property
    def necesita_linea_base(self) -> bool:
        """'nuevos' y '+nuevos' necesitan saber qué había cuando empezaste a seguirla."""
        return self.modo == "nuevos" or self.mas_nuevos

    def interesa(self, numero: float, linea_base: float | None) -> bool:
        """¿Interesa este capítulo? `linea_base` = último capítulo que ya no es "nuevo"."""
        if self.modo == "pausa":
            return False
        if self.modo == "todo":
            return True
        if self.modo == "desde":
            return numero >= self.desde
        nuevo = linea_base is not None and numero > linea_base
        if self.modo == "nuevos":
            return nuevo
        # lista
        en_lista = any(a <= numero <= b for a, b in self.rangos)
        return en_lista or (self.mas_nuevos and nuevo)

    def __str__(self) -> str:
        if self.modo == "desde":
            return f"desde:{_num(self.desde)}"
        if self.modo == "lista":
            texto = ",".join(_num(a) if a == b else f"{_num(a)}-{_num(b)}" for a, b in self.rangos)
            return f"lista:{texto}{'+nuevos' if self.mas_nuevos else ''}"
        return self.modo


def interpretar(texto: str) -> Seguimiento:
    texto = texto.strip().lower().replace(" ", "")
    if texto in ("nuevos", "todo", "pausa"):
        return Seguimiento(modo=texto)
    if texto.startswith("desde:"):
        return Seguimiento(modo="desde", desde=_numero(texto[6:], texto))
    if texto.startswith("lista:"):
        cuerpo = texto[6:]
        mas_nuevos = cuerpo.endswith("+nuevos")
        if mas_nuevos:
            cuerpo = cuerpo[: -len("+nuevos")]
        rangos = []
        for trozo in filter(None, cuerpo.split(",")):
            m = re.fullmatch(r"([\d.]+)(?:-([\d.]+))?", trozo)
            if not m:
                raise SeguimientoError(f'"{trozo}" no es un número ni un rango (p. ej. 1-10)')
            a = _numero(m.group(1), texto)
            b = _numero(m.group(2), texto) if m.group(2) else a
            if b < a:
                raise SeguimientoError(f'rango al revés: "{trozo}"')
            rangos.append((a, b))
        if not rangos:
            raise SeguimientoError('"lista:" necesita al menos un capítulo, p. ej. "lista:1-10"')
        return Seguimiento(modo="lista", rangos=tuple(rangos), mas_nuevos=mas_nuevos)
    raise SeguimientoError(
        f'"{texto}" no es válido. Usa: nuevos, todo, desde:N, lista:1-10,35 (+nuevos) o pausa'
    )


def _numero(texto: str, contexto: str) -> float:
    try:
        return float(texto)
    except ValueError:
        raise SeguimientoError(f'"{texto}" no es un número en "{contexto}"') from None


def _num(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else str(n)
