"""Análisis de una serie: qué ofrece la fuente y qué falta. SOLO LECTURA.

Es la parte común a todos los organizadores: decide qué capítulos interesan
(según `seguir`), cuáles faltan y qué versión es la mejor de cada uno.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .estado import Estado
from .modelos import Serie, Version, formato_numero, numero_normal
from .perfil import aceptable, mejor, puntuacion


@dataclass
class Falta:
    numero: float
    elegida: Version                      # la que se descargaría
    alternativas: list[Version]           # otras versiones aceptables del mismo capítulo


@dataclass
class Mejora:
    numero: float
    actual: Version
    mejor: Version


@dataclass
class Analisis:
    serie: Serie
    ultimo_fuente: float | None = None
    capitulos_por_idioma: dict[str, int] = field(default_factory=dict)
    linea_base: float | None = None       # para "nuevos": lo anterior no se descarga
    fijar_linea_base: bool = False        # primera vez: hay que guardarla en el estado
    faltan: list[Falta] = field(default_factory=list)
    ignorados_raros: list[float] = field(default_factory=list)
    sin_version_aceptable: list[float] = field(default_factory=list)
    mejoras: list[Mejora] = field(default_factory=list)
    versiones: dict[float, list[Version]] = field(default_factory=dict)   # todas, por número
    idioma_principal: str | None = None                    # un idioma para toda la serie
    cobertura: dict[str, float] = field(default_factory=dict)              # idioma -> fracción


def analizar(serie: Serie, estado: Estado, versiones: list[Version]) -> Analisis:
    a = Analisis(serie=serie)

    por_numero: dict[float, list[Version]] = defaultdict(list)
    por_idioma: dict[str, set[float]] = defaultdict(set)
    for v in versiones:
        por_idioma[v.idioma].add(v.numero)
        if numero_normal(v.numero):
            por_numero[v.numero].append(v)
        elif v.numero not in a.ignorados_raros:
            a.ignorados_raros.append(v.numero)
    a.ignorados_raros.sort()
    a.versiones = dict(por_numero)
    a.capitulos_por_idioma = {i: len(n) for i, n in sorted(por_idioma.items())}
    if por_numero:
        a.ultimo_fuente = max(por_numero)

    # Línea base: hasta dónde NO son "nuevos".
    a.linea_base = _max(serie.tengo_hasta, estado.linea_base(serie.clave))
    if serie.seguir.necesita_linea_base and a.linea_base is None and a.ultimo_fuente is not None:
        # Primera vez que se sigue con "nuevos": lo que hay hoy no es nuevo.
        a.linea_base = a.ultimo_fuente
        a.fijar_linea_base = True

    # Idioma principal: sobre los capítulos que te interesan (o toda la serie si no hay).
    def interesa(n: float) -> bool:
        return (serie.tengo_hasta is None or n > serie.tengo_hasta) and serie.seguir.interesa(n, a.linea_base)

    relevantes = [n for n in por_numero if interesa(n)] or list(por_numero)
    a.idioma_principal, a.cobertura = idioma_principal(relevantes, por_numero, serie.perfil)

    descargados = {float(n) for n in estado.capitulos(serie.clave)}
    for numero in sorted(por_numero):
        if numero in descargados:
            continue
        if serie.tengo_hasta is not None and numero <= serie.tengo_hasta:
            continue                                   # ya está en tus tomos
        if not serie.seguir.interesa(numero, a.linea_base):
            continue
        elegida = elegir(por_numero[numero], serie.perfil, a.idioma_principal)
        if elegida is None:
            a.sin_version_aceptable.append(numero)
            continue
        alternativas = [
            v for v in por_numero[numero] if v != elegida and aceptable(v, serie.perfil)
        ]
        a.faltan.append(Falta(numero, elegida, alternativas))

    # Mejoras posibles (se informan; se aplicarán en la fase 5).
    if serie.perfil.mejorar:
        for texto, ficha in estado.capitulos(serie.clave).items():
            if ficha.get("tomo") is not None:
                continue        # dentro de un tomo: se mejora el tomo entero o nada (fase 5)
            numero = float(texto)
            actual = Version(numero, ficha["idioma"], ficha["oficial"],
                             ficha.get("fuente", ""), str(ficha.get("id_fuente", "")))
            candidata = elegir(por_numero.get(numero, []), serie.perfil, a.idioma_principal)
            if candidata and rango(candidata, serie.perfil, a.idioma_principal) > \
                    rango(actual, serie.perfil, a.idioma_principal):
                a.mejoras.append(Mejora(numero, actual, candidata))

    return a


def idioma_principal(numeros: list[float], por_numero: dict[float, list[Version]], perfil
                     ) -> tuple[str | None, dict[str, float]]:
    """El primer idioma del perfil con cobertura ≥ cobertura_minima; si ninguno llega,
    el más completo (a igualdad, el preferido). Devuelve (idioma, coberturas)."""
    if not numeros:
        return None, {}
    total = len(numeros)
    cobertura = {
        idioma: sum(any(v.idioma == idioma for v in por_numero[n]) for n in numeros) / total
        for idioma in perfil.idiomas
    }
    for idioma in perfil.idiomas:
        if cobertura[idioma] >= perfil.cobertura_minima:
            return idioma, cobertura
    mejor_idioma = max(perfil.idiomas, key=lambda i: (cobertura[i], -perfil.idiomas.index(i)))
    return (mejor_idioma if cobertura[mejor_idioma] > 0 else None), cobertura


def rango(v: Version, perfil, principal: str | None) -> tuple:
    """Para comparar versiones dentro de una serie: primero, estar en el idioma
    principal; después, la puntuación del perfil."""
    return (v.idioma == principal, puntuacion(v, perfil))


def elegir(versiones: list[Version], perfil, principal: str | None) -> Version | None:
    """La versión del idioma principal si existe (oficial primero); si no, la mejor
    del perfil (para rellenar el hueco; se sustituirá cuando salga en el principal)."""
    aceptables = [v for v in versiones if aceptable(v, perfil)]
    if not aceptables:
        return None
    return max(aceptables, key=lambda v: rango(v, perfil, principal))


def _max(*valores: float | None) -> float | None:
    presentes = [v for v in valores if v is not None]
    return max(presentes) if presentes else None


def describir(v: Version) -> str:
    return f"{v.idioma} {'oficial' if v.oficial else 'no oficial'}"


__all__ = ["Analisis", "Falta", "Mejora", "analizar", "describir", "formato_numero"]
