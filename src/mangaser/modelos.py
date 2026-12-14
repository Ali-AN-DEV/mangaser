"""Tipos de datos compartidos por todo el programa.

Son `dataclass` inmutables (frozen=True): una vez creados no cambian, lo que
evita errores de modificar algo sin querer desde otro módulo.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Version:
    """Una versión concreta de un capítulo en una fuente.

    El mismo capítulo (p. ej. el 47) puede tener varias versiones:
    en inglés no oficial, en inglés oficial, en es-la...
    """

    numero: float          # 47.0, 15.5...
    idioma: str            # "en", "es-la", "pt-br"...
    oficial: bool          # True si la fuente la marca como oficial
    fuente: str            # "mangafire"
    id_fuente: str         # identificador dentro de la fuente (para descargarla)
    titulo: str = ""


@dataclass(frozen=True)
class Perfil:
    """Preferencias de calidad, como los perfiles de Sonarr."""

    idiomas: tuple[str, ...] = ("es-la", "en")
    oficial_primero: bool = True
    mejorar: bool = True


@dataclass(frozen=True)
class Serie:
    """Una serie seguida, tal como está en series.toml."""

    nombre: str
    carpeta: str
    mangafire: str
    mangadex: str = ""
    mangaupdates: str = ""
    anilist: int | None = None
    proteger_adoptados: bool = True
    tomo_en_curso: int | None = None
    tengo_hasta: float | None = None   # último capítulo incluido en tus tomos actuales

    @property
    def clave(self) -> str:
        """Identificador corto y estable para el estado y los comandos."""
        return slug(self.nombre)


@dataclass(frozen=True)
class Config:
    biblioteca: str
    perfil: Perfil
    series: tuple[Serie, ...] = field(default_factory=tuple)

    def buscar(self, texto: str) -> Serie:
        """Encuentra una serie por su clave o su nombre (sin distinguir mayúsculas)."""
        objetivo = slug(texto)
        for serie in self.series:
            if serie.clave == objetivo:
                return serie
        raise KeyError(f"No sigo ninguna serie llamada «{texto}».")


def slug(texto: str) -> str:
    """'A Witch's Life in Mongol' -> 'a-witchs-life-in-mongol'."""
    import re
    import unicodedata

    sin_tildes = (
        unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    )
    sin_apostrofos = re.sub(r"['’]", "", sin_tildes.lower())
    return re.sub(r"[^a-z0-9]+", "-", sin_apostrofos).strip("-")


def formato_numero(n: float) -> str:
    """47.0 -> '47'; 15.5 -> '15.5'."""
    return str(int(n)) if float(n).is_integer() else str(n)
