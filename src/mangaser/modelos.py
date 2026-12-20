"""Tipos de datos compartidos por todo el programa.

Son `dataclass` inmutables (frozen=True): una vez creados no cambian, lo que
evita errores de modificar algo sin querer desde otro módulo.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .seguimiento import Seguimiento

TIPOS = ("manga", "manhwa")
ORGANIZAR = ("tomos", "solo_tomos", "capitulos")
ORGANIZAR_POR_TIPO = {"manga": "tomos", "manhwa": "capitulos"}


@dataclass(frozen=True)
class Version:
    """Una versión concreta de un capítulo en una fuente.

    El mismo capítulo (p. ej. el 47) puede tener varias versiones:
    en inglés no oficial, en inglés oficial, en es-la...
    """

    numero: float          # 47.0, 15.5...
    idioma: str            # "en", "es", "es-la", "pt-br"...
    oficial: bool          # True si la fuente la marca como oficial
    fuente: str            # "mangafire"
    id_fuente: str         # identificador dentro de la fuente (para descargarla)
    titulo: str = ""


@dataclass(frozen=True)
class Perfil:
    """Preferencias de calidad, como los perfiles de Sonarr."""

    nombre: str = "normal"
    idiomas: tuple[str, ...] = ("es", "es-la", "en")
    oficial_primero: bool = True
    mejorar: bool = True
    # Idioma de la serie: el primero del perfil (contando "es" y "es-la" como un mismo
    # idioma) que tenga al menos esta fracción de los capítulos que te interesan. Lo que
    # falte se rellena con otro idioma y se cambia cuando salga en el de la serie.
    cobertura_minima: float = 0.80


@dataclass(frozen=True)
class Serie:
    """Una serie seguida, tal como está en series.toml."""

    nombre: str
    carpeta: str
    url: str
    perfil: Perfil
    seguir: Seguimiento = field(default_factory=Seguimiento)
    organizar: str = "tomos"
    tipo: str = "manga"
    mangadex: str = ""
    mangaupdates: str = ""
    anilist: int | None = None
    proteger_adoptados: bool = True
    tengo_hasta: float | None = None   # último capítulo que ya tienes (en tus tomos)
    # Reparto en tomos indicado por ti (para series sin datos en MangaDex):
    reparto: dict[int, tuple[float, float]] = field(default_factory=dict)   # tomo -> (desde, hasta)
    capitulos_por_tomo: int | None = None
    fuentes: tuple[str, ...] = ()      # vacío = las activas en [fuentes]; si no, estas (mandan)
    idioma: str = ""                   # vacío = regla del 80 %; "en", "es"... = siempre ese

    @property
    def clave(self) -> str:
        """Identificador corto y estable para el estado y los comandos."""
        return slug(self.nombre)


@dataclass(frozen=True)
class Config:
    biblioteca: Path
    datos: Path                        # estado, staging, caché
    papelera: Path                     # lo sustituido va aquí; se vacía pasados papelera_dias
    max_descargas: int
    perfiles: dict[str, Perfil]
    espacio_minimo_gb: float = 20.0    # no descargar si queda menos espacio libre
    max_diario: int = 100              # capítulos al día como mucho, POR FUENTE (timer + importar)
    fuentes: tuple[str, ...] = ("mangafire",)   # [fuentes] activas, por orden de preferencia
    papelera_dias: int = 30            # vaciar de la papelera lo más antiguo (0 = nunca)
    copias: Path = Path("~/copias/mangaser").expanduser()   # copia de una carpeta al adoptarla
    komga_url: str = ""                # p. ej. http://localhost:25600
    komga_biblioteca: str = ""         # ID de la biblioteca en Komga
    series: tuple[Serie, ...] = field(default_factory=tuple)

    def buscar(self, texto: str) -> Serie:
        """Encuentra una serie por su clave o su nombre (sin distinguir mayúsculas)."""
        objetivo = slug(texto)
        for serie in self.series:
            if serie.clave == objetivo:
                return serie
        # Si no es exacto, vale un trozo del nombre o sus iniciales ("orv" = Omniscient
        # Reader's Viewpoint), siempre que solo encaje una serie.
        parecidas = [s for s in self.series
                     if objetivo and (objetivo in s.clave or objetivo.replace("-", "") == iniciales(s.clave))]
        if len(parecidas) == 1:
            return parecidas[0]
        if parecidas:
            nombres = ", ".join(s.nombre for s in parecidas)
            raise KeyError(f"«{texto}» encaja con varias series: {nombres}. Sé más concreto.")
        nombres = ", ".join(f"{s.nombre} [{s.clave}]" for s in self.series) or "ninguna"
        raise KeyError(f"No sigo ninguna serie llamada «{texto}». Sigo: {nombres}")


def slug(texto: str) -> str:
    """'A Witch's Life in Mongol' -> 'a-witchs-life-in-mongol'."""
    sin_tildes = (
        unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    )
    sin_apostrofos = re.sub(r"['’]", "", sin_tildes.lower())
    return re.sub(r"[^a-z0-9]+", "-", sin_apostrofos).strip("-")


def iniciales(clave: str) -> str:
    """'omniscient-readers-viewpoint' -> 'orv'; 'fairy-tail-100-years-quest' -> 'ft100yq'."""
    return "".join(p if p.isdigit() else p[0] for p in clave.split("-") if p)


def formato_numero(n: float) -> str:
    """47.0 -> '47'; 15.5 -> '15.5'."""
    return str(int(n)) if float(n).is_integer() else str(n)


def numero_en_archivo(n: float) -> str:
    """Número con ceros a la izquierda para que se ordene bien: 47 -> '047', 15.5 -> '015.5'."""
    entero = int(n)
    texto = f"{entero:03d}"
    if not float(n).is_integer():
        texto += formato_numero(n)[len(str(entero)):]
    return texto


def numero_normal(n: float) -> bool:
    """Descarta numeraciones raras como 9.001…9.134 (vistas en Tokyo Ghoul).

    Se aceptan enteros y decimales de una cifra (15.5, 46.5, 19.1): los extras habituales.
    """
    return round(n, 1) == n


def familia(idioma: str) -> str:
    """'es-la' -> 'es'; 'pt-br' -> 'pt'; 'en' -> 'en'. Variantes de un mismo idioma."""
    return idioma.split("-", 1)[0]


_ORDINAL = re.compile(r"^(st|nd|rd|th)\b", re.IGNORECASE)
_TOMO = re.compile(r"^\s*(vol(ume)?\.?|tomo|volumen)\s*(\d+)\b", re.IGNORECASE)


def titulo_capitulo(numero: float, nombre: str) -> str:
    """El título del capítulo, arreglado.

    MangaFire se come el número cuando el título empieza por él ("80th Hunt: Traitor"
    llega como "th Hunt: Traitor"): se lo devolvemos. Sin título: "Capítulo N".
    """
    nombre = (nombre or "").strip()
    if not nombre:
        return f"Capítulo {formato_numero(numero)}"
    if _ORDINAL.match(nombre) and float(numero).is_integer():
        return f"{formato_numero(numero)}{nombre}"
    return nombre


def tomo_en_titulo(nombre: str) -> int | None:
    """'Volume 1' / 'Vol. 3' / 'Tomo 2' -> nº de tomo; si no, None.

    La fuente a veces sube un tomo entero como si fuera un capítulo (visto en Ichi y NANA,
    como "capítulo 0" con 180 páginas y título "Volume 1")."""
    m = _TOMO.match(nombre or "")
    return int(m.group(3)) if m else None
