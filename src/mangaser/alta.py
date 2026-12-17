"""`mangaser add <URL>`: dar de alta una serie sin escribir nada a mano.

A partir de la URL averigua todo lo demás y PROPONE el bloque de configuración:
  1. Título en la fuente.
  2. MangaDex (búsqueda por título): ID, estado (en emisión / terminada),
     idioma original, AniList y MangaUpdates.
  3. ¿Ya tienes la serie? Busca su carpeta en la biblioteca y mira qué tomos
     y capítulos contiene; con el reparto de MangaDex deduce `tengo_hasta`.
  4. Elige los ajustes por defecto:
       - tipo: manhwa si el original es coreano o chino; si no, manga.
       - terminada y sin nada en la biblioteca  -> todo + solo_tomos
       - en emisión, o ya la tienes             -> todo (+ tengo_hasta) + tomos
         (todo + tengo_hasta = "todo lo que venga después de lo que tengo",
          incluidos los capítulos que ya han salido y aún no tienes)
       - si la tienes pero no se puede deducir hasta dónde -> nuevos (prudente)
Las funciones de red se inyectan para poder probarlo sin conexión.
"""

from __future__ import annotations

import re

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .biblioteca import Contenido, analizar_carpeta, buscar_carpeta, nombre_carpeta
from .config import ConfigError, desde_dict
from .mangadex import FichaMangaDex
from .modelos import Config, formato_numero, slug
from .fuentes import Fuente

import tomllib


@dataclass
class Propuesta:
    url: str
    nombre: str
    carpeta: str
    carpeta_existe: bool
    contenido: Contenido
    ajustes: dict = field(default_factory=dict)       # lo que se escribirá en el TOML
    notas: list[str] = field(default_factory=list)    # explicaciones para mostrar


DERIVADAS = re.compile(r"\b(book version|novel|doujinshi|anthology|colou?red|fan ?colou?r|oneshot|spin-?off)\b",
                       re.IGNORECASE)


def coincide(ficha: FichaMangaDex, *titulos: str) -> bool:
    buscados = {slug(t) for t in titulos if t}
    return bool(buscados & {slug(t) for t in (ficha.titulo, *ficha.otros_titulos)})


def elegir_ficha(candidatas: list[FichaMangaDex], titulo: str, titulo_url: str = "") -> FichaMangaDex | None:
    """La ficha de MangaDex que de verdad es la serie.

    Visto con ORV: la ficha buena tiene como título el coreano ("Jeonjijeok Dokja Sijeom")
    y el inglés solo entre los alternativos, mientras que la "(Book Version)" lo tiene
    como principal. Por eso se puntúa así, por orden:
      1. no es una obra derivada (Book Version, novela, doujinshi, coloreada...);
      2. coincide exactamente algún título (principal O alternativo) con el de la URL
         (el más completo) o con el de la fuente;
      3. tiene enlaces a MangaUpdates/AniList (las fichas principales los tienen);
      4. el orden de relevancia de MangaDex.
    """
    def puntos(par):
        orden, c = par
        return (not DERIVADAS.search(c.titulo),
                coincide(c, titulo_url), coincide(c, titulo),
                bool(c.mangaupdates) + bool(c.anilist),
                -orden)
    if not candidatas:
        return None
    return max(enumerate(candidatas), key=puntos)[1]


def proponer(
    url: str,
    config: Config,
    fuente: Fuente,
    buscar_mangadex: Callable[[str], list[FichaMangaDex]],
    reparto_mangadex: Callable[[str], dict[str, list[float]]],
    ficha_mangadex: Callable[[str], FichaMangaDex] | None = None,
    mangadex_id: str | None = None,
) -> Propuesta:
    for serie in config.series:
        if serie.url.rstrip("/") == url.rstrip("/"):
            raise ConfigError(f"Ya sigues esa URL como «{serie.nombre}».")

    titulo = fuente.titulo(url)
    notas: list[str] = []
    # La URL suele llevar el título completo: ".../title/5k9q-omniscient-readers-viewpoint"
    # (MangaFire mostraba solo "Omniscient Reader"). Sirve como segundo título.
    trozo = url.rstrip("/").rsplit("/", 1)[-1]
    titulo_url = trozo.split("-", 1)[1] if "-" in trozo else ""

    # -- MangaDex ----------------------------------------------------------
    md: FichaMangaDex | None = None
    if mangadex_id and ficha_mangadex:
        md = ficha_mangadex(mangadex_id)
    else:
        candidatas = buscar_mangadex(titulo)
        if titulo_url:
            vistas = {c.id for c in candidatas}
            candidatas += [c for c in buscar_mangadex(titulo_url.replace("-", " ")) if c.id not in vistas]
        md = elegir_ficha(candidatas, titulo, titulo_url)
        if md and not coincide(md, titulo, titulo_url):
            notas.append(f"MangaDex: no hay coincidencia exacta; uso la más parecida («{md.titulo}»). "
                         "Si no es esa, repite con --mangadex ID.")
    if md is None:
        notas.append("MangaDex no la encuentra: sin portadas por tomo ni reparto automático.")

    # -- Carpeta -------------------------------------------------------------
    titulos = [titulo] + ([md.titulo, *md.otros_titulos] if md else [])
    existente = buscar_carpeta(config.biblioteca, titulos)
    carpeta = existente or nombre_carpeta(titulo)
    for serie in config.series:
        if serie.carpeta == carpeta:
            raise ConfigError(f"La carpeta «{carpeta}» ya la usa «{serie.nombre}».")
    contenido = analizar_carpeta(config.biblioteca / carpeta)

    # -- Hasta dónde la tienes -------------------------------------------------
    tengo_hasta: float | None = None
    if contenido.capitulos:
        tengo_hasta = max(contenido.capitulos)
    if contenido.tomos and md:
        ultimo_tomo = max(contenido.tomos)
        caps_del_tomo = reparto_mangadex(md.id).get(str(ultimo_tomo), [])
        if caps_del_tomo:
            tengo_hasta = max(tengo_hasta or 0, max(caps_del_tomo))
            notas.append(f"Tienes hasta el tomo {ultimo_tomo}, que según MangaDex acaba en el "
                         f"cap. {formato_numero(max(caps_del_tomo))}.")
        elif tengo_hasta is None:
            notas.append(f"Tienes hasta el tomo {ultimo_tomo}, pero MangaDex no sabe qué capítulos "
                         "lleva: solo se seguirán los capítulos que salgan a partir de hoy.")

    # -- Ajustes ---------------------------------------------------------------
    estado = md.estado if md else ""
    tipo = "manhwa" if md and md.idioma_original in ("ko", "zh", "zh-hk") else "manga"
    # El nombre que ya usas (tu carpeta) o, si es nueva, el título de la fuente.
    ajustes: dict = {"nombre": existente or titulo, "carpeta": carpeta, "url": url}
    if not contenido.vacio and tengo_hasta is None:
        ajustes["seguir"] = "nuevos"
    else:
        ajustes["seguir"] = "todo"
    if tengo_hasta is not None:
        ajustes["tengo_hasta"] = tengo_hasta
    if tipo == "manhwa":
        ajustes["tipo"] = "manhwa"            # organiza por capítulos por defecto
    elif estado in ("completed", "cancelled") and contenido.vacio:
        ajustes["organizar"] = "solo_tomos"
    if md:
        ajustes["mangadex"] = md.id
        if md.mangaupdates:
            ajustes["mangaupdates"] = md.mangaupdates
        if md.anilist:
            ajustes["anilist"] = md.anilist

    estado_texto = {"ongoing": "en emisión", "completed": "terminada", "hiatus": "en pausa",
                    "cancelled": "cancelada"}.get(estado, "estado desconocido")
    notas.insert(0, f"Título en la fuente: «{titulo}» · {estado_texto} · tipo: {tipo}")
    if existente:
        resumen = (f"{len(contenido.tomos)} tomo(s), {len(contenido.capitulos)} capítulo(s)"
                   + (f", {len(contenido.otros)} otro(s)" if contenido.otros else ""))
        notas.append(f"Ya tienes la carpeta «{existente}» ({resumen}): se adopta y no se toca lo que hay.")
    else:
        notas.append(f"Carpeta nueva: «{carpeta}».")

    return Propuesta(url, ajustes["nombre"], carpeta, bool(existente), contenido, ajustes, notas)


# -- Escritura en series.toml -------------------------------------------------

def bloque_toml(ajustes: dict) -> str:
    """Bloque [[serie]] en TOML. Las cadenas van con escapes compatibles (JSON ⊂ TOML básico)."""
    lineas = ["[[serie]]"]
    for clave, valor in ajustes.items():
        if isinstance(valor, str):
            texto = json.dumps(valor, ensure_ascii=False)
        elif isinstance(valor, float):
            texto = formato_numero(valor)
        else:
            texto = str(valor)
        lineas.append(f"{clave} = {texto}")
    return "\n".join(lineas) + "\n"


def anadir_a_config(ruta: Path, ajustes: dict) -> None:
    """Añade el bloque al final de series.toml SIN tocar el resto (ni tus comentarios).

    Antes de escribir comprueba que el resultado es una configuración válida.
    Guarda una copia .bak y escribe de forma atómica.
    """
    original = ruta.read_text(encoding="utf-8")
    nuevo = original.rstrip("\n") + "\n\n" + bloque_toml(ajustes)
    desde_dict(tomllib.loads(nuevo))                 # si no es válido, lanza ConfigError

    ruta.with_name(ruta.name + ".bak").write_text(original, encoding="utf-8")
    temporal = ruta.with_name(ruta.name + ".tmp")
    with open(temporal, "w", encoding="utf-8") as f:
        f.write(nuevo)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporal, ruta)


def quitar_de_config(ruta: Path, nombre: str) -> str:
    """Quita el bloque [[serie]] con ese nombre de series.toml, sin tocar el resto.

    Solo cambia la configuración: los archivos de la serie y su estado se quedan.
    Guarda una copia .bak y comprueba que el resultado sigue siendo válido.
    Devuelve el bloque quitado (para mostrarlo).
    """
    original = ruta.read_text(encoding="utf-8")
    lineas = original.splitlines(keepends=True)
    inicios = [i for i, l in enumerate(lineas) if l.strip() == "[[serie]]"]
    for n, inicio in enumerate(inicios):
        # El bloque acaba en la siguiente cabecera ([[serie]], [perfiles.x]...) o al final.
        fin = next((i for i in range(inicio + 1, len(lineas))
                    if lineas[i].lstrip().startswith("[")), len(lineas))
        bloque = "".join(lineas[inicio:fin])
        try:
            datos = tomllib.loads(bloque)["serie"][0]
        except (tomllib.TOMLDecodeError, KeyError, IndexError):
            continue
        if datos.get("nombre") == nombre:
            # Comentarios justo encima del bloque: se quedan (pueden ser de otra cosa).
            nuevo = "".join(lineas[:inicio]).rstrip("\n") + "\n\n" + "".join(lineas[fin:]).lstrip("\n")
            desde_dict(tomllib.loads(nuevo))         # si no es válido, lanza ConfigError
            ruta.with_name(ruta.name + ".bak").write_text(original, encoding="utf-8")
            temporal = ruta.with_name(ruta.name + ".tmp")
            with open(temporal, "w", encoding="utf-8") as f:
                f.write(nuevo.rstrip("\n") + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporal, ruta)
            return bloque
    raise ConfigError(f"No encuentro el bloque de «{nombre}» en {ruta}")
