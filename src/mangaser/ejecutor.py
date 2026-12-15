"""Ejecutor: aplica las acciones una a una, guardando el estado tras cada una.

Si se corta a mitad (apagón, Ctrl+C), lo ya hecho queda registrado y la
siguiente ejecución continúa por donde iba: el planificador ya no volverá
a pedir lo que esté en el estado.

Reglas de seguridad:
  - Nunca escribe fuera de la biblioteca.
  - Nunca sobrescribe un archivo que no figure en su estado.
  - Escribe primero como .tmp y luego renombra (atómico en el mismo disco).
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .acciones import Accion, ConstruirTomo, DescargarCapitulo, FijarLineaBase
from .analisis import describir
from .cbz import Portada, extension_de, montar_tomo
from .comicinfo import Metadatos, escribir_con_comicinfo
from .estado import Estado
from .fuentes import Fuente, FuenteNoDisponible
from .modelos import Config, Serie, formato_numero


class ErrorSeguridad(Exception):
    """Algo que mangaser se niega a hacer para no estropear nada."""


@dataclass
class Resultado:
    hechas: list[str] = field(default_factory=list)
    por_serie: dict[str, list[str]] = field(default_factory=dict)   # para el resumen de Discord
    fallidas: list[str] = field(default_factory=list)
    pendientes: int = 0
    fuente_caida: bool = False
    sin_espacio: bool = False


def descargas_necesarias(accion: Accion, estado: Estado) -> int:
    """Capítulos que habrá que descargar para hacer esta acción."""
    if isinstance(accion, DescargarCapitulo):
        return 1
    if isinstance(accion, ConstruirTomo):
        return sum(_reutilizable(accion.serie, v, estado) is None for v in accion.versiones)
    return 0


def progreso(hechas: int, total: int, segundos: float) -> str:
    """' · 25/143 caps. · quedan ~14 min' (solo si hay algo que contar)."""
    if total < 2 or hechas == 0:
        return ""
    texto = f"  · {hechas}/{total} caps."
    if hechas < total:
        restante = segundos / hechas * (total - hechas)
        if restante >= 3600:
            texto += f" · quedan ~{restante / 3600:.1f} h"
        else:
            texto += f" · quedan ~{max(1, round(restante / 60))} min"
    return texto


def _pendientes(acciones: list[Accion]) -> int:
    return sum(isinstance(a, (DescargarCapitulo, ConstruirTomo)) for a in acciones)


def ejecutar(
    acciones: list[Accion],
    config: Config,
    estado: Estado,
    fuente_de: Callable[[Serie], Fuente],
    max_descargas: int,
    informar: Callable[[str], None] | None = None,
    descargar_imagen: Callable[[str], bytes] | None = None,
    hay_espacio: Callable[[], bool] = lambda: True,
) -> Resultado:
    """`max_descargas` limita los capítulos descargados por ejecución. Un tomo no se
    parte: si empieza, termina (aunque supere el límite cuando es lo primero)."""
    informar = informar or (lambda texto: print(texto, flush=True))
    r = Resultado()
    descargas = 0
    previstas = [descargas_necesarias(a, estado) for a in acciones]
    total = min(sum(previstas), max(max_descargas, next((n for n in previstas if n), 0)))
    inicio = time.monotonic()
    for indice, accion in enumerate(acciones):
        necesarias = descargas_necesarias(accion, estado)
        if necesarias and descargas > 0 and descargas + necesarias > max_descargas:
            r.pendientes = _pendientes(acciones[indice:])
            break
        if necesarias and descargas >= max_descargas:
            r.pendientes = _pendientes(acciones[indice:])
            break
        if necesarias and not hay_espacio():
            r.sin_espacio = True
            r.pendientes = _pendientes(acciones[indice:])
            informar("  ✗ queda poco espacio libre en el disco: no se descarga nada más.")
            break
        try:
            texto = _aplicar(accion, config, estado, fuente_de, descargar_imagen, informar)
        except FuenteNoDisponible as error:
            r.fuente_caida = True
            r.fallidas.append(f"{accion.describir()}: {error}")
            informar(f"  ✗ la fuente dejó de responder: {error}. Se seguirá en la próxima ejecución.")
            r.pendientes = _pendientes(acciones[indice + 1:])
            break
        except Exception as error:  # una acción fallida no debe parar las demás
            r.fallidas.append(f"{accion.describir()}: {error}")
            informar(f"  ✗ {accion.describir()}: {type(error).__name__}: {error}")
            continue
        descargas += necesarias
        r.hechas.append(texto)
        if not isinstance(accion, FijarLineaBase):
            r.por_serie.setdefault(accion.serie.nombre, []).append(texto.split(" → ")[0])
        informar(f"  ✓ {texto}{progreso(descargas, total, time.monotonic() - inicio)}")
    return r


# --------------------------------------------------------------------------

def _aplicar(accion: Accion, config: Config, estado: Estado, fuente_de,
             descargar_imagen=None, informar=print) -> str:
    if isinstance(accion, FijarLineaBase):
        estado.fijar_linea_base(accion.serie.clave, accion.numero)
        estado.guardar()
        return accion.describir()
    if isinstance(accion, DescargarCapitulo):
        return _descargar_capitulo(accion, config, estado, fuente_de(accion.serie))
    if isinstance(accion, ConstruirTomo):
        if descargar_imagen is None:
            from .mangadex import descargar_imagen
        return _construir_tomo(accion, config, estado, fuente_de(accion.serie),
                               descargar_imagen, informar)
    raise TypeError(f"Acción desconocida: {accion!r}")


def ruta_segura(config: Config, relativo: str) -> Path:
    """Ruta dentro de la biblioteca; error si intentara salir de ella."""
    biblioteca = config.biblioteca.resolve()
    destino = (biblioteca / relativo).resolve()
    if biblioteca not in destino.parents:
        raise ErrorSeguridad(f"{relativo} queda fuera de la biblioteca {biblioteca}")
    return destino


def _descargar_capitulo(
    accion: DescargarCapitulo, config: Config, estado: Estado, fuente: Fuente
) -> str:
    serie, version = accion.serie, accion.version
    destino = ruta_segura(config, accion.relativo)
    if destino.exists():
        raise ErrorSeguridad(f"ya existe {destino.name} y no lo creó mangaser: no lo toco")

    staging = config.datos / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    descargado = staging / f"{serie.clave}-{formato_numero(version.numero)}-{version.id_fuente}.cbz"
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        descargado.unlink(missing_ok=True)
        fuente.descargar(serie, version, descargado)

        destino.parent.mkdir(exist_ok=True)       # la carpeta de la serie (no la biblioteca)
        meta = Metadatos(
            serie=serie.carpeta,
            numero=formato_numero(version.numero),
            titulo=version.titulo or f"Capítulo {formato_numero(version.numero)}",
            idioma=version.idioma,
            tipo=serie.tipo,
            web=serie.url,
            notas=f"mangaser · {version.fuente} · {describir(version)} · id {version.id_fuente}",
        )
        paginas = escribir_con_comicinfo(descargado, temporal, meta)
        os.replace(temporal, destino)
    finally:
        descargado.unlink(missing_ok=True)
        temporal.unlink(missing_ok=True)

    estado.registrar_capitulo(
        serie.clave,
        formato_numero(version.numero),
        {
            "idioma": version.idioma,
            "oficial": version.oficial,
            "fuente": version.fuente,
            "id_fuente": version.id_fuente,
            "archivo": accion.relativo,
            "paginas": paginas,
            "fecha": datetime.now().isoformat(timespec="seconds"),
        },
    )
    estado.guardar()
    return f"cap. {formato_numero(version.numero)} ({describir(version)}, {paginas} págs.) → {accion.relativo}"


# -- Tomos ---------------------------------------------------------------------

def _reutilizable(serie: Serie, version, estado: Estado) -> str | None:
    """Ruta relativa del capítulo suelto si ya está descargado con ESTA misma versión."""
    ficha = estado.capitulos(serie.clave).get(formato_numero(version.numero))
    if (ficha and ficha.get("tomo") is None and ficha.get("archivo")
            and ficha.get("idioma") == version.idioma and ficha.get("oficial") == version.oficial
            and str(ficha.get("id_fuente")) == version.id_fuente):
        return ficha["archivo"]
    return None


def a_papelera(config: Config, ruta: Path) -> Path:
    """Mueve un archivo de la biblioteca a la papelera (nunca se borra)."""
    relativo = ruta.resolve().relative_to(config.biblioteca.resolve())
    destino = config.papelera / datetime.now().strftime("%Y-%m-%d") / relativo
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        destino = destino.with_name(f"{destino.stem}-{datetime.now():%H%M%S}{destino.suffix}")
    shutil.move(ruta, destino)
    return destino


def _construir_tomo(accion: ConstruirTomo, config: Config, estado: Estado, fuente: Fuente,
                    descargar_imagen, informar) -> str:
    serie = accion.serie
    destino = ruta_segura(config, accion.relativo)
    if destino.exists():
        raise ErrorSeguridad(f"ya existe {destino.name} y no lo creó mangaser: no lo toco")

    trabajo = config.datos / "staging" / f"{serie.clave}-tomo-{accion.tomo}"
    shutil.rmtree(trabajo, ignore_errors=True)
    trabajo.mkdir(parents=True)
    try:
        archivos: list[Path] = []
        sueltos: list[Path] = []
        descargados = 0
        for version in accion.versiones:
            reutilizable = _reutilizable(serie, version, estado)
            if reutilizable and (ruta := ruta_segura(config, reutilizable)).exists():
                archivos.append(ruta)
                continue
            ruta = trabajo / f"{formato_numero(version.numero)}.cbz"
            fuente.descargar(serie, version, ruta)
            archivos.append(ruta)
            descargados += 1

        portada, nota_portada = decidir_portada(list(accion.portadas), primera_pagina(archivos[0]),
                                                descargar_imagen)

        meta = Metadatos(
            serie=serie.carpeta,
            numero=str(accion.tomo),
            volumen=accion.tomo,
            titulo=f"Tomo {accion.tomo}",
            idioma=accion.idioma,
            tipo=serie.tipo,
            web=serie.url,
            notas=(f"mangaser · tomo {accion.tomo} · caps. "
                   + ", ".join(formato_numero(v.numero) for v in accion.versiones)
                   + f" · {accion.idioma}"),
        )
        destino.parent.mkdir(exist_ok=True)
        paginas = montar_tomo(archivos, destino, meta, portada)
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)

    # Los capítulos sueltos de este tomo (de cualquier versión) van a la papelera.
    numeros = {formato_numero(v.numero) for v in accion.versiones}
    for texto, ficha in estado.capitulos(serie.clave).items():
        if texto in numeros and ficha.get("tomo") is None and ficha.get("archivo"):
            suelto = ruta_segura(config, ficha["archivo"])
            if suelto.exists():
                a_papelera(config, suelto)
                sueltos.append(suelto)

    ahora = datetime.now().isoformat(timespec="seconds")
    for v in accion.versiones:
        estado.registrar_capitulo(serie.clave, formato_numero(v.numero), {
            "idioma": v.idioma, "oficial": v.oficial, "fuente": v.fuente,
            "id_fuente": v.id_fuente, "archivo": accion.relativo, "tomo": accion.tomo, "fecha": ahora,
        })
    estado.registrar_tomo(serie.clave, accion.tomo, {
        "capitulos": [v.numero for v in accion.versiones], "idioma": accion.idioma,
        "archivo": accion.relativo, "paginas": paginas, "portada": bool(portada), "fecha": ahora,
    })
    estado.guardar()
    extra = f", {len(sueltos)} sueltos a la papelera" if sueltos else ""
    return (f"tomo {accion.tomo}: {len(accion.versiones)} caps. ({descargados} descargados{extra}), "
            f"{paginas} págs., {nota_portada} → {accion.relativo}")


def primera_pagina(cbz: Path) -> bytes | None:
    import zipfile
    from .cbz import paginas as paginas_de
    nombres = paginas_de(cbz)
    if not nombres:
        return None
    with zipfile.ZipFile(cbz) as z:
        return z.read(nombres[0])


def decidir_portada(candidatas: list[tuple[str, str]], primera: bytes | None,
                    descargar_imagen) -> tuple[Portada | None, str]:
    """Elige la portada del tomo, o ninguna si el tomo ya la trae.

    1. Se descargan las portadas de MangaDex de ese tomo (todas las candidatas).
    2. Si la primera página del tomo ES una de ellas (aunque cambie el tamaño),
       el tomo ya trae portada: no se añade nada.
    3. Si no, la primera candidata (en orden: idioma del tomo, inglés, japonés)
       que tenga buena calidad.
    """
    from .imagenes import misma_imagen, portada_aceptable

    descargadas = []
    for idioma, url in candidatas:
        try:
            descargadas.append((idioma, url, descargar_imagen(url)))
        except Exception:
            continue
    if not descargadas:
        return None, "sin portada (MangaDex no tiene)" if not candidatas else "sin portada (no se pudo descargar)"
    if primera is not None:
        for idioma, _, datos in descargadas:
            if misma_imagen(primera, datos):
                return None, f"ya traía su portada ({idioma})"
    descartadas = []
    for idioma, url, datos in descargadas:
        valida, motivo = portada_aceptable(datos)
        if valida:
            return Portada(datos, extension_de(url)), f"portada {idioma} añadida ({motivo})"
        descartadas.append(f"{idioma}: {motivo}")
    return None, "sin portada (descartadas: " + "; ".join(descartadas) + ")"
