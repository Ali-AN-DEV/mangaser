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
import fcntl
import sys
from pathlib import Path

import requests

from . import __version__
from .acciones import Accion
from .analisis import Analisis, analizar, describir
from .config import ConfigError, cargar, ruta_config
from .ejecutor import ejecutar
from .estado import Estado
from .fuentes import Fuente, FuenteDesconocida, FuenteNoDisponible, para_url
from .modelos import Config, Serie, formato_numero
from .contexto import Contexto, cargar as cargar_contexto
from .organizadores import planificar

SALIDA_OK, SALIDA_CONFIG, SALIDA_FUENTE, SALIDA_FALLOS, SALIDA_OCUPADO, SALIDA_ESPACIO = 0, 1, 3, 4, 5, 6


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mangaser",
        description="Sigue manga en emisión y lo organiza en tomos, al estilo *arr.",
    )
    parser.add_argument("--version", action="version", version=f"mangaser {__version__}")
    parser.add_argument("--config", type=Path,
                        help="ruta de series.toml (por defecto ~/.config/mangaser/series.toml)")
    sub = parser.add_subparsers(dest="comando", required=True, metavar="COMANDO")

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

    args = parser.parse_args(argv)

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
    if args.comando == "check":
        return cmd_check(config, estado, series)
    return cmd_run(config, estado, series, args.max or config.max_descargas)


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
    print(f"Comprobando {fuente.nombre}...", end=" ", flush=True)
    if not fuente.disponible():
        print("NO RESPONDE. Prueba más tarde.")
        return SALIDA_FUENTE
    print("ok. Buscando datos de la serie...\n")

    try:
        propuesta = proponer(
            url, config, fuente,
            buscar_mangadex=mangadex.buscar,
            reparto_mangadex=mangadex.reparto,
            ficha_mangadex=mangadex.ficha,
            mangadex_id=args.mangadex,
        )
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


def cmd_check(config: Config, estado: Estado, series: list[Serie]) -> int:
    planes, codigo = _planificar_todo(series, estado, mostrar_info=True, config=config)
    total = sum(len(acciones) for _, acciones in planes)
    print(f"Total: {total} acción(es). Para hacerlas: mangaser run")
    return codigo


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


def cmd_run(config: Config, estado: Estado, series: list[Serie], max_descargas: int) -> int:
    from .espacio import hay_espacio, libre_gb, vaciar_papelera

    if not config.biblioteca.is_dir():
        print(f"La biblioteca {config.biblioteca} no existe: no hago nada.", file=sys.stderr)
        return SALIDA_CONFIG
    for carpeta in vaciar_papelera(config.papelera, config.papelera_dias):
        print(f"Papelera: vaciado {carpeta.name} (más de {config.papelera_dias} días)")
    if not hay_espacio(config.biblioteca, config.espacio_minimo_gb):
        print(f"Quedan {libre_gb(config.biblioteca):.1f} GB libres (mínimo {config.espacio_minimo_gb:g} GB):"
              " no descargo nada. Libera espacio o baja espacio_minimo_gb.", file=sys.stderr)
        return SALIDA_ESPACIO

    config.datos.mkdir(parents=True, exist_ok=True)
    with open(config.datos / "mangaser.lock", "w") as cerrojo:
        try:
            # Cerrojo: impide que el timer y tú lancéis dos ejecuciones a la vez.
            fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Ya hay otra ejecución de mangaser en marcha.", file=sys.stderr)
            return SALIDA_OCUPADO

        planes, codigo = _planificar_todo(series, estado, mostrar_info=False, config=config)
        acciones = [a for _, lista in planes for a in lista]
        if not acciones:
            print("Nada que hacer.")
            return codigo

        print(f"\nEjecutando {len(acciones)} acción(es) (máximo {max_descargas} descargas):")
        resultado = ejecutar(acciones, config, estado, _fuente, max_descargas,
                             hay_espacio=lambda: hay_espacio(config.biblioteca, config.espacio_minimo_gb))

    print(f"\nHechas: {len(resultado.hechas)} · fallidas: {len(resultado.fallidas)}"
          f" · pendientes para la próxima ejecución: {resultado.pendientes}")
    if resultado.sin_espacio:
        return SALIDA_ESPACIO
    if resultado.fuente_caida:
        return SALIDA_FUENTE
    if resultado.fallidas:
        return SALIDA_FALLOS
    return codigo


def _fuente(serie: Serie) -> Fuente:
    return para_url(serie.url)


def _planificar_todo(series: list[Serie], estado: Estado, mostrar_info: bool, config: Config):
    """Analiza y planifica cada serie. Comprueba cada fuente una sola vez."""
    disponibles: dict[str, bool] = {}
    planes: list[tuple[Serie, list[Accion]]] = []
    codigo = SALIDA_OK
    for serie in series:
        fuente = _fuente(serie)
        if fuente.nombre not in disponibles:
            print(f"Comprobando {fuente.nombre}...", end=" ", flush=True)
            disponibles[fuente.nombre] = fuente.disponible()
            print("ok" if disponibles[fuente.nombre]
                  else "NO RESPONDE (¿bloqueo de LaLiga o caída?). Se reintentará más tarde.")
        if not disponibles[fuente.nombre]:
            codigo = SALIDA_FUENTE
            continue
        try:
            analisis = analizar(serie, estado, fuente.listar_versiones(serie))
        except FuenteNoDisponible as error:
            print(f"• {serie.nombre}: la fuente falló ({error})")
            codigo = SALIDA_FUENTE
            continue
        contexto = cargar_contexto(serie, config, estado) if serie.organizar != "capitulos" else Contexto()
        acciones = planificar(serie, analisis, contexto)
        planes.append((serie, acciones))
        if mostrar_info:
            _mostrar(analisis, acciones, contexto)
        else:
            for aviso in contexto.avisos:
                print(f"  ({serie.nombre}: {aviso})")
    return planes, codigo


def _mostrar(a: Analisis, acciones: list[Accion], ctx: Contexto) -> None:
    s = a.serie
    print(f"\n• {s.nombre}  (seguir: {s.seguir} · organizar: {s.organizar} · perfil: {s.perfil.nombre})")
    idiomas = ", ".join(f"{i}: {n}" for i, n in a.capitulos_por_idioma.items()) or "ninguno"
    print(f"    en la fuente: hasta el {formato_numero(a.ultimo_fuente) if a.ultimo_fuente is not None else '—'}"
          f" · por idioma: {idiomas}")
    if a.ignorados_raros:
        print(f"    numeración rara, se ignora: {len(a.ignorados_raros)} entradas"
              f" (p. ej. {', '.join(formato_numero(n) for n in a.ignorados_raros[:3])}…)")
    if a.sin_version_aceptable:
        print("    solo en idiomas fuera del perfil (se ignoran): "
              + ", ".join(formato_numero(n) for n in a.sin_version_aceptable[:15])
              + ("…" if len(a.sin_version_aceptable) > 15 else ""))
    for m in a.mejoras:
        print(f"    mejora posible (fase 5): cap. {formato_numero(m.numero)} {describir(m.actual)} → {describir(m.mejor)}")
    if a.idioma_principal:
        cobertura = ", ".join(f"{i} {c:.0%}" for i, c in a.cobertura.items())
        print(f"    idioma principal: {a.idioma_principal}  ({cobertura}; mínimo {s.perfil.cobertura_minima:.0%})")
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
