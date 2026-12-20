"""Ejecutor: aplica las acciones una a una, guardando el estado tras cada una.

Si se corta a mitad (apagón, Ctrl+C), lo ya hecho queda registrado y la
siguiente ejecución continúa por donde iba: el planificador ya no volverá
a pedir lo que esté en el estado.

Reglas de seguridad:
  - Nunca escribe fuera de la biblioteca.
  - Nunca sobrescribe un archivo que no figure en su estado.
  - Escribe primero como .tmp y luego renombra (atómico en el mismo disco).

Reglas de prudencia con la fuente (aprendidas con el bloqueo de MangaFire):
  - Entre dos descargas hay SIEMPRE una pausa aleatoria (PAUSA): ~60-70 caps./hora
    como mucho, se lance como se lance (timer o `importar`). No es configurable al alza.
  - Si la fuente nos bloquea (403/429), se para en el acto: ni un intento más.
  - Tras FALLOS_SEGUIDOS fallos seguidos, se para también: algo va mal con la fuente.

Cada descarga se comprueba (validar): una versión rota (1 página) o un tomo entero
subido como capítulo se descarta, se prueba otra versión y se recuerda para no volver
a bajarla.
"""

from __future__ import annotations

import os
import random
import shutil
import statistics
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
from .fuentes import CapituloNoDescargable, Fuente, FuenteBloqueada, FuenteNoDisponible
from .modelos import Config, Serie, Version, formato_numero, titulo_capitulo, tomo_en_titulo

PAUSA = (30.0, 60.0)          # segundos entre descargas si la fuente no dice otra cosa
SIN_PAUSAS = False            # solo para las pruebas
FALLOS_SEGUIDOS = 3           # tantos fallos seguidos = la fuente tiene problemas: parar
MIN_PAGINAS = 3               # menos que esto es una versión rota
MAX_PAGINAS = {"manga": 150, "manhwa": 400}   # más que esto, "capítulo" sospechoso de ser un tomo


class ErrorSeguridad(Exception):
    """Algo que mangaser se niega a hacer para no estropear nada."""


class ErrorContenido(Exception):
    """La descarga no es un capítulo válido (rota, o un tomo entero disfrazado)."""

    def __init__(self, version: Version, motivo: str, permanente: bool = False):
        super().__init__(f"cap. {formato_numero(version.numero)} ({describir(version)}): {motivo}")
        self.version = version
        self.motivo = motivo
        self.permanente = permanente      # un tomo disfrazado no se arregla solo; una rota, quizá


class Ritmo:
    """Pausa entre descargas, llevada POR FUENTE: cada una con su ritmo (Fuente.pausa).
    Con `pausa` fija se ignora el de la fuente; `dormir` se puede sustituir en las pruebas."""

    def __init__(self, pausa: tuple[float, float] | None = None, dormir: Callable[[float], None] = time.sleep):
        self.fija = pausa
        self.dormir = dormir
        self._ultima: dict[str, float] = {}

    def esperar(self, fuente: str = "", pausa: tuple[float, float] | None = None) -> None:
        p = self.fija if self.fija is not None else ((0.0, 0.0) if SIN_PAUSAS else (pausa or PAUSA))
        ultima = self._ultima.get(fuente)
        if ultima is not None and p[1] > 0:
            restante = random.uniform(*p) - (time.monotonic() - ultima)
            if restante > 0:
                self.dormir(restante)
        self._ultima[fuente] = time.monotonic()


def problema_contenido(paginas: int, titulo: str, tipo: str, mediana: float | None) -> tuple[str, bool] | None:
    """¿Esto NO es un capítulo válido? Devuelve (motivo, permanente) o None si está bien."""
    tomo = tomo_en_titulo(titulo)
    if tomo is not None:
        return f"es el tomo {tomo} entero subido como capítulo", True
    if paginas < MIN_PAGINAS:
        return f"versión rota: {paginas} página(s)", False
    limite = MAX_PAGINAS.get(tipo, 150)
    if mediana and tipo == "manga":
        limite = min(limite, max(5 * mediana, 100))
    if paginas > limite:
        return f"{paginas} páginas: parece un tomo entero, no un capítulo", True
    return None


def mediana_paginas(serie: Serie, estado: Estado) -> float | None:
    """Páginas típicas de un capítulo de la serie (con al menos 5 capítulos sueltos)."""
    valores = [f["paginas"] for f in estado.capitulos(serie.clave).values()
               if f.get("tomo") is None and isinstance(f.get("paginas"), int)]
    return statistics.median(valores) if len(valores) >= 5 else None


@dataclass
class Resultado:
    hechas: list[str] = field(default_factory=list)
    por_serie: dict[str, list[str]] = field(default_factory=dict)   # para el resumen de Discord
    fallidas: list[str] = field(default_factory=list)
    pendientes: int = 0
    fuente_caida: bool = False
    bloqueada: str = ""              # nombre de la fuente que nos bloqueó (no tocarla en horas)
    tope_diario: bool = False        # se llegó al máximo de capítulos del día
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
    ritmo: Ritmo | None = None,
) -> Resultado:
    """`max_descargas` limita los capítulos descargados por ejecución. Un tomo no se
    parte: si empieza, termina (aunque supere el límite cuando es lo primero)."""
    informar = informar or (lambda texto: print(texto, flush=True))
    ritmo = ritmo or Ritmo()
    r = Resultado()
    descargas = 0
    seguidos = 0
    previstas = [descargas_necesarias(a, estado) for a in acciones]
    total = min(sum(previstas), max(max_descargas, next((n for n in previstas if n), 0)))
    inicio = time.monotonic()
    for indice, accion in enumerate(acciones):
        necesarias = descargas_necesarias(accion, estado)
        por_fuente = _por_fuente(accion, estado)
        if any(estado.descargas_hoy(f) + n > config.max_diario for f, n in por_fuente.items()):
            r.tope_diario = True
            informar(f"  ⏸ tope diario alcanzado ({config.max_diario} capítulos): sigue mañana.")
            r.pendientes = _pendientes(acciones[indice:])
            break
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
            texto = _aplicar(accion, config, estado, fuente_de, descargar_imagen, informar, ritmo)
        except FuenteBloqueada as error:
            r.fuente_caida = True
            r.bloqueada = getattr(error, "fuente", "") or "la fuente"
            informar(f"  ✗ {error}. Paro aquí: insistir solo alargaría el bloqueo.")
            r.pendientes = _pendientes(acciones[indice:])
            break
        except FuenteNoDisponible as error:
            r.fuente_caida = True
            informar(f"  ✗ la fuente dejó de responder: {error}. Se seguirá en la próxima ejecución.")
            r.pendientes = _pendientes(acciones[indice:])
            break
        except ErrorContenido as error:      # versión mala: ya está apuntada; la fuente va bien
            r.fallidas.append(str(error))
            informar(f"  ✗ {error} (descartada; se usará otra versión si la hay)")
            seguidos = 0
            continue
        except Exception as error:  # una acción fallida no debe parar las demás...
            r.fallidas.append(f"{accion.describir()}: {error}")
            informar(f"  ✗ {accion.describir()}: {type(error).__name__}: {error}")
            seguidos += 1
            if seguidos >= FALLOS_SEGUIDOS:  # ...salvo que fallen varias seguidas
                r.fuente_caida = True
                informar(f"  ✗ {seguidos} fallos seguidos: paro por prudencia; se seguirá en la próxima ejecución.")
                r.pendientes = _pendientes(acciones[indice + 1:])
                break
            continue
        seguidos = 0
        descargas += necesarias
        r.hechas.append(texto)
        if not isinstance(accion, FijarLineaBase):
            r.por_serie.setdefault(accion.serie.nombre, []).append(texto.split(" → ")[0])
        informar(f"  ✓ {texto}{progreso(descargas, total, time.monotonic() - inicio)}")
    return r


# --------------------------------------------------------------------------

def _aplicar(accion: Accion, config: Config, estado: Estado, fuente_de,
             descargar_imagen=None, informar=print, ritmo: Ritmo | None = None) -> str:
    ritmo = ritmo or Ritmo()
    if isinstance(accion, FijarLineaBase):
        estado.fijar_linea_base(accion.serie.clave, accion.numero)
        estado.guardar()
        return accion.describir()
    if isinstance(accion, DescargarCapitulo):
        return _descargar_capitulo(accion, config, estado, fuente_de, ritmo)
    if isinstance(accion, ConstruirTomo):
        if descargar_imagen is None:
            from .mangadex import descargar_imagen
        return _construir_tomo(accion, config, estado, fuente_de,
                               descargar_imagen, informar, ritmo)
    raise TypeError(f"Acción desconocida: {accion!r}")


def ruta_segura(config: Config, relativo: str) -> Path:
    """Ruta dentro de la biblioteca; error si intentara salir de ella."""
    biblioteca = config.biblioteca.resolve()
    destino = (biblioteca / relativo).resolve()
    if biblioteca not in destino.parents:
        raise ErrorSeguridad(f"{relativo} queda fuera de la biblioteca {biblioteca}")
    return destino


def bajar_y_validar(serie: Serie, version: Version, destino: Path, fuente: Fuente,
                    estado: Estado, ritmo: Ritmo) -> int:
    """Descarga una versión en `destino` (staging) y comprueba que es un capítulo de
    verdad. Si no lo es, la apunta como rechazada y lanza ErrorContenido."""
    from .cbz import paginas as paginas_de

    ritmo.esperar(fuente.nombre, getattr(fuente, "pausa", None))
    destino.unlink(missing_ok=True)
    estado.contar_descarga(version.fuente)   # cuenta para el tope diario aunque luego falle
    try:
        fuente.descargar(serie, version, destino)
    except FuenteNoDisponible as error:      # (también FuenteBloqueada) para saber cuál fue
        error.fuente = fuente.nombre
        raise
    except CapituloNoDescargable as error:
        # La web va bien pero este capítulo no: se aparta un día (no atasca la cola).
        destino.unlink(missing_ok=True)
        estado.rechazar(serie.clave, version.id_fuente, formato_numero(version.numero), str(error), dias=1)
        estado.guardar()
        raise ErrorContenido(version, str(error)) from error
    paginas = len(paginas_de(destino))
    problema = problema_contenido(paginas, version.titulo, serie.tipo, mediana_paginas(serie, estado))
    if problema:
        motivo, permanente = problema
        destino.unlink(missing_ok=True)
        estado.rechazar(serie.clave, version.id_fuente, formato_numero(version.numero), motivo, permanente)
        estado.guardar()
        raise ErrorContenido(version, motivo, permanente)
    return paginas


def _descargar_capitulo(
    accion: DescargarCapitulo, config: Config, estado: Estado, fuente_de, ritmo: Ritmo
) -> str:
    serie = accion.serie
    destino = ruta_segura(config, accion.relativo)
    ficha_actual = estado.capitulos(serie.clave).get(formato_numero(accion.version.numero))
    es_mio = bool(ficha_actual and ficha_actual.get("tomo") is None
                  and ficha_actual.get("archivo") == accion.relativo)
    if destino.exists() and not (accion.reemplaza and es_mio):
        raise ErrorSeguridad(f"ya existe {destino.name} y no lo creó mangaser: no lo toco")

    staging = config.datos / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    candidatas = [accion.version, *accion.alternativas]
    ultimo_error: ErrorContenido | None = None
    for version in candidatas:
        descargado = staging / f"{serie.clave}-{formato_numero(version.numero)}-{version.id_fuente}.cbz"
        try:
            try:
                bajar_y_validar(serie, version, descargado, fuente_de(version.fuente), estado, ritmo)
            except ErrorContenido as error:
                ultimo_error = error
                continue
            destino.parent.mkdir(exist_ok=True)       # la carpeta de la serie (no la biblioteca)
            meta = Metadatos(
                serie=serie.carpeta,
                numero=formato_numero(version.numero),
                titulo=titulo_capitulo(version.numero, version.titulo),
                idioma=version.idioma,
                tipo=serie.tipo,
                web=serie.url,
                notas=f"mangaser · {version.fuente} · {describir(version)} · id {version.id_fuente}",
            )
            paginas = escribir_con_comicinfo(descargado, temporal, meta)
            if destino.exists():                      # mejora: el viejo, a la papelera (copia)
                copia_a_papelera(config, destino)
            os.replace(temporal, destino)
        finally:
            descargado.unlink(missing_ok=True)
            temporal.unlink(missing_ok=True)
        break
    else:
        raise ultimo_error or ErrorContenido(accion.version, "sin versiones válidas")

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
    n = formato_numero(version.numero)
    otra = " (la primera estaba mal)" if version != accion.version else ""
    if accion.reemplaza:
        return f"cap. {n} cambiado a {describir(version)}{otra} ({paginas} págs.) → {accion.relativo}"
    return f"cap. {n} ({describir(version)}{otra}, {paginas} págs.) → {accion.relativo}"


# -- Tomos ---------------------------------------------------------------------

def _reutilizable(serie: Serie, version, estado: Estado) -> str | None:
    """Ruta relativa del capítulo suelto si ya está descargado en el mismo idioma y con
    la misma oficialidad. No se mira el identificador ni la fuente: MangaFire cambió sus
    identificadores en dic-2026, y el mismo capítulo puede venir de otra fuente; volver a
    bajarlo solo gastaría peticiones."""
    ficha = estado.capitulos(serie.clave).get(formato_numero(version.numero))
    if (ficha and ficha.get("tomo") is None and ficha.get("archivo")
            and ficha.get("idioma") == version.idioma and ficha.get("oficial") == version.oficial):
        return ficha["archivo"]
    return None


def _por_fuente(accion: Accion, estado: Estado) -> dict[str, int]:
    """Cuántas descargas pediría la acción a cada fuente (para el tope diario)."""
    if isinstance(accion, DescargarCapitulo):
        return {accion.version.fuente: 1}
    if isinstance(accion, ConstruirTomo):
        cuenta: dict[str, int] = {}
        for version in accion.versiones:
            if not _reutilizable(accion.serie, version, estado):
                cuenta[version.fuente] = cuenta.get(version.fuente, 0) + 1
        return cuenta
    return {}


def _destino_papelera(config: Config, ruta: Path) -> Path:
    relativo = ruta.resolve().relative_to(config.biblioteca.resolve())
    destino = config.papelera / datetime.now().strftime("%Y-%m-%d") / relativo
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        destino = destino.with_name(f"{destino.stem}-{datetime.now():%H%M%S}{destino.suffix}")
    return destino


def copia_a_papelera(config: Config, ruta: Path) -> Path:
    """Copia (sin quitarlo) un archivo a la papelera: para sustituirlo luego de golpe."""
    destino = _destino_papelera(config, ruta)
    shutil.copy2(ruta, destino)
    return destino


def a_papelera(config: Config, ruta: Path) -> Path:
    """Mueve un archivo de la biblioteca a la papelera (nunca se borra)."""
    destino = _destino_papelera(config, ruta)
    shutil.move(ruta, destino)
    return destino


def _construir_tomo(accion: ConstruirTomo, config: Config, estado: Estado, fuente_de,
                    descargar_imagen, informar, ritmo: Ritmo | None = None) -> str:
    ritmo = ritmo or Ritmo()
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
            # Si un capítulo está mal, el tomo no se monta; en la próxima ejecución se
            # planifica otra vez sin esa versión (otro idioma, o los capítulos sueltos).
            bajar_y_validar(serie, version, ruta, fuente_de(version.fuente), estado, ritmo)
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
