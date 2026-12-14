"""Comprobación de una serie: qué hay nuevo y qué se podría mejorar. SOLO LECTURA."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .estado import Estado
from .fuentes.base import Fuente, FuenteNoDisponible
from .modelos import Perfil, Serie, Version
from .perfil import aceptable, mejor, puntuacion


@dataclass
class Nuevo:
    numero: float
    elegida: Version                      # la que se descargaría
    alternativas: list[Version]           # otras versiones aceptables del mismo capítulo


@dataclass
class Mejora:
    numero: float
    actual: Version
    mejor: Version


@dataclass
class Informe:
    serie: Serie
    error: str = ""
    ultimo_tengo: float | None = None
    ultimo_fuente: float | None = None
    capitulos_por_idioma: dict[str, int] = field(default_factory=dict)
    nuevos: list[Nuevo] = field(default_factory=list)
    sin_version_aceptable: list[float] = field(default_factory=list)
    mejoras: list[Mejora] = field(default_factory=list)


def ultimo_que_tengo(serie: Serie, estado: Estado) -> float | None:
    """El mayor entre lo que hay en el almacén y lo que dice `tengo_hasta`."""
    candidatos = [
        n for n in (estado.ultimo_capitulo(serie.clave), serie.tengo_hasta) if n is not None
    ]
    return max(candidatos) if candidatos else None


def agrupar(versiones: list[Version]) -> dict[float, list[Version]]:
    por_numero: dict[float, list[Version]] = defaultdict(list)
    for v in versiones:
        por_numero[v.numero].append(v)
    return por_numero


def comprobar(serie: Serie, perfil: Perfil, estado: Estado, fuente: Fuente) -> Informe:
    informe = Informe(serie=serie, ultimo_tengo=ultimo_que_tengo(serie, estado))

    try:
        versiones = fuente.listar_versiones(serie)
    except FuenteNoDisponible as error:
        informe.error = str(error)
        return informe

    por_numero = agrupar(versiones)
    if por_numero:
        informe.ultimo_fuente = max(por_numero)

    por_idioma: dict[str, set[float]] = defaultdict(set)
    for v in versiones:
        por_idioma[v.idioma].add(v.numero)
    informe.capitulos_por_idioma = {i: len(n) for i, n in sorted(por_idioma.items())}

    # Capítulos nuevos: número mayor que el último que tengo.
    for numero in sorted(por_numero):
        if informe.ultimo_tengo is not None and numero <= informe.ultimo_tengo:
            continue
        elegida = mejor(por_numero[numero], perfil)
        if elegida is None:
            informe.sin_version_aceptable.append(numero)
            continue
        alternativas = [
            v for v in por_numero[numero] if v != elegida and aceptable(v, perfil)
        ]
        informe.nuevos.append(Nuevo(numero, elegida, alternativas))

    # Mejoras: capítulos del almacén con una versión mejor disponible.
    if perfil.mejorar:
        for texto, ficha in estado.capitulos(serie.clave).items():
            numero = float(texto)
            actual = Version(
                numero=numero,
                idioma=ficha["idioma"],
                oficial=ficha["oficial"],
                fuente=ficha.get("fuente", ""),
                id_fuente=str(ficha.get("id_fuente", "")),
            )
            candidata = mejor(por_numero.get(numero, []), perfil)
            if candidata and puntuacion(candidata, perfil) > puntuacion(actual, perfil):
                informe.mejoras.append(Mejora(numero, actual, candidata))

    return informe
