"""`mangaser reparar`: arregla lo que ya está descargado, SIN conectarse a ninguna fuente.

Revisa los capítulos sueltos que bajó mangaser y corrige lo que hoy se haría de otra forma:
  - Título sin número ("th Hunt: Traitor"): se reescribe el ComicInfo ("80th Hunt: Traitor").
  - Versión rota (pocas páginas, como el 87 de Ichi): a la papelera; se olvida y se apunta
    como descartada, para que la próxima ejecución baje otra versión (o, pasada una
    semana, vuelva a probar esa por si la fuente la arregló).
  - Tomo entero disfrazado de capítulo ("capítulo 0" con título "Volume 1"):
      · si ese tomo ya lo tienes, el duplicado va a la papelera (Ichi);
      · si no lo tienes, se convierte en ese tomo: se renombra a "Volume NN" (NANA).

Nada se borra: todo lo que se quita va a la papelera.
"""

from __future__ import annotations

import os
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from .biblioteca import analizar_carpeta
from .comicinfo import Metadatos, escribir_con_comicinfo
from .ejecutor import a_papelera, mediana_paginas, problema_contenido, ruta_segura
from .estado import Estado
from .modelos import Config, Serie, titulo_capitulo, tomo_en_titulo
from .organizadores.volumenes import nombre_tomo


@dataclass
class Arreglo:
    serie: Serie
    numero: str                    # el capítulo, como en el estado ("87", "0")
    tipo: str                      # "titulo" | "rota" | "duplicado" | "a_tomo"
    texto: str                     # para mostrar
    nuevo_titulo: str = ""
    tomo: int | None = None


def _comicinfo(cbz: Path) -> dict[str, str]:
    try:
        with zipfile.ZipFile(cbz) as z:
            nombre = next((n for n in z.namelist() if n.lower().endswith("comicinfo.xml")), None)
            if not nombre:
                return {}
            raiz = ET.fromstring(z.read(nombre))
    except (zipfile.BadZipFile, ET.ParseError, OSError):
        return {}
    return {hijo.tag: (hijo.text or "") for hijo in raiz}


def revisar(config: Config, estado: Estado) -> list[Arreglo]:
    arreglos: list[Arreglo] = []
    for serie in config.series:
        mediana = mediana_paginas(serie, estado)
        tomos = {int(t) for t in estado.tomos(serie.clave)}
        tomos |= analizar_carpeta(config.biblioteca / serie.carpeta).tomos
        for numero, ficha in sorted(estado.capitulos(serie.clave).items(), key=lambda kv: float(kv[0])):
            if ficha.get("tomo") is not None or not ficha.get("archivo"):
                continue
            archivo = config.biblioteca / ficha["archivo"]
            if not archivo.is_file():
                continue
            info = _comicinfo(archivo)
            titulo = info.get("Title", "")
            paginas = ficha.get("paginas") if isinstance(ficha.get("paginas"), int) else 0
            nombre = Path(ficha["archivo"]).name
            problema = problema_contenido(paginas, titulo, serie.tipo, mediana)
            if problema:
                motivo, es_tomo = problema
                if es_tomo:
                    n = tomo_en_titulo(titulo) or (1 if float(numero) == 0 else None)
                    if n is not None and n not in tomos:
                        arreglos.append(Arreglo(serie, numero, "a_tomo",
                                                f"{nombre}: {motivo} → pasa a ser el tomo {n}", tomo=n))
                        tomos.add(n)
                    else:
                        ya = f"ya tienes el tomo {n}" if n is not None else "no sé de qué tomo es"
                        arreglos.append(Arreglo(serie, numero, "duplicado",
                                                f"{nombre}: {motivo}; {ya} → papelera"))
                else:
                    arreglos.append(Arreglo(serie, numero, "rota",
                                            f"{nombre}: {motivo} → papelera; se bajará otra versión"))
                continue
            arreglado = titulo_capitulo(float(numero), titulo) if titulo else ""
            if titulo and arreglado != titulo:
                arreglos.append(Arreglo(serie, numero, "titulo",
                                        f"{nombre}: título «{titulo}» → «{arreglado}»", nuevo_titulo=arreglado))
    return arreglos


def aplicar(arreglo: Arreglo, config: Config, estado: Estado) -> str:
    serie, numero = arreglo.serie, arreglo.numero
    ficha = estado.capitulos(serie.clave)[numero]
    archivo = ruta_segura(config, ficha["archivo"])

    if arreglo.tipo == "titulo":
        info = _comicinfo(archivo)
        meta = Metadatos(serie=info.get("Series", serie.carpeta), numero=info.get("Number", numero),
                         titulo=arreglo.nuevo_titulo, idioma=ficha.get("idioma", ""), tipo=serie.tipo,
                         web=info.get("Web", serie.url), notas=info.get("Notes", ""))
        _reescribir(archivo, meta)
        return arreglo.texto

    if arreglo.tipo in ("rota", "duplicado"):
        a_papelera(config, archivo)
        estado.olvidar_capitulo(serie.clave, numero)
        if ficha.get("id_fuente"):
            estado.rechazar(serie.clave, str(ficha["id_fuente"]), numero,
                            "tomo disfrazado" if arreglo.tipo == "duplicado" else "versión rota",
                            permanente=arreglo.tipo == "duplicado")
        estado.guardar()
        return arreglo.texto

    if arreglo.tipo == "a_tomo":
        relativo = nombre_tomo(serie, arreglo.tomo)
        destino = ruta_segura(config, relativo)
        if destino.exists():
            raise FileExistsError(f"ya existe {destino.name}: no lo piso")
        meta = Metadatos(serie=serie.carpeta, numero=str(arreglo.tomo), volumen=arreglo.tomo,
                         titulo=f"Tomo {arreglo.tomo}", idioma=ficha.get("idioma", ""), tipo=serie.tipo,
                         web=serie.url,
                         notas=f"mangaser · tomo {arreglo.tomo} subido entero por la fuente "
                               f"(id {ficha.get('id_fuente', '?')})")
        temporal = destino.with_name(destino.name + ".tmp")
        try:
            paginas = escribir_con_comicinfo(archivo, temporal, meta)
            os.replace(temporal, destino)
        finally:
            temporal.unlink(missing_ok=True)
        a_papelera(config, archivo)
        estado.olvidar_capitulo(serie.clave, numero)
        if ficha.get("id_fuente"):
            estado.rechazar(serie.clave, str(ficha["id_fuente"]), numero, "tomo disfrazado", permanente=True)
        estado.registrar_tomo(serie.clave, arreglo.tomo, {
            "capitulos": [], "idioma": ficha.get("idioma", ""), "archivo": relativo, "paginas": paginas,
            "portada": True, "origen": "tomo subido entero por la fuente",
            "fecha": datetime.now().isoformat(timespec="seconds")})
        estado.guardar()
        return arreglo.texto
    raise ValueError(arreglo.tipo)


def _reescribir(archivo: Path, meta: Metadatos) -> None:
    temporal = archivo.with_name(archivo.name + ".tmp")
    try:
        escribir_con_comicinfo(archivo, temporal, meta)
        os.replace(temporal, archivo)
    finally:
        temporal.unlink(missing_ok=True)


__all__ = ["Arreglo", "aplicar", "revisar"]
