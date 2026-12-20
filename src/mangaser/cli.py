"""Comandos de mangaser.

Códigos de salida (útiles para el timer de systemd y para Kuma):
  0 = todo bien
  1 = error de configuración
  3 = alguna fuente no responde (p. ej. bloqueo de LaLiga): se reintenta luego
  4 = alguna acción falló
  5 = ya hay otra ejecución en marcha
  6 = queda poco espacio en el disco (no se descarga nada)
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import sys
from pathlib import Path

import requests

from . import __version__
from .acciones import Accion
from .analisis import Analisis, analizar
from .config import ConfigError, cargar, ruta_config
from .ejecutor import ejecutar
from .estado import Estado
from .fuentes import (Fuente, FuenteBloqueada, FuenteDesconocida, FuenteNoDisponible, de_la_serie,
                      para_url, por_nombre)
from .modelos import Config, Serie, Version, formato_numero
from .contexto import Cache, Contexto, cargar as cargar_contexto
from .organizadores import planificar

SALIDA_OK, SALIDA_CONFIG, SALIDA_FUENTE, SALIDA_FALLOS, SALIDA_OCUPADO, SALIDA_ESPACIO = 0, 1, 3, 4, 5, 6

SIN_TOPE = 1_000_000    # `importar`: sin tope de capítulos (el ritmo sigue siendo el mismo)
HORAS_BLOQUEO = 12      # tras un bloqueo, no se vuelve a tocar la fuente en este tiempo
HORAS_LISTA = 12        # la lista de capítulos de cada serie se pide como mucho cada 12 h
DIAS_COMPLETA = 30      # una serie terminada y completa se revisa una vez al mes


def _fuente_lista(fuente: Fuente, estado: Estado, avisar: "_Avisos | None" = None) -> bool:
    """¿Se puede usar la fuente ahora? Respeta el enfriamiento tras un bloqueo y, si no
    lo hay, hace UNA petición para comprobarlo. Si ve un bloqueo, lo apunta y avisa."""
    hasta = estado.bloqueo(fuente.nombre)
    if hasta:
        print(f"{NOMBRES.get(fuente.nombre, fuente.nombre)}: nos bloqueó hace poco; "
              f"no lo toco hasta el {hasta:%d/%m a las %H:%M}.")
        return False
    print(f"Comprobando {NOMBRES.get(fuente.nombre, fuente.nombre)}...", end=" ", flush=True)
    if fuente.disponible():
        print("ok")
        return True
    if fuente.bloqueada:
        _apuntar_bloqueo(fuente.nombre, estado, avisar)
    else:
        print("NO RESPONDE (¿caída o bloqueo de LaLiga?). Se reintentará más tarde.")
    return False


NOMBRES = {"mangafire": "MangaFire", "mangadex": "MangaDex"}


def _apuntar_bloqueo(nombre: str, estado: Estado, avisar: "_Avisos | None") -> None:
    hasta = estado.fijar_bloqueo(nombre, HORAS_BLOQUEO)
    estado.guardar()
    texto = (f"{NOMBRES.get(nombre, nombre)} ha bloqueado este servidor. No vuelvo a intentarlo hasta el "
             f"{hasta:%d/%m a las %H:%M}; no tienes que hacer nada.")
    print(f"BLOQUEADO. {texto}")
    if avisar:
        avisar.discord(f"🚫 **mangaser**: {texto}")
        avisar.kuma(False, f"{nombre} nos ha bloqueado")


def _listar(fuente: Fuente, serie: Serie, config: Config) -> list[Version]:
    """Versiones de la serie en esa fuente. Para no pedir lo mismo cada hora, se guarda
    HORAS_LISTA. Cada versión queda marcada con el nombre de la fuente que la dio: es la
    que luego se usa para descargarla."""
    from dataclasses import asdict, replace
    if getattr(fuente, "cachear_lista", False):
        cache = Cache(config.datos / "cache")
        datos = cache.obtener(f"lista-{fuente.nombre}-{serie.clave}", HORAS_LISTA,
                              lambda: [asdict(v) for v in fuente.listar_versiones(serie)])
        versiones = [Version(**d) for d in datos]
    else:
        versiones = fuente.listar_versiones(serie)
    return [v if v.fuente == fuente.nombre else replace(v, fuente=fuente.nombre) for v in versiones]


GUIA = """\
mangaser: sigue tus mangas, los descarga y los ordena en tomos para Komga.

Lo normal (no necesitas nada más):
  mangaser add URL          seguir una serie. El timer la irá bajando sola (cada 3 h, poco a poco)
  mangaser importar URL     seguirla y empezar a bajarla ya (despacio y como mucho 100 caps./día: tmux)
  mangaser list             qué series sigues
  mangaser check [SERIE]    qué hay nuevo y qué haría, sin tocar nada

Si algo no te cuadra:
  mangaser reparar          arreglar lo ya descargado (no se conecta a ninguna web)
  mangaser remove SERIE     dejar de seguir una serie (no borra nada)
  mangaser probar           comprobar que Komga, Discord y Kuma responden

SERIE puede ser un trozo del nombre o sus iniciales: "fairy", "orv", "ichi".
Las URL son las de MangaFire, p. ej. https://mangafire.to/title/w5x17-ichi-the-witch

Lo demás es automático: idioma (español si al menos el 80 % existe en español, si no
inglés), tomos cuando salen, portadas, ritmo prudente y avisos a Discord.
Otros comandos (run, portada, espacio): mangaser COMANDO --help
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mangaser",
        description=GUIA,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="mangaser COMANDO [opciones]",
    )
    parser.add_argument("--version", action="version", version=f"mangaser {__version__}")
    parser.add_argument("--config", type=Path,
                        help="ruta de series.toml (por defecto ~/.config/mangaser/series.toml)")
    sub = parser.add_subparsers(dest="comando", metavar="COMANDO")

    p_add = sub.add_parser("add", help="seguir series nuevas a partir de sus URL (una o varias)")
    p_add.add_argument("urls", nargs="+", metavar="URL", help="URL de la serie (p. ej. https://mangafire.to/title/...)")
    p_add.add_argument("--mangadex", help="ID de MangaDex, si la búsqueda automática se equivoca (solo con una URL)")
    p_add.add_argument("--carpeta", help="nombre de carpeta, si no quieres el propuesto (solo con una URL)")
    p_add.add_argument("--si", action="store_true", help="no preguntar: añadir directamente")
    p_por = sub.add_parser("portada", help="poner o cambiar la portada de un CBZ (sustituye a cbz-cover)")
    p_por.add_argument("archivo", type=Path, help="el CBZ")
    grupo = p_por.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--pagina", type=int, help="mover esta página (1 = primera) al principio")
    grupo.add_argument("--imagen", type=Path, help="usar esta imagen como portada")
    grupo.add_argument("--mangadex", metavar="ID", help="portada de MangaDex (con --tomo)")
    p_por.add_argument("--tomo", type=int, help="nº de tomo para --mangadex")
    p_por.add_argument("--idioma", default="en", help="idioma preferido de la portada de MangaDex (en, es, ja...)")
    lado = p_por.add_mutually_exclusive_group()
    lado.add_argument("--recortar-derecha", type=float, metavar="PROP",
                      help="la imagen es una sobrecubierta extendida: quedarse con la parte derecha "
                           "(ediciones occidentales), de ancho = alto × PROP (p. ej. 0.7)")
    lado.add_argument("--recortar-izquierda", type=float, metavar="PROP",
                      help="igual, con la parte izquierda (ediciones japonesas)")
    p_por.add_argument("--vista-previa", action="store_true",
                       help="no tocar el CBZ: guardar la portada resultante en /tmp para verla antes")
    p_imp = sub.add_parser("importar", help="seguir series y descargarlas enteras ya (a ritmo prudente)")
    p_imp.add_argument("urls", nargs="+", metavar="URL", help="URL de cada serie")
    p_imp.add_argument("--si", action="store_true", help="no preguntar nada")
    p_imp.add_argument("--max", type=int, help="tope de capítulos (por defecto, todos)")
    p_rep = sub.add_parser("reparar", help="arreglar lo ya descargado (títulos, versiones rotas, tomos disfrazados)")
    p_rep.add_argument("--si", action="store_true", help="no preguntar")
    p_rm = sub.add_parser("remove", help="dejar de seguir una serie (no borra archivos)")
    p_rm.add_argument("serie", help="nombre, trozo del nombre o iniciales")
    p_rm.add_argument("--si", action="store_true", help="no preguntar")
    sub.add_parser("list", help="series seguidas y cómo están configuradas (sin conexión)")
    sub.add_parser("espacio", help="cuánto ocupa cada serie, la papelera y el espacio libre")
    p_check = sub.add_parser("check", help="qué hay en la fuente y qué haría (solo lectura)")
    p_check.add_argument("serie", nargs="?", help="solo esta serie")
    p_run = sub.add_parser("run", help="hacerlo: descargar y organizar")
    p_run.add_argument("serie", nargs="?", help="solo esta serie")
    p_run.add_argument("--max", type=int, help="máximo de descargas en esta ejecución")
    p_run.add_argument("--silencioso", action="store_true",
                       help="sin avisos (ni Discord, ni Kuma, ni escaneo de Komga)")
    sub.add_parser("probar", help="comprobar Komga, Discord y Kuma (envía un mensaje de prueba)")

    args = parser.parse_args(argv)

    if args.comando is None:
        print(GUIA)
        return SALIDA_OK
    if args.comando == "portada":           # no necesita configuración
        return cmd_portada(args)

    try:
        config = cargar(args.config)
        if args.comando == "add":
            if len(args.urls) > 1 and (args.mangadex or args.carpeta):
                raise ConfigError("--mangadex y --carpeta solo se pueden usar con una URL")
            codigo = SALIDA_OK
            for indice, url in enumerate(args.urls):
                if len(args.urls) > 1:
                    print(f"\n===== {indice + 1}/{len(args.urls)}: {url}")
                try:
                    codigo = max(codigo, cmd_add(cargar(args.config), args.config or ruta_config(), args, url))
                except ConfigError as error:
                    print(f"  {error}", file=sys.stderr)
                    codigo = max(codigo, SALIDA_CONFIG)
            return codigo
        if args.comando == "importar":
            return cmd_importar(args)
        if args.comando == "remove":
            return cmd_remove(config, args.config or ruta_config(), args)
        series = _elegir(config, getattr(args, "serie", None))
    except (ConfigError, KeyError, FuenteDesconocida) as error:
        print(f"Error de configuración: {error.args[0] if error.args else error}", file=sys.stderr)
        return SALIDA_CONFIG

    estado = Estado.cargar(config.datos / "estado.json")

    if args.comando == "list":
        return cmd_list(config, estado)
    if args.comando == "espacio":
        return cmd_espacio(config)
    if args.comando == "probar":
        return cmd_probar(config, args.config or ruta_config())
    if args.comando == "check":
        return cmd_check(config, estado, series)
    if args.comando == "reparar":
        return cmd_reparar(config, estado, args)
    return cmd_run(config, estado, series, args.max or config.max_descargas,
                   ruta_config=args.config or ruta_config(), silencioso=args.silencioso)


def _elegir(config: Config, filtro: str | None) -> list[Serie]:
    series = [config.buscar(filtro)] if filtro else list(config.series)
    for serie in series:
        para_url(serie.url)          # error claro si la URL es de una web sin fuente
    return series


# --------------------------------------------------------------------------

def cmd_add(config: Config, ruta: Path, args, url: str) -> int:
    from . import mangadex
    from .alta import anadir_a_config, bloque_toml, proponer

    fuente = para_url(url)
    if not _fuente_lista(fuente, Estado.cargar(config.datos / "estado.json")):
        return SALIDA_FUENTE
    print("Buscando datos de la serie...\n")

    try:
        propuesta = proponer(
            url, config, fuente,
            buscar_mangadex=mangadex.buscar,
            reparto_mangadex=mangadex.reparto,
            ficha_mangadex=mangadex.ficha,
            mangadex_id=args.mangadex,
        )
    except FuenteBloqueada:
        _apuntar_bloqueo(fuente.nombre, Estado.cargar(config.datos / "estado.json"), None)
        return SALIDA_FUENTE
    except (FuenteNoDisponible, requests.RequestException) as error:
        print(f"No se pudo consultar los datos de la serie: {error}", file=sys.stderr)
        return SALIDA_FUENTE
    if args.carpeta:
        propuesta.ajustes["carpeta"] = args.carpeta
    for nota in propuesta.notas:
        print(f"  · {nota}")
    print(f"\nSe añadirá a {ruta}:\n")
    print("    " + bloque_toml(propuesta.ajustes).replace("\n", "\n    ").rstrip())
    print()

    if not args.si:
        respuesta = input("¿Añadir? [S/n] ").strip().lower()
        if respuesta not in ("", "s", "si", "sí", "y", "yes"):
            print("No se ha añadido nada.")
            return SALIDA_OK
    if propuesta.carpeta_existe and not propuesta.contenido.vacio:
        _copiar_al_adoptar(config, propuesta.carpeta)
    anadir_a_config(ruta, propuesta.ajustes)
    clave = cargar(ruta).buscar(propuesta.ajustes["nombre"]).clave
    opcion = f" --config {args.config}" if args.config else ""
    print(f"Añadida. Copia anterior en {ruta.name}.bak. Para ver qué haría: mangaser{opcion} check {clave}")
    return SALIDA_OK


def cmd_portada(args) -> int:
    """Sustituye a cbz-cover. Con recorte, la página original (la sobrecubierta
    entera) se QUEDA en el tomo y se añade una copia recortada como portada."""
    import zipfile

    from .cbz import Portada, extension_de, paginas, poner_portada
    from .imagenes import recortar

    if not args.archivo.is_file():
        print(f"No existe {args.archivo}", file=sys.stderr)
        return SALIDA_CONFIG
    proporcion = args.recortar_derecha or args.recortar_izquierda
    lado = "derecha" if args.recortar_derecha else "izquierda"
    try:
        if args.pagina is not None and not proporcion and not args.vista_previa:
            texto = poner_portada(args.archivo, pagina=args.pagina)   # mover la página, sin copiar
            print(f"{args.archivo.name}: {texto}")
            return SALIDA_OK

        # Obtener la imagen (página interna, archivo o MangaDex)
        if args.pagina is not None:
            nombres = paginas(args.archivo)
            if not 1 <= args.pagina <= len(nombres):
                raise ValueError(f"la página {args.pagina} no existe (hay {len(nombres)})")
            with zipfile.ZipFile(args.archivo) as z:
                datos, ext = z.read(nombres[args.pagina - 1]), extension_de(nombres[args.pagina - 1])
        elif args.imagen is not None:
            datos, ext = args.imagen.read_bytes(), extension_de(args.imagen.name)
        else:
            from . import mangadex
            if args.tomo is None:
                print("--mangadex necesita --tomo", file=sys.stderr)
                return SALIDA_CONFIG
            candidatas = mangadex.candidatas_portada(
                mangadex.portadas(args.mangadex), args.tomo, mangadex.preferencia_portada(args.idioma))
            if not candidatas:
                print(f"MangaDex no tiene portada del tomo {args.tomo}", file=sys.stderr)
                return SALIDA_FUENTE
            idioma, url = candidatas[0]
            datos, ext = mangadex.descargar_imagen(url), extension_de(url)
            print(f"Portada de MangaDex: {idioma}")

        if proporcion:
            datos, ext = recortar(datos, proporcion, lado)
        if args.vista_previa:
            destino = Path("/tmp") / f"mangaser-portada-{args.archivo.stem}{ext}"
            destino.write_bytes(datos)
            print(f"Vista previa guardada en {destino} (el CBZ no se ha tocado)")
            return SALIDA_OK
        texto = poner_portada(args.archivo, Portada(datos, ext))
        if args.pagina is not None:
            texto = (f"página {args.pagina} recortada por la {lado} y añadida como portada "
                     "(la página original se mantiene)" + texto.split("como portada", 1)[1])
        elif proporcion:
            texto += f" (recortada por la {lado})"
    except (ValueError, OSError, requests.RequestException) as error:
        print(f"No se pudo: {error}", file=sys.stderr)
        return SALIDA_FALLOS
    print(f"{args.archivo.name}: {texto}")
    return SALIDA_OK


def _copiar_al_adoptar(config: Config, carpeta: str) -> None:
    """Copia de seguridad de una carpeta que mangaser empieza a gestionar."""
    import shutil
    from datetime import datetime
    from .espacio import legible, tamano

    origen = config.biblioteca / carpeta
    ocupa = tamano(origen)
    libre = shutil.disk_usage(config.copias.parent if config.copias.parent.exists() else Path.home()).free
    if libre - ocupa < config.espacio_minimo_gb * 1024**3:
        print(f"  · No hago copia de «{carpeta}» ({legible(ocupa)}): dejaría el disco por debajo del mínimo.")
        return
    destino = config.copias / f"{carpeta}-{datetime.now():%Y%m%d-%H%M}"
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(origen, destino)
    print(f"  · Copia de seguridad de tu carpeta ({legible(ocupa)}) en {destino}")


def cmd_importar(args) -> int:
    """add + check + run sin tope de capítulos (pero con el ritmo prudente de siempre),
    para series completas o primeras importaciones."""
    ruta = args.config or ruta_config()
    buscadas = {u.rstrip("/") for u in args.urls}
    args.mangadex = args.carpeta = None
    for indice, url in enumerate(args.urls, 1):
        print(f"\n===== Alta {indice}/{len(args.urls)}: {url}")
        config = cargar(ruta)
        ya = next((s for s in config.series if s.url.rstrip("/") == url.rstrip("/")), None)
        if ya:
            print(f"  Ya la sigues como «{ya.nombre}»: se incluye en la importación.")
            continue
        try:
            cmd_add(config, ruta, args, url)
        except ConfigError as error:
            print(f"  {error}", file=sys.stderr)

    config = cargar(ruta)
    series = [s for s in config.series if s.url.rstrip("/") in buscadas]
    if not series:
        print("\nNo hay nada que importar.")
        return SALIDA_OK
    print(f"\n===== Plan de importación ({len(series)} serie(s))")
    estado = Estado.cargar(config.datos / "estado.json")
    codigo = cmd_check(config, estado, series, sugerir_run=False)
    if codigo == SALIDA_FUENTE:
        return codigo
    if not args.si:
        respuesta = input("\n¿Descargar ahora? (va despacio a propósito; déjalo en tmux) [S/n] ").strip().lower()
        if respuesta not in ("", "s", "si", "sí", "y", "yes"):
            print("No se ha descargado nada. Lo hará el timer poco a poco, o vuelve a lanzar `importar`.")
            return SALIDA_OK
    return cmd_run(config, estado, series, args.max or SIN_TOPE, ruta_config=ruta, silencioso=False)


def cmd_reparar(config: Config, estado: Estado, args) -> int:
    """Arregla lo ya descargado (sin conexión a ninguna fuente)."""
    from .reparar import aplicar, revisar

    with _cerrojo(config) as libre:
        if not libre:
            print("Ahora mismo hay otra ejecución de mangaser en marcha; prueba cuando acabe.", file=sys.stderr)
            return SALIDA_OCUPADO
        arreglos = revisar(config, estado)
        if not arreglos:
            print("Todo en orden: no hay nada que reparar.")
            return SALIDA_OK
        print(f"Arreglos propuestos ({len(arreglos)}). Lo que se quita va a la papelera, no se borra:\n")
        for nombre in dict.fromkeys(a.serie.nombre for a in arreglos):
            print(f"• {nombre}")
            for a in arreglos:
                if a.serie.nombre == nombre:
                    print(f"    - {a.texto}")
        if not args.si:
            respuesta = input("\n¿Aplicarlos? [S/n] ").strip().lower()
            if respuesta not in ("", "s", "si", "sí", "y", "yes"):
                print("No se ha cambiado nada.")
                return SALIDA_OK
        fallos = 0
        for a in arreglos:
            try:
                aplicar(a, config, estado)
            except Exception as error:
                fallos += 1
                print(f"  ✗ {a.texto}: {type(error).__name__}: {error}")
        print(f"\nHecho: {len(arreglos) - fallos} arreglo(s)" + (f", {fallos} fallido(s)" if fallos else "") + ".")
    _Avisos(config, args.config or ruta_config(), activo=True).komga()
    return SALIDA_FALLOS if fallos else SALIDA_OK


def cmd_remove(config: Config, ruta: Path, args) -> int:
    from .alta import quitar_de_config

    serie = config.buscar(args.serie)
    print(f"Se dejará de seguir «{serie.nombre}» (carpeta «{serie.carpeta}»).")
    print("No se borra ningún archivo: la carpeta y lo descargado se quedan donde están.")
    if not args.si:
        respuesta = input("¿Quitar de la configuración? [s/N] ").strip().lower()
        if respuesta not in ("s", "si", "sí", "y", "yes"):
            print("No se ha cambiado nada.")
            return SALIDA_OK
    quitar_de_config(ruta, serie.nombre)
    print(f"Quitada. Copia anterior en {ruta.name}.bak.")
    return SALIDA_OK


def cmd_list(config: Config, estado: Estado) -> int:
    print(f"Biblioteca: {config.biblioteca}   ·   datos: {config.datos}")
    for perfil in config.perfiles.values():
        print(f"Perfil «{perfil.nombre}»: {' > '.join(perfil.idiomas)}"
              f" · oficial primero: {_si_no(perfil.oficial_primero)} · mejorar: {_si_no(perfil.mejorar)}")
    print()
    if not config.series:
        print("No sigues ninguna serie todavía.")
    for serie in config.series:
        ultimo = estado.ultimo_capitulo(serie.clave)
        if ultimo is None:
            ultimo = serie.tengo_hasta
        print(f"• {serie.nombre}  [{serie.clave}]  →  {serie.carpeta}/")
        print(f"    seguir: {serie.seguir} · organizar: {serie.organizar}"
              f" · perfil: {serie.perfil.nombre} · tipo: {serie.tipo}")
        print(f"    último capítulo: {formato_numero(ultimo) if ultimo is not None else '—'}"
              f" · descargados por mangaser: {len(estado.capitulos(serie.clave))}")
    return SALIDA_OK


def cmd_check(config: Config, estado: Estado, series: list[Serie], sugerir_run: bool = True) -> int:
    from .espacio import resumen_espacio

    planes, codigo = _planificar_todo(series, estado, mostrar_info=True, config=config)
    total = sum(len(acciones) for _, acciones in planes)
    print(f"\nTotal: {total} acción(es)." + (" Para hacerlas: mangaser run" if sugerir_run else ""))
    for linea in resumen_espacio(_bytes_previstos(planes, config, estado), config):
        print(linea)
    return codigo


def _bytes_previstos(planes, config: Config, estado: Estado) -> int:
    from .espacio import estimar
    return sum(estimar(serie, acciones, config, estado).bytes for serie, acciones in planes)


def cmd_espacio(config: Config) -> int:
    from .espacio import legible, libre_gb, tamano

    filas = [(s.nombre, tamano(config.biblioteca / s.carpeta)) for s in config.series]
    ancho = max((len(n) for n, _ in filas), default=10)
    print(f"Biblioteca: {config.biblioteca}\n")
    for nombre, bytes_ in sorted(filas, key=lambda f: -f[1]):
        print(f"  {nombre:<{ancho}}  {legible(bytes_):>9}")
    print(f"  {'TOTAL series seguidas':<{ancho}}  {legible(sum(b for _, b in filas)):>9}\n")
    papelera = tamano(config.papelera)
    dias = f"se vacía lo de más de {config.papelera_dias} días" if config.papelera_dias else "no se vacía sola"
    print(f"Papelera de mangaser: {legible(papelera)} ({dias}) → {config.papelera}")
    print(f"Temporales: {legible(tamano(config.datos / 'staging'))}")
    if config.biblioteca.is_dir():
        print(f"Libre en el disco: {libre_gb(config.biblioteca):.1f} GB"
              f" (mangaser deja de descargar por debajo de {config.espacio_minimo_gb:g} GB)")
    return SALIDA_OK


def cmd_run(config: Config, estado: Estado, series: list[Serie], max_descargas: int,
            ruta_config: Path | None = None, silencioso: bool = True) -> int:
    from .espacio import hay_espacio, libre_gb, resumen_espacio, vaciar_papelera

    avisar = _Avisos(config, ruta_config, activo=not silencioso)
    if not config.biblioteca.is_dir():
        print(f"La biblioteca {config.biblioteca} no existe: no hago nada.", file=sys.stderr)
        avisar.kuma(False, "la biblioteca no existe (¿disco sin montar?)")
        return SALIDA_CONFIG
    for carpeta in vaciar_papelera(config.papelera, config.papelera_dias):
        print(f"Papelera: vaciado {carpeta.name} (más de {config.papelera_dias} días)")
    if not hay_espacio(config.biblioteca, config.espacio_minimo_gb):
        texto = (f"Quedan {libre_gb(config.biblioteca):.1f} GB libres (mínimo {config.espacio_minimo_gb:g} GB):"
                 " no descargo nada. Libera espacio o baja espacio_minimo_gb.")
        print(texto, file=sys.stderr)
        avisar.kuma(False, "sin espacio en el disco")
        avisar.discord("⚠️ **mangaser**: " + texto)
        return SALIDA_ESPACIO

    with _cerrojo(config) as libre:
        if not libre:
            print("Ya hay otra ejecución de mangaser en marcha.", file=sys.stderr)
            return SALIDA_OCUPADO

        planes, codigo = _planificar_todo(series, estado, mostrar_info=False, config=config, avisar=avisar)
        acciones = [a for _, lista in planes for a in lista]
        if not acciones:
            print("Nada que hacer.")
            if codigo == SALIDA_OK:
                avisar.kuma(True, "sin novedades")
            return codigo                     # fuente caída: sin latido (Kuma avisa a las 24 h)

        print()
        for linea in resumen_espacio(_bytes_previstos(planes, config, estado), config):
            print(linea)
        from .ejecutor import PAUSA, descargas_necesarias
        total = sum(descargas_necesarias(a, estado) for a in acciones)
        usadas = {v.fuente for a in acciones for v in ([a.version] if hasattr(a, "version") else
                                                       getattr(a, "versiones", ()))}
        quedan_hoy = max(0, min((config.max_diario - estado.descargas_hoy(f) for f in usadas),
                                default=config.max_diario))
        capitulos = min(total, max_descargas, quedan_hoy)
        minutos = capitulos * (sum(PAUSA) / 2 + 10) / 60
        duracion = f"~{minutos / 60:.1f} h" if minutos >= 90 else f"~{max(1, round(minutos))} min"
        tope = "" if max_descargas >= SIN_TOPE else f", como mucho {max_descargas} en esta ejecución"
        if total > capitulos and capitulos == quedan_hoy:
            tope = f" (quedan {quedan_hoy} del tope de {config.max_diario} al día; el resto, mañana)"
        print(f"Ejecutando {len(acciones)} acción(es): {capitulos} capítulo(s) a descargar{tope}, "
              f"con pausas de {PAUSA[0]:.0f}-{PAUSA[1]:.0f} s entre uno y otro ({duracion}).")
        resultado = ejecutar(acciones, config, estado, por_nombre, max_descargas,
                             hay_espacio=lambda: hay_espacio(config.biblioteca, config.espacio_minimo_gb))

    print(f"\nHechas: {len(resultado.hechas)} · fallidas: {len(resultado.fallidas)}"
          f" · pendientes para la próxima ejecución: {resultado.pendientes}")

    if resultado.por_serie:
        avisar.komga()
    if resultado.por_serie or resultado.fallidas or resultado.sin_espacio:
        # (el bloqueo ya tiene su propio aviso; aquí solo lo hecho y lo fallido)
        from .avisos import resumen
        extra = [f"⚠️ Disco casi lleno: quedan {libre_gb(config.biblioteca):.1f} GB; descargas paradas"] \
            if resultado.sin_espacio else []
        if resultado.tope_diario:
            extra.append(f"⏸ Tope diario ({config.max_diario} caps.) alcanzado: lo pendiente sigue mañana.")
        avisar.discord(resumen(resultado.por_serie, resultado.fallidas, resultado.pendientes, extra))

    if resultado.tope_diario:
        print(f"Tope diario alcanzado ({config.max_diario} capítulos): lo pendiente sigue mañana.")
    if resultado.bloqueada:                   # después del resumen: es lo último que lees
        _apuntar_bloqueo(resultado.bloqueada, estado, avisar)
    if resultado.sin_espacio:
        avisar.kuma(False, "sin espacio en el disco")
        return SALIDA_ESPACIO
    if resultado.bloqueada:
        return SALIDA_FUENTE                  # ya se avisó (Discord + Kuma en rojo)
    if resultado.fuente_caida:
        return SALIDA_FUENTE                  # sin latido: si dura 24 h, Kuma avisa
    if codigo == SALIDA_OK or resultado.hechas:
        avisar.kuma(True, f"{sum(len(v) for v in resultado.por_serie.values())} novedad(es)")
    if resultado.fallidas:
        return SALIDA_FALLOS
    return codigo


@contextlib.contextmanager
def _cerrojo(config: Config):
    """Impide que el timer y tú lancéis dos ejecuciones a la vez. Da True si está libre."""
    config.datos.mkdir(parents=True, exist_ok=True)
    with open(config.datos / "mangaser.lock", "w") as cerrojo:
        try:
            fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


class _Avisos:
    """Komga, Discord y Kuma. Si falta un secreto, esa parte no se usa; si falla,
    se informa pero nunca se interrumpe la ejecución."""

    def __init__(self, config: Config, ruta_config: Path | None, activo: bool):
        from .avisos import Secretos, cargar_secretos, ruta_secretos
        self.config = config
        self.activo = activo and ruta_config is not None
        self.s = cargar_secretos(ruta_secretos(ruta_config)) if self.activo else Secretos()
        if self.s.aviso_permisos:
            print(f"Aviso: {self.s.aviso_permisos}", file=sys.stderr)

    def _intentar(self, nombre: str, funcion, *args) -> bool:
        try:
            funcion(*args)
            return True
        except Exception as error:
            print(f"({nombre}: no se pudo: {type(error).__name__}: {error})", file=sys.stderr)
            return False

    def komga(self) -> None:
        if self.activo and self.s.komga_api_key and self.config.komga_url:
            from .avisos import komga_escanear
            if self._intentar("Komga", komga_escanear, self.config.komga_url,
                              self.config.komga_biblioteca, self.s.komga_api_key):
                print("Komga: escaneo de la biblioteca solicitado.")

    def discord(self, texto: str) -> None:
        if self.activo and self.s.discord_webhook:
            from .avisos import discord_enviar
            self._intentar("Discord", discord_enviar, self.s.discord_webhook, texto)

    def kuma(self, ok: bool, mensaje: str) -> None:
        if self.activo and self.s.kuma_push:
            from .avisos import kuma_latido
            self._intentar("Kuma", kuma_latido, self.s.kuma_push, ok, mensaje)


def cmd_probar(config: Config, ruta_config: Path) -> int:
    from .avisos import (cargar_secretos, discord_enviar, komga_comprobar, kuma_latido,
                         ruta_secretos)

    ruta = ruta_secretos(ruta_config)
    s = cargar_secretos(ruta)
    print(f"Secretos: {ruta} {'(existe)' if ruta.is_file() else '(NO EXISTE)'}")
    if s.aviso_permisos:
        print(f"  ⚠ {s.aviso_permisos}")
    fallos = 0

    def probar(nombre, configurado, funcion, *args):
        nonlocal fallos
        if not configurado:
            print(f"  · {nombre}: sin configurar (se omite)")
            return
        try:
            extra = funcion(*args)
            print(f"  ✓ {nombre}: correcto" + (f" ({extra})" if extra else ""))
        except Exception as error:
            fallos += 1
            print(f"  ✗ {nombre}: {type(error).__name__}: {error}")

    probar("Komga", bool(s.komga_api_key and config.komga_url),
           lambda: f"biblioteca «{komga_comprobar(config.komga_url, config.komga_biblioteca, s.komga_api_key)}»")
    probar("Discord", bool(s.discord_webhook), discord_enviar, s.discord_webhook,
           "📚 **mangaser**: mensaje de prueba. Si lo ves, los avisos funcionan.")
    probar("Kuma", bool(s.kuma_push), kuma_latido, s.kuma_push, True, "prueba de mangaser")
    return SALIDA_FALLOS if fallos else SALIDA_OK


def _planificar_todo(series: list[Serie], estado: Estado, mostrar_info: bool, config: Config,
                     avisar: "_Avisos | None" = None):
    """Analiza y planifica cada serie. Comprueba cada fuente una sola vez."""
    disponibles: dict[str, bool] = {}
    planes: list[tuple[Serie, list[Accion]]] = []
    codigo = SALIDA_OK
    for serie in series:
        completa = estado.completa_hasta(serie.clave)
        if completa:
            if mostrar_info:
                print(f"\n• {serie.nombre}: terminada y completa; no se consulta hasta el {completa:%d/%m}.")
            continue
        fuentes = de_la_serie(serie, config.fuentes)
        if not fuentes:
            print(f"• {serie.nombre}: ninguna de las fuentes activas ({', '.join(config.fuentes)}) sirve "
                  "para esta serie. Revisa [fuentes] o su línea «fuentes».")
            continue
        versiones, falla = [], ""
        for fuente in fuentes:
            if fuente.nombre not in disponibles:
                disponibles[fuente.nombre] = _fuente_lista(fuente, estado, avisar)
            if not disponibles[fuente.nombre]:
                falla = f"{NOMBRES.get(fuente.nombre, fuente.nombre)} no está disponible"
                break
            try:
                versiones += _listar(fuente, serie, config)
            except FuenteBloqueada:
                _apuntar_bloqueo(fuente.nombre, estado, avisar)
                disponibles[fuente.nombre] = False      # ni una petición más a esta fuente
                falla = f"{NOMBRES.get(fuente.nombre, fuente.nombre)} nos ha bloqueado"
                break
            except FuenteNoDisponible as error:
                falla = f"{NOMBRES.get(fuente.nombre, fuente.nombre)} falló ({error})"
                break
        if falla:
            # Sin la lista de TODAS sus fuentes no se planifica: con datos a medias la regla
            # de idioma podría cambiar sin motivo, o faltarían versiones mejores.
            if len(fuentes) > 1:
                print(f"• {serie.nombre}: {falla}; no la toco con datos a medias. "
                      "Para usar solo otras fuentes: fuentes = [...] en su bloque.")
            else:
                print(f"• {serie.nombre}: {falla}; se reintentará más tarde.")
            codigo = SALIDA_FUENTE
            continue
        analisis = analizar(serie, estado, versiones)
        contexto = cargar_contexto(serie, config, estado) if serie.organizar != "capitulos" else Contexto()
        acciones = planificar(serie, analisis, contexto)
        planes.append((serie, acciones))
        if (not acciones and serie.organizar != "capitulos" and contexto.publicacion
                and contexto.publicacion.terminada and not analisis.faltan):
            estado.marcar_completa(serie.clave, DIAS_COMPLETA)    # ni listarla durante un mes
            estado.guardar()
        if mostrar_info:
            _mostrar(analisis, acciones, contexto, config, estado)
        else:
            for aviso in contexto.avisos:
                print(f"  ({serie.nombre}: {aviso})")
    return planes, codigo


def _mostrar(a: Analisis, acciones: list[Accion], ctx: Contexto, config: Config, estado: Estado) -> None:
    s = a.serie
    print(f"\n• {s.nombre}  (seguir: {s.seguir} · organizar: {s.organizar} · perfil: {s.perfil.nombre})")
    idiomas = ", ".join(f"{i}: {n}" for i, n in a.capitulos_por_idioma.items()) or "ninguno"
    por_fuente: dict[str, int] = {}
    for version in (v for lista in a.versiones.values() for v in lista):
        por_fuente[version.fuente] = por_fuente.get(version.fuente, 0) + 1
    if por_fuente:
        print("    fuentes: " + ", ".join(f"{NOMBRES.get(f, f)} ({n} versiones)" for f, n in por_fuente.items()))
    print(f"    en las fuentes: hasta el {formato_numero(a.ultimo_fuente) if a.ultimo_fuente is not None else '—'}"
          f" · por idioma: {idiomas}")
    if a.ignorados_raros:
        print(f"    numeración rara, se ignora: {len(a.ignorados_raros)} entradas"
              f" (p. ej. {', '.join(formato_numero(n) for n in a.ignorados_raros[:3])}…)")
    if a.sin_version_aceptable:
        print("    solo en idiomas fuera del perfil (se ignoran): "
              + ", ".join(formato_numero(n) for n in a.sin_version_aceptable[:15])
              + ("…" if len(a.sin_version_aceptable) > 15 else ""))
    if a.idioma_principal:
        nombres = {"es": "español", "en": "inglés", "ja": "japonés", "fr": "francés", "pt": "portugués"}
        familias_ = [k for k in a.cobertura if k.endswith("*")]
        cobertura = ", ".join(f"{nombres.get(k[:-1], k[:-1])} {a.cobertura[k]:.0%}" for k in familias_)
        print(f"    idioma: {nombres.get(a.idioma_principal, a.idioma_principal)}"
              f"  ({cobertura}; hace falta {s.perfil.cobertura_minima:.0%})."
              " Lo que falte, en otro idioma hasta que salga.")
    if a.tomos_disfrazados:
        print("    se ignoran (son tomos enteros subidos como capítulo): caps. "
              + ", ".join(formato_numero(n) for n in a.tomos_disfrazados))
    if a.rechazadas:
        print(f"    versiones descartadas antes por estar mal: {a.rechazadas} (no se vuelven a bajar)")
    if s.organizar != "capitulos" and (ctx.reparto or ctx.manuales):
        pub = ctx.publicacion
        publicados = (f"{pub.tomos} publicados{' (terminada)' if pub.terminada else ''}"
                      if pub and pub.tomos is not None else "publicados: ¿?")
        origen = f"MangaDex conoce {sum(1 for k in ctx.reparto if k != 'none')}"
        if ctx.manuales:
            origen += f" · tu reparto: {len(ctx.manuales)}"
        print(f"    tomos: {origen} · {publicados}"
              f" · confirmados: {_rangos(ctx.confirmados) or 'ninguno'}"
              + (f" · ya existen: {_rangos(sorted(ctx.tomos_existentes))}" if ctx.tomos_existentes else ""))
    for aviso in ctx.avisos:
        print(f"    aviso: {aviso}")
    if not acciones:
        print("    Nada que hacer.")
        return
    from .espacio import estimar, legible
    e = estimar(s, acciones, config, estado)
    if e.descargas or e.reutilizados:
        extra = f" + {e.reutilizados} sueltos que pasan a tomo" if e.reutilizados else ""
        print(f"    espacio: {e.descargas} caps. a descargar{extra} ≈ {legible(e.bytes)}"
              f" ({legible(e.media)}/cap., {'media de tus archivos' if e.medida else 'media de referencia'})")
    print(f"    PLAN ({len(acciones)}):")
    for accion in acciones[:25]:
        print(f"      - {accion.describir()}")
    if len(acciones) > 25:
        print(f"      … y {len(acciones) - 25} más")


def _rangos(numeros: list[int]) -> str:
    """[1,2,3,5,7,8] -> '1-3, 5, 7-8'."""
    trozos, inicio, anterior = [], None, None
    for n in numeros:
        if inicio is not None and n == anterior + 1:
            anterior = n
            continue
        if inicio is not None:
            trozos.append(f"{inicio}-{anterior}" if anterior != inicio else str(inicio))
        inicio = anterior = n
    if inicio is not None:
        trozos.append(f"{inicio}-{anterior}" if anterior != inicio else str(inicio))
    return ", ".join(trozos)


def _si_no(valor: bool) -> str:
    return "sí" if valor else "no"


if __name__ == "__main__":
    sys.exit(main())
