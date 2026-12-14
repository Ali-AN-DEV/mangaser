"""Imágenes con Pillow: calidad de una portada, comparar dos imágenes y recortar.

Comparar: "hash de diferencias" (dHash). Se reduce la imagen a 9×8 píxeles en
grises y se anota, para cada fila, si cada píxel es más claro que el siguiente:
64 bits que resumen la "forma" de la imagen. Dos imágenes iguales a distinto
tamaño o compresión dan hashes casi idénticos; dos portadas distintas, no.
"""

from __future__ import annotations

import io

from PIL import Image, UnidentifiedImageError

UMBRAL_IGUALES = 10          # bits distintos (de 64) para considerar que son la misma imagen
ANCHO_MINIMO = 500           # px
ALTO_MINIMO = 700            # px
PROPORCION = (1.2, 1.9)      # alto / ancho de una portada de tomo (≈1,42 lo normal)


def _abrir(datos: bytes) -> Image.Image:
    imagen = Image.open(io.BytesIO(datos))
    imagen.load()
    return imagen


def dhash(datos: bytes) -> int | None:
    """None si no es una imagen legible."""
    try:
        pequena = _abrir(datos).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    pixeles = pequena.tobytes()          # modo "L": un byte (0-255) por píxel
    bits = 0
    for fila in range(8):
        for col in range(8):
            izquierda = pixeles[fila * 9 + col]
            derecha = pixeles[fila * 9 + col + 1]
            bits = (bits << 1) | (izquierda > derecha)
    return bits


def misma_imagen(a: bytes, b: bytes) -> bool:
    ha, hb = dhash(a), dhash(b)
    return ha is not None and hb is not None and bin(ha ^ hb).count("1") <= UMBRAL_IGUALES


def portada_aceptable(datos: bytes) -> tuple[bool, str]:
    """¿Sirve como portada? Resolución mínima y forma vertical de tomo."""
    try:
        ancho, alto = _abrir(datos).size
    except (UnidentifiedImageError, OSError, ValueError):
        return False, "no es una imagen válida"
    if ancho < ANCHO_MINIMO or alto < ALTO_MINIMO:
        return False, f"demasiado pequeña ({ancho}×{alto})"
    proporcion = alto / ancho
    if not PROPORCION[0] <= proporcion <= PROPORCION[1]:
        return False, f"forma extraña ({ancho}×{alto}, ¿sobrecubierta entera?)"
    return True, f"{ancho}×{alto}"


def recortar(datos: bytes, proporcion: float, lado: str = "derecha") -> tuple[bytes, str]:
    """De una sobrecubierta extendida (imagen horizontal), quedarse con la portada:
    un trozo de ancho = alto × proporción pegado al lado indicado.
      - "derecha": ediciones occidentales (se leen de izquierda a derecha), como Veil.
      - "izquierda": ediciones japonesas (de derecha a izquierda).
    Si la imagen ya es vertical, se devuelve tal cual. Devuelve (bytes, extensión)."""
    if lado not in ("derecha", "izquierda"):
        raise ValueError('lado debe ser "derecha" o "izquierda"')
    imagen = _abrir(datos)
    ancho, alto = imagen.size
    formato = (imagen.format or "JPEG").upper()
    extension = ".png" if formato == "PNG" else ".jpg"
    if ancho <= alto:
        return datos, extension
    nuevo_ancho = min(ancho, round(alto * proporcion))
    caja = (ancho - nuevo_ancho, 0, ancho, alto) if lado == "derecha" else (0, 0, nuevo_ancho, alto)
    recorte = imagen.crop(caja)
    salida = io.BytesIO()
    if extension == ".png":
        recorte.save(salida, "PNG")
    else:
        recorte.convert("RGB").save(salida, "JPEG", quality=95, subsampling=0)
    return salida.getvalue(), extension
