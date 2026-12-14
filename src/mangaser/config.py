"""Lectura y validación de series.toml.

Valida con mensajes claros: un error en la configuración debe decir qué
campo falla y en qué serie, no lanzar un traceback incomprensible.
Las claves desconocidas también son error, para detectar erratas
(p. ej. `mangadx` en vez de `mangadex`).
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from .modelos import Config, Perfil, Serie

RUTA_POR_DEFECTO = Path("~/.config/mangaser/series.toml").expanduser()


class ConfigError(Exception):
    """La configuración no existe o tiene un error."""


def ruta_config() -> Path:
    """La variable de entorno MANGASER_CONFIG permite usar otra ruta (útil en pruebas)."""
    return Path(os.environ.get("MANGASER_CONFIG", RUTA_POR_DEFECTO)).expanduser()


def cargar(ruta: Path | None = None) -> Config:
    ruta = ruta or ruta_config()
    try:
        with open(ruta, "rb") as f:            # tomllib exige abrir en binario
            datos = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(
            f"No existe {ruta}. Copia ejemplos/series.toml ahí y edítalo."
        ) from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{ruta} no es TOML válido: {error}") from None
    return desde_dict(datos)


def desde_dict(datos: dict[str, Any]) -> Config:
    _solo_claves(datos, {"general", "perfil", "serie"}, "el archivo")

    general = datos.get("general", {})
    _solo_claves(general, {"biblioteca"}, "[general]")
    biblioteca = _texto(general, "biblioteca", "[general]", obligatorio=True)

    perfil = _perfil(datos.get("perfil", {}))

    series = tuple(
        _serie(s, posicion) for posicion, s in enumerate(datos.get("serie", []), 1)
    )
    claves = [s.clave for s in series]
    repetidas = {c for c in claves if claves.count(c) > 1}
    if repetidas:
        raise ConfigError(f"Hay series repetidas: {', '.join(sorted(repetidas))}")

    return Config(biblioteca=biblioteca, perfil=perfil, series=series)


# --------------------------------------------------------------------------

def _perfil(datos: dict[str, Any]) -> Perfil:
    donde = "[perfil]"
    _solo_claves(datos, {"idiomas", "oficial_primero", "mejorar"}, donde)
    idiomas = datos.get("idiomas", list(Perfil.idiomas))
    if not isinstance(idiomas, list) or not idiomas or not all(
        isinstance(i, str) and i for i in idiomas
    ):
        raise ConfigError(f'{donde}: "idiomas" debe ser una lista como ["es-la", "en"]')
    return Perfil(
        idiomas=tuple(idiomas),
        oficial_primero=_booleano(datos, "oficial_primero", donde, Perfil.oficial_primero),
        mejorar=_booleano(datos, "mejorar", donde, Perfil.mejorar),
    )


_CLAVES_SERIE = {
    "nombre", "carpeta", "mangafire", "mangadex", "mangaupdates", "anilist",
    "proteger_adoptados", "tomo_en_curso", "tengo_hasta",
}


def _serie(datos: dict[str, Any], posicion: int) -> Serie:
    donde = f"[[serie]] nº {posicion}"
    nombre = _texto(datos, "nombre", donde, obligatorio=True)
    donde = f"[[serie]] «{nombre}»"
    _solo_claves(datos, _CLAVES_SERIE, donde)

    carpeta = _texto(datos, "carpeta", donde, obligatorio=True)
    if "/" in carpeta or carpeta in (".", ".."):
        raise ConfigError(f'{donde}: "carpeta" es solo el nombre de la carpeta, sin rutas')

    mangafire = _texto(datos, "mangafire", donde, obligatorio=True)
    if not mangafire.startswith("https://mangafire.to/title/"):
        raise ConfigError(f'{donde}: "mangafire" debe ser una URL https://mangafire.to/title/...')

    anilist = datos.get("anilist")
    if anilist is not None and (not isinstance(anilist, int) or isinstance(anilist, bool)):
        raise ConfigError(f'{donde}: "anilist" debe ser un número')

    tomo = datos.get("tomo_en_curso")
    if tomo is not None and (not isinstance(tomo, int) or isinstance(tomo, bool) or tomo < 1):
        raise ConfigError(f'{donde}: "tomo_en_curso" debe ser un número entero ≥ 1')

    tengo = datos.get("tengo_hasta")
    if tengo is not None and (not isinstance(tengo, (int, float)) or isinstance(tengo, bool)):
        raise ConfigError(f'{donde}: "tengo_hasta" debe ser un número (p. ej. 46)')

    return Serie(
        nombre=nombre,
        carpeta=carpeta,
        mangafire=mangafire,
        mangadex=_texto(datos, "mangadex", donde),
        mangaupdates=_texto(datos, "mangaupdates", donde),
        anilist=anilist,
        proteger_adoptados=_booleano(datos, "proteger_adoptados", donde, True),
        tomo_en_curso=tomo,
        tengo_hasta=float(tengo) if tengo is not None else None,
    )


def _solo_claves(datos: Any, permitidas: set[str], donde: str) -> None:
    if not isinstance(datos, dict):
        raise ConfigError(f"{donde}: formato incorrecto")
    sobran = set(datos) - permitidas
    if sobran:
        raise ConfigError(
            f"{donde}: clave(s) desconocida(s): {', '.join(sorted(sobran))}. "
            f"Permitidas: {', '.join(sorted(permitidas))}"
        )


def _texto(datos: dict, clave: str, donde: str, obligatorio: bool = False) -> str:
    valor = datos.get(clave, "")
    if not isinstance(valor, str):
        raise ConfigError(f'{donde}: "{clave}" debe ir entre comillas')
    if obligatorio and not valor.strip():
        raise ConfigError(f'{donde}: falta "{clave}"')
    return valor.strip()


def _booleano(datos: dict, clave: str, donde: str, por_defecto: bool) -> bool:
    valor = datos.get(clave, por_defecto)
    if not isinstance(valor, bool):
        raise ConfigError(f'{donde}: "{clave}" debe ser true o false (sin comillas)')
    return valor
