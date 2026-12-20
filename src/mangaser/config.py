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

from .modelos import ORGANIZAR, ORGANIZAR_POR_TIPO, TIPOS, Config, Perfil, Serie
from .reparto import RepartoError, interpretar as interpretar_reparto
from .seguimiento import SeguimientoError, interpretar

RUTA_POR_DEFECTO = Path("~/.config/mangaser/series.toml").expanduser()
DATOS_POR_DEFECTO = "~/.local/share/mangaser"
PAPELERA_POR_DEFECTO = "~/papelera-homelab/mangaser"
COPIAS_POR_DEFECTO = "~/copias/mangaser"


class ConfigError(Exception):
    """La configuración no existe o tiene un error."""


def ruta_config() -> Path:
    """La variable de entorno MANGASER_CONFIG permite usar otra ruta."""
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
    _solo_claves(datos, {"general", "perfiles", "serie", "komga", "fuentes"}, "el archivo")
    activas = _fuentes(datos.get("fuentes", {}))

    general = datos.get("general", {})
    _solo_claves(general, {"biblioteca", "datos", "max_descargas", "papelera",
                           "espacio_minimo_gb", "papelera_dias", "copias", "max_diario"}, "[general]")
    biblioteca = Path(_texto(general, "biblioteca", "[general]", obligatorio=True)).expanduser()
    if not biblioteca.is_absolute():
        raise ConfigError('[general]: "biblioteca" debe ser una ruta absoluta (/mnt/media/...)')
    datos_dir = Path(_texto(general, "datos", "[general]") or DATOS_POR_DEFECTO).expanduser()
    papelera = Path(_texto(general, "papelera", "[general]") or PAPELERA_POR_DEFECTO).expanduser()
    copias = Path(_texto(general, "copias", "[general]") or COPIAS_POR_DEFECTO).expanduser()
    komga = datos.get("komga", {})
    _solo_claves(komga, {"url", "biblioteca_id"}, "[komga]")
    komga_url = _texto(komga, "url", "[komga]")
    komga_biblioteca = _texto(komga, "biblioteca_id", "[komga]")
    if bool(komga_url) != bool(komga_biblioteca):
        raise ConfigError('[komga]: hacen falta "url" y "biblioteca_id" (o ninguno de los dos)')
    max_descargas = general.get("max_descargas", 10)
    if not isinstance(max_descargas, int) or isinstance(max_descargas, bool) or max_descargas < 1:
        raise ConfigError('[general]: "max_descargas" debe ser un número entero ≥ 1')
    max_diario = general.get("max_diario", 100)
    if not isinstance(max_diario, int) or isinstance(max_diario, bool) or max_diario < 1:
        raise ConfigError('[general]: "max_diario" debe ser un número entero ≥ 1 (capítulos al día)')
    espacio_minimo = general.get("espacio_minimo_gb", 20)
    if not isinstance(espacio_minimo, (int, float)) or isinstance(espacio_minimo, bool) or espacio_minimo < 0:
        raise ConfigError('[general]: "espacio_minimo_gb" debe ser un número ≥ 0 (GB libres mínimos)')
    papelera_dias = general.get("papelera_dias", 30)
    if not isinstance(papelera_dias, int) or isinstance(papelera_dias, bool) or papelera_dias < 0:
        raise ConfigError('[general]: "papelera_dias" debe ser un número entero ≥ 0 (0 = no vaciar)')

    perfiles = {
        nombre: _perfil(nombre, valores)
        for nombre, valores in _dict(datos.get("perfiles", {}), "[perfiles]").items()
    }
    perfiles.setdefault("normal", Perfil())

    series = tuple(
        _serie(s, posicion, perfiles) for posicion, s in enumerate(datos.get("serie", []), 1)
    )
    claves = [s.clave for s in series]
    repetidas = {c for c in claves if claves.count(c) > 1}
    if repetidas:
        raise ConfigError(f"Hay series repetidas: {', '.join(sorted(repetidas))}")

    return Config(
        biblioteca=biblioteca,
        datos=datos_dir,
        papelera=papelera,
        max_descargas=max_descargas,
        espacio_minimo_gb=float(espacio_minimo),
        max_diario=max_diario,
        fuentes=activas,
        copias=copias,
        komga_url=komga_url,
        komga_biblioteca=komga_biblioteca,
        papelera_dias=papelera_dias,
        perfiles=perfiles,
        series=series,
    )


# --------------------------------------------------------------------------

def _perfil(nombre: str, datos: Any) -> Perfil:
    donde = f"[perfiles.{nombre}]"
    _solo_claves(datos, {"idiomas", "oficial_primero", "mejorar", "cobertura_minima"}, donde)
    cobertura = datos.get("cobertura_minima", Perfil.cobertura_minima)
    if not isinstance(cobertura, (int, float)) or isinstance(cobertura, bool) or not 0 < cobertura <= 1:
        raise ConfigError(f'{donde}: "cobertura_minima" debe estar entre 0 y 1 (p. ej. 0.8)')
    idiomas = datos.get("idiomas", list(Perfil.idiomas))
    if not isinstance(idiomas, list) or not idiomas or not all(
        isinstance(i, str) and i for i in idiomas
    ):
        raise ConfigError(f'{donde}: "idiomas" debe ser una lista como ["es", "en"]')
    return Perfil(
        nombre=nombre,
        idiomas=tuple(idiomas),
        oficial_primero=_booleano(datos, "oficial_primero", donde, Perfil.oficial_primero),
        mejorar=_booleano(datos, "mejorar", donde, Perfil.mejorar),
        cobertura_minima=float(cobertura),
    )


_CLAVES_SERIE = {
    "nombre", "carpeta", "url", "seguir", "organizar", "perfil", "tipo",
    "mangadex", "mangaupdates", "anilist", "proteger_adoptados", "tengo_hasta",
    "reparto", "capitulos_por_tomo", "fuentes", "idioma",
}


def _lista_fuentes(valor: Any, donde: str) -> tuple[str, ...]:
    from .fuentes import NOMBRES
    if not isinstance(valor, list) or not valor or not all(isinstance(n, str) for n in valor):
        raise ConfigError(f'{donde}: debe ser una lista de nombres, p. ej. ["mangafire", "mangadex"]')
    desconocidas = [n for n in valor if n not in NOMBRES]
    if desconocidas:
        raise ConfigError(f'{donde}: no conozco {", ".join(desconocidas)}. Disponibles: {", ".join(NOMBRES)}')
    return tuple(dict.fromkeys(valor))


def _fuentes(datos: Any) -> tuple[str, ...]:
    """[fuentes] activas = [...]: qué fuentes se usan y en qué orden de preferencia."""
    from .fuentes import POR_DEFECTO
    _solo_claves(datos, {"activas"}, "[fuentes]")
    if "activas" not in datos:
        return POR_DEFECTO
    return _lista_fuentes(datos["activas"], '[fuentes] "activas"')


def _serie(datos: Any, posicion: int, perfiles: dict[str, Perfil]) -> Serie:
    donde = f"[[serie]] nº {posicion}"
    _dict(datos, donde)
    nombre = _texto(datos, "nombre", donde, obligatorio=True)
    donde = f"[[serie]] «{nombre}»"
    if "mangafire" in datos:
        raise ConfigError(f'{donde}: "mangafire" ahora se llama "url" (desde la versión 0.4)')
    _solo_claves(datos, _CLAVES_SERIE, donde)

    carpeta = _texto(datos, "carpeta", donde, obligatorio=True)
    if "/" in carpeta or carpeta in (".", ".."):
        raise ConfigError(f'{donde}: "carpeta" es solo el nombre de la carpeta, sin rutas')

    url = _texto(datos, "url", donde, obligatorio=True)
    if not url.startswith("https://"):
        raise ConfigError(f'{donde}: "url" debe empezar por https://')

    tipo = _texto(datos, "tipo", donde) or "manga"
    if tipo not in TIPOS:
        raise ConfigError(f'{donde}: "tipo" debe ser uno de: {", ".join(TIPOS)}')

    organizar = _texto(datos, "organizar", donde) or ORGANIZAR_POR_TIPO[tipo]
    if organizar not in ORGANIZAR:
        raise ConfigError(f'{donde}: "organizar" debe ser uno de: {", ".join(ORGANIZAR)}')

    nombre_perfil = _texto(datos, "perfil", donde) or "normal"
    if nombre_perfil not in perfiles:
        raise ConfigError(
            f'{donde}: no existe el perfil "{nombre_perfil}". Hay: {", ".join(sorted(perfiles))}'
        )

    try:
        seguir = interpretar(_texto(datos, "seguir", donde) or "nuevos")
    except SeguimientoError as error:
        raise ConfigError(f'{donde}: "seguir": {error}') from None

    anilist = datos.get("anilist")
    if anilist is not None and (not isinstance(anilist, int) or isinstance(anilist, bool)):
        raise ConfigError(f'{donde}: "anilist" debe ser un número')

    tengo = datos.get("tengo_hasta")
    if tengo is not None and (not isinstance(tengo, (int, float)) or isinstance(tengo, bool)):
        raise ConfigError(f'{donde}: "tengo_hasta" debe ser un número (p. ej. 46)')

    reparto = {}
    if texto_reparto := _texto(datos, "reparto", donde):
        try:
            reparto = interpretar_reparto(texto_reparto)
        except RepartoError as error:
            raise ConfigError(f'{donde}: "reparto": {error}') from None
    por_tomo = datos.get("capitulos_por_tomo")
    if por_tomo is not None and (not isinstance(por_tomo, int) or isinstance(por_tomo, bool) or por_tomo < 1):
        raise ConfigError(f'{donde}: "capitulos_por_tomo" debe ser un número entero ≥ 1')

    return Serie(
        nombre=nombre,
        carpeta=carpeta,
        url=url,
        perfil=perfiles[nombre_perfil],
        seguir=seguir,
        organizar=organizar,
        tipo=tipo,
        mangadex=_texto(datos, "mangadex", donde),
        mangaupdates=_texto(datos, "mangaupdates", donde),
        anilist=anilist,
        proteger_adoptados=_booleano(datos, "proteger_adoptados", donde, True),
        tengo_hasta=float(tengo) if tengo is not None else None,
        reparto=reparto,
        capitulos_por_tomo=por_tomo,
        fuentes=_lista_fuentes(datos["fuentes"], f'{donde}: "fuentes"') if "fuentes" in datos else (),
        idioma=_idioma(datos, donde, perfiles[nombre_perfil]),
    )


def _idioma(datos: Any, donde: str, perfil: Perfil) -> str:
    """idioma = "en": la serie va siempre en ese idioma (variantes incluidas: "es" = es + es-la)."""
    from .modelos import familia
    idioma = _texto(datos, "idioma", donde)
    if idioma and familia(idioma) not in {familia(i) for i in perfil.idiomas}:
        raise ConfigError(f'{donde}: "idioma" = "{idioma}" no está en los idiomas del perfil '
                          f'({", ".join(perfil.idiomas)})')
    return familia(idioma) if idioma else ""


def _dict(datos: Any, donde: str) -> dict:
    if not isinstance(datos, dict):
        raise ConfigError(f"{donde}: formato incorrecto")
    return datos


def _solo_claves(datos: Any, permitidas: set[str], donde: str) -> None:
    _dict(datos, donde)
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
