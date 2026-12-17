"""Integraciones con el homelab: Komga (escaneo), Discord (resumen) y Uptime Kuma (latido).

Los secretos van en ~/.config/mangaser/.env (junto a series.toml), con permisos 600:

    KOMGA_API_KEY=...
    DISCORD_WEBHOOK=https://discord.com/api/webhooks/...
    KUMA_PUSH=http://localhost:3001/api/push/XXXXXXXX

Cada integración es opcional: si falta su secreto, simplemente no se usa.
Un fallo de una integración nunca hace fallar la ejecución: se informa y sigue.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests

from . import USER_AGENT

LIMITE_DISCORD = 1900          # Discord admite 2000 caracteres por mensaje


@dataclass(frozen=True)
class Secretos:
    komga_api_key: str = ""
    discord_webhook: str = ""
    kuma_push: str = ""
    aviso_permisos: str = ""   # si el .env es legible por otros usuarios


def cargar_secretos(ruta: Path) -> Secretos:
    """Lee un .env sencillo (CLAVE=valor, # comentarios). Sin dependencias."""
    if not ruta.is_file():
        return Secretos()
    valores: dict[str, str] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        valores[clave.strip()] = valor.strip().strip('"').strip("'")
    permisos = stat.S_IMODE(ruta.stat().st_mode)
    aviso = (f"{ruta} tiene permisos {oct(permisos)}: cualquiera del sistema puede leerlo. "
             f"Arréglalo con: chmod 600 {ruta}") if permisos & 0o077 else ""
    return Secretos(valores.get("KOMGA_API_KEY", ""), valores.get("DISCORD_WEBHOOK", ""),
                    valores.get("KUMA_PUSH", ""), aviso)


# -- Komga ----------------------------------------------------------------------

def komga_escanear(url: str, biblioteca_id: str, api_key: str) -> None:
    respuesta = requests.post(
        f"{url.rstrip('/')}/api/v1/libraries/{biblioteca_id}/scan",
        headers={"X-API-Key": api_key, "User-Agent": USER_AGENT}, timeout=30,
    )
    respuesta.raise_for_status()


def komga_comprobar(url: str, biblioteca_id: str, api_key: str) -> str:
    """Devuelve el nombre de la biblioteca (para `mangaser probar`)."""
    respuesta = requests.get(
        f"{url.rstrip('/')}/api/v1/libraries/{biblioteca_id}",
        headers={"X-API-Key": api_key, "User-Agent": USER_AGENT}, timeout=30,
    )
    respuesta.raise_for_status()
    return respuesta.json().get("name", "?")


# -- Discord --------------------------------------------------------------------

def discord_enviar(webhook: str, texto: str) -> None:
    """Envía el texto en uno o varios mensajes (Discord limita su longitud)."""
    trozos, actual = [], ""
    for linea in texto.splitlines():
        if len(actual) + len(linea) + 1 > LIMITE_DISCORD:
            trozos.append(actual)
            actual = ""
        actual += linea[:LIMITE_DISCORD] + "\n"
    if actual.strip():
        trozos.append(actual)
    for trozo in trozos:
        # flags 4 = SUPPRESS_EMBEDS: sin tarjetas de vista previa de los enlaces.
        respuesta = requests.post(webhook, json={"username": "mangaser", "content": trozo, "flags": 4},
                                  timeout=30)
        respuesta.raise_for_status()


POR_SERIE = 8        # líneas por serie en el resumen
FALLOS = 5           # fallos detallados en el resumen


def _sin_urls(texto: str) -> str:
    return re.sub(r"\s*(for URL:\s*)?<?https?://\S+", "", texto).strip()


def resumen(por_serie: dict[str, list[str]], fallidas: list[str], pendientes: int,
            extra: list[str] = ()) -> str:
    """Corto a propósito: es para leerlo en el móvil, no un registro."""
    lineas = ["📚 **mangaser**"]
    for serie, hechas in por_serie.items():
        lineas.append(f"**{serie}** ({len(hechas)})")
        lineas += [f"• {_sin_urls(h)}" for h in hechas[:POR_SERIE]]
        if len(hechas) > POR_SERIE:
            lineas.append(f"• … y {len(hechas) - POR_SERIE} más")
    if fallidas:
        lineas.append(f"⚠️ {len(fallidas)} fallida(s) (se reintentan solas):")
        lineas += [f"• {_sin_urls(f)[:180]}" for f in fallidas[:FALLOS]]
        if len(fallidas) > FALLOS:
            lineas.append(f"• … y {len(fallidas) - FALLOS} más")
    if pendientes:
        lineas.append(f"⏳ {pendientes} pendiente(s) para la próxima ejecución")
    lineas += list(extra)
    return "\n".join(lineas)


# -- Uptime Kuma ------------------------------------------------------------------

def kuma_latido(push: str, ok: bool, mensaje: str) -> None:
    """Monitor Push de Kuma: status=up (todo bien) o down (avisar ya).

    Sirve tanto la URL base (.../api/push/TOKEN) como la que copia Kuma con
    ?status=up&msg=OK&ping=: se descarta lo de después de '?'."""
    partes = urlsplit(push)
    base = urlunsplit((partes.scheme, partes.netloc, partes.path, "", ""))
    respuesta = requests.get(base, params={"status": "up" if ok else "down",
                                           "msg": mensaje[:200], "ping": ""}, timeout=30)
    respuesta.raise_for_status()


def ruta_secretos(ruta_config: Path) -> Path:
    return Path(os.environ.get("MANGASER_ENV", ruta_config.parent / ".env")).expanduser()
