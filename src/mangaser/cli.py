"""Comandos de mangaser.

Códigos de salida (útiles para el timer de systemd y para Kuma):
  0 = todo bien · 1 = error de configuración · 3 = la fuente no responde
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .comprobar import Informe, comprobar
from .config import ConfigError, cargar
from .estado import Estado
from .fuentes import fuente_por_defecto
from .modelos import Config, Version, formato_numero

SALIDA_OK = 0
SALIDA_CONFIG = 1
SALIDA_FUENTE = 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mangaser",
        description="Sigue manga en emisión y lo organiza en tomos, al estilo *arr.",
    )
    parser.add_argument("--version", action="version", version=f"mangaser {__version__}")
    parser.add_argument("--config", type=Path, help="ruta de series.toml (por defecto ~/.config/mangaser/series.toml)")
    sub = parser.add_subparsers(dest="comando", required=True, metavar="COMANDO")

    sub.add_parser("list", help="series seguidas y su estado (sin conexión)")
    p_check = sub.add_parser("check", help="qué hay nuevo o mejorable (solo lectura)")
    p_check.add_argument("serie", nargs="?", help="comprobar solo esta serie")

    args = parser.parse_args(argv)

    try:
        config = cargar(args.config)
    except ConfigError as error:
        print(f"Error de configuración: {error}", file=sys.stderr)
        return SALIDA_CONFIG

    estado = Estado.cargar()

    if args.comando == "list":
        return cmd_list(config, estado)
    if args.comando == "check":
        return cmd_check(config, estado, args.serie)
    return SALIDA_OK


# --------------------------------------------------------------------------

def cmd_list(config: Config, estado: Estado) -> int:
    if not config.series:
        print("No sigues ninguna serie todavía.")
        return SALIDA_OK
    print(f"Biblioteca: {config.biblioteca}")
    print(f"Perfil: idiomas {' > '.join(config.perfil.idiomas)}"
          f" · oficial primero: {_si_no(config.perfil.oficial_primero)}"
          f" · mejorar: {_si_no(config.perfil.mejorar)}\n")
    for serie in config.series:
        ultimo = estado.ultimo_capitulo(serie.clave)
        if ultimo is None:
            ultimo = serie.tengo_hasta
        en_almacen = len(estado.capitulos(serie.clave))
        print(f"• {serie.nombre}  [{serie.clave}]")
        print(f"    carpeta: {serie.carpeta}")
        print(f"    tomo en curso: {serie.tomo_en_curso or '—'}"
              f" · último capítulo: {formato_numero(ultimo) if ultimo is not None else '—'}"
              f" · en almacén: {en_almacen}"
              f" · tomos adoptados protegidos: {_si_no(serie.proteger_adoptados)}")
    return SALIDA_OK


def cmd_check(config: Config, estado: Estado, filtro: str | None) -> int:
    if filtro:
        try:
            series = [config.buscar(filtro)]
        except KeyError as error:
            print(error.args[0], file=sys.stderr)
            return SALIDA_CONFIG
    else:
        series = list(config.series)

    fuente = fuente_por_defecto()
    print(f"Comprobando {fuente.nombre}...", end=" ", flush=True)
    if not fuente.disponible():
        print("NO RESPONDE (¿bloqueo de LaLiga o caída?). Se reintentará más tarde.")
        return SALIDA_FUENTE
    print("ok\n")

    hubo_error = False
    for serie in series:
        informe = comprobar(serie, config.perfil, estado, fuente)
        _mostrar(informe)
        hubo_error |= bool(informe.error)
    return SALIDA_FUENTE if hubo_error else SALIDA_OK


def _mostrar(inf: Informe) -> None:
    print(f"• {inf.serie.nombre}")
    if inf.error:
        print(f"    ERROR: {inf.error}\n")
        return

    idiomas = ", ".join(f"{i}: {n}" for i, n in inf.capitulos_por_idioma.items()) or "ninguno"
    tengo = formato_numero(inf.ultimo_tengo) if inf.ultimo_tengo is not None else "nada"
    disponible = formato_numero(inf.ultimo_fuente) if inf.ultimo_fuente is not None else "—"
    print(f"    tengo hasta: {tengo} · último en la fuente: {disponible} · capítulos por idioma: {idiomas}")

    if inf.nuevos:
        print(f"    NUEVOS ({len(inf.nuevos)}):")
        for nuevo in inf.nuevos:
            otras = ", ".join(_corta(v) for v in nuevo.alternativas)
            extra = f"  (también: {otras})" if otras else ""
            print(f"      cap. {formato_numero(nuevo.numero):>6}  →  {_corta(nuevo.elegida)}{extra}")
    else:
        print("    Sin capítulos nuevos.")

    if inf.sin_version_aceptable:
        numeros = ", ".join(formato_numero(n) for n in inf.sin_version_aceptable)
        print(f"    Solo en idiomas fuera del perfil (se ignoran): {numeros}")

    for m in inf.mejoras:
        print(f"    MEJORA cap. {formato_numero(m.numero)}: {_corta(m.actual)} → {_corta(m.mejor)}")
    print()


def _corta(v: Version) -> str:
    return f"{v.idioma} {'oficial' if v.oficial else 'no oficial'}"


def _si_no(valor: bool) -> str:
    return "sí" if valor else "no"


if __name__ == "__main__":
    sys.exit(main())
