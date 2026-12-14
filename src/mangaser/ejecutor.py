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
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .acciones import Accion, DescargarCapitulo, FijarLineaBase
from .analisis import describir
from .comicinfo import Metadatos, escribir_con_comicinfo
from .estado import Estado
from .fuentes import Fuente, FuenteNoDisponible
from .modelos import Config, Serie, formato_numero


class ErrorSeguridad(Exception):
    """Algo que mangaser se niega a hacer para no estropear nada."""


@dataclass
class Resultado:
    hechas: list[str] = field(default_factory=list)
    fallidas: list[str] = field(default_factory=list)
    pendientes: int = 0
    fuente_caida: bool = False


def ejecutar(
    acciones: list[Accion],
    config: Config,
    estado: Estado,
    fuente_de: Callable[[Serie], Fuente],
    max_descargas: int,
    informar: Callable[[str], None] = print,
) -> Resultado:
    r = Resultado()
    descargas = 0
    for indice, accion in enumerate(acciones):
        if isinstance(accion, DescargarCapitulo) and descargas >= max_descargas:
            r.pendientes = sum(isinstance(a, DescargarCapitulo) for a in acciones[indice:])
            break
        try:
            texto = _aplicar(accion, config, estado, fuente_de)
        except FuenteNoDisponible as error:
            r.fuente_caida = True
            r.fallidas.append(f"{accion.describir()}: {error}")
            informar(f"  ✗ la fuente dejó de responder: {error}. Se seguirá en la próxima ejecución.")
            r.pendientes = sum(isinstance(a, DescargarCapitulo) for a in acciones[indice + 1:])
            break
        except Exception as error:  # una acción fallida no debe parar las demás
            r.fallidas.append(f"{accion.describir()}: {error}")
            informar(f"  ✗ {accion.describir()}: {type(error).__name__}: {error}")
            continue
        if isinstance(accion, DescargarCapitulo):
            descargas += 1
        r.hechas.append(texto)
        informar(f"  ✓ {texto}")
    return r


# --------------------------------------------------------------------------

def _aplicar(accion: Accion, config: Config, estado: Estado, fuente_de) -> str:
    if isinstance(accion, FijarLineaBase):
        estado.fijar_linea_base(accion.serie.clave, accion.numero)
        estado.guardar()
        return accion.describir()
    if isinstance(accion, DescargarCapitulo):
        return _descargar_capitulo(accion, config, estado, fuente_de(accion.serie))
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
