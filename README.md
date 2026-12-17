# mangaser

Sigue series de manga en emisión, descarga cada capítulo nuevo y lo organiza en tomos para Komga, al estilo Sonarr: con perfil de calidad, mejoras automáticas y tomos que crecen mientras la serie avanza.

Pensado para un homelab modesto: se ejecuta unos segundos con un timer de systemd y no deja nada en marcha.

**Para usarlo: [docs/GUIA.md](docs/GUIA.md)** (una página). Los detalles técnicos están en [docs/ESPECIFICACION.md](docs/ESPECIFICACION.md).

## Instalación (desarrollo)

```bash
git clone https://github.com/Ali-AN-DEV/mangaser.git
cd mangaser
python3 -m venv .venv
.venv/bin/pip install -e .
mkdir -p ~/.config/mangaser
cp ejemplos/series.toml ~/.config/mangaser/series.toml   # y edítalo
```

## Uso

```bash
.venv/bin/mangaser add URL         # seguir una serie (averigua todo y pide confirmación)
.venv/bin/mangaser importar URL    # seguirla y descargarla entera ya (a ritmo prudente)
.venv/bin/mangaser reparar         # arreglar lo ya descargado (sin conexión)
.venv/bin/mangaser list            # series seguidas (sin conexión)
.venv/bin/mangaser check           # qué hay en la fuente y qué haría (solo lectura)
.venv/bin/mangaser run             # hacerlo
.venv/bin/mangaser portada X.cbz --pagina 3        # poner/cambiar la portada de un CBZ
.venv/bin/mangaser espacio         # cuánto ocupa cada serie y cuánto queda libre
.venv/bin/mangaser probar          # comprobar Komga, Discord y Kuma
.venv/bin/mangaser --config ~/.config/mangaser/pruebas.toml check   # con la configuración de pruebas
.venv/bin/python -m unittest discover -s tests   # pruebas
```
