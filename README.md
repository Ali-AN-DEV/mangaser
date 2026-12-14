# mangaser

Sigue series de manga en emisión, descarga cada capítulo nuevo y lo organiza en tomos para Komga, al estilo Sonarr: con perfil de calidad, mejoras automáticas y tomos que crecen mientras la serie avanza.

Pensado para un homelab modesto: se ejecuta unos segundos con un timer de systemd y no deja nada en marcha.

Estado: en desarrollo (fase 2 de 6). Ver [docs/ESPECIFICACION.md](docs/ESPECIFICACION.md).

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
.venv/bin/mangaser list            # series seguidas (sin conexión)
.venv/bin/mangaser check           # qué hay nuevo o mejorable (solo lectura)
.venv/bin/python -m unittest discover -s tests   # pruebas
```
