# mangaser — Especificación

Versión 0.3 · 14-dic-2026

## Objetivo

Hacer con el manga en emisión lo que Sonarr hace con las series:

- seguir cada serie;
- descargar los capítulos nuevos en cuanto salen;
- organizarlos en **tomos** legibles de un tirón;
- **sustituir lo descargado por versiones mejores** cuando aparezcan, según un perfil de preferencias.

Todo con un proceso que se ejecuta unos segundos cada hora y no deja nada en marcha.

## Principios

1. **Ligero.** El proceso arranca, trabaja y termina. En reposo consume 0 MB.
2. **mangaser gestiona las carpetas de las series que sigue**, como Sonarr. Dentro de ellas puede crear, ampliar y sustituir archivos.
3. **Nunca borra.** Todo archivo sustituido va antes a la papelera (`~/papelera-homelab/mangaser/<fecha>/`), igual que la papelera de reciclaje de Sonarr.
4. **Copia de seguridad antes de tomar el control de una carpeta.** Al añadir una serie que ya existe, se copia entera a `~/copias/mangaser/`. El manga ocupa poco, así que cuesta muy poco.
5. **Los tomos que ya tenías se protegen.** Por defecto, los tomos existentes se *adoptan* tal cual y no se sustituyen, salvo que lo pidas para una serie (`proteger_adoptados = false`).
6. **Escritura atómica.** Todo se escribe como `.tmp` y luego se renombra, así que nunca queda un archivo a medias.
7. **Todo lo que cambia algo se puede ejecutar antes con `--dry-run`.**

## Tecnologías

| Pieza | Elección | Motivo |
|---|---|---|
| Lenguaje | Python 3 (el del sistema, 3.12) | mangafire-dl, cbz-merge y cbz-cover ya son Python |
| Dependencia | `mangafire-dl`, que trae `requests` y `gallery-dl` | Se usa como librería; gallery-dl descarga las imágenes |
| Resto | Librería estándar (`zipfile`, `xml.etree`, `tomllib`, `json`, `argparse`, `unittest`) | No hay que instalar nada más |
| Aislamiento | Entorno virtual (`.venv`) con `pip install -e .` | El comando `mangaser` usa el código del repositorio directamente |
| Configuración | TOML | Se lee bien y admite comentarios |
| Estado | JSON con escritura atómica | Sobra para unas pocas series |
| Programación | Timer de systemd, ejecutado con el usuario del servidor | Igual que vigila-bateria |
| Registros | journald | `journalctl -u mangaser` |
| Avisos | Webhook de Discord (novedades) y monitor Push de Uptime Kuma (salud) | Reutiliza lo que ya tienes |
| Fuera a propósito | Docker, Java, Node, servidores web, bases de datos | Para algo que se ejecuta unos segundos cada hora sobran |

## Ubicaciones

| Qué | Dónde |
|---|---|
| Código (repositorio git) | `~/proyectos/mangaser` |
| Entorno virtual | `~/proyectos/mangaser/.venv` (en `.gitignore`) |
| Configuración | `~/.config/mangaser/series.toml` |
| Secretos | `~/.config/mangaser/.env` (chmod 600, fuera del repositorio) |
| Estado | `~/.local/share/mangaser/estado.json` |
| Almacén de capítulos | `~/.local/share/mangaser/almacen/<serie>/` |
| Copias de seguridad | `~/copias/mangaser/<serie>-<fecha>/` |
| Papelera | `~/papelera-homelab/mangaser/<fecha>/` |
| Biblioteca | `/mnt/media/Manga/<carpeta>/` |
| Biblioteca de pruebas (fases 3–5) | `/mnt/media/MangaPruebas/`: fuera de Komga, pero visible desde Windows por Samba |

Todo está en el mismo disco (`/dev/sda2`), así que mover o renombrar es instantáneo y atómico.

## Modelo: almacén y biblioteca

La idea central viene del *arr: **lo descargado y lo que lees son cosas distintas.**

- **Almacén:** los capítulos descargados, cada uno con su ficha (idioma, oficial o no, fuente, número de páginas). Es la materia prima.
- **Biblioteca:** los tomos que lees, **construidos** a partir del almacén. Como son un resultado, se pueden reconstruir cuando haga falta.

Al mejorar un capítulo se sustituye en el almacén y se reconstruye el tomo que lo contiene. Los capítulos de los tomos ya cerrados se pueden quitar del almacén para ahorrar espacio, porque si hace falta mejorarlos se vuelven a descargar.

## Organización en la biblioteca

```
/mnt/media/Manga/A Witch's Life in Mongol/
  ... - Volume 01.cbz … Volume 06.cbz   ← tomos CERRADOS (confirmados)
  ... - Volume 07.cbz                     ← tomo EN CURSO: crece con cada capítulo nuevo
```

- **Siempre hay como mucho un tomo en curso**: el siguiente al último cerrado. Su número se sabe aunque aún no se sepa qué capítulos tendrá.
- Cada capítulo nuevo **se añade al final** del tomo en curso, y el archivo **mantiene su nombre**:
  - en el Kobo, KOReader conserva tu página aunque vuelvas a descargar el archivo;
  - con la sincronización por nombre de archivo, el progreso también se mantiene entre dispositivos (ver Riesgos).
- El ComicInfo del tomo en curso lo indica en el título, por ejemplo `Title = "Tomo 7 (en curso: caps. 43–47)"`. Así se ve en Komga.
- **Al cerrarse el tomo**, se ajusta su contenido al reparto real. Si llevaba capítulos de más, esos pasan al principio del siguiente tomo en curso. El nombre no cambia.

## Perfil de calidad (como en el *arr)

```toml
[perfil]
idiomas = ["es-la", "en"]      # orden de preferencia
oficial_primero = true         # entre dos versiones en el mismo idioma
mejorar = true                 # sustituir por versiones mejores cuando aparezcan
```

**Puntuación de cada versión de un capítulo:** primero el idioma (según su posición en la lista) y después si es oficial. Que salga primero no da puntos.

**Para descargar:** se coge **la primera versión disponible**, aunque no sea la mejor del perfil. Lo que importa es leer cuanto antes.

**Para mejorar:**
- **Tomo en curso:** cada capítulo se mejora por separado. Se permite mezclar idiomas, porque es temporal.
- **Tomo cerrado:** todo el tomo en **un solo idioma**, el mejor que tenga **todos** sus capítulos. Si aparece uno mejor y completo (por ejemplo, el tomo entero oficial o en es-la), se reconstruye.
- Los tomos **adoptados y protegidos** no se mejoran.

## Configuración (ejemplo)

```toml
[general]
biblioteca = "/mnt/media/Manga"

[perfil]
idiomas = ["es-la", "en"]
oficial_primero = true
mejorar = true

[[serie]]
nombre = "Jaadugar"
carpeta = "A Witch's Life in Mongol"   # nombre EXACTO de la carpeta
mangafire = "https://mangafire.to/title/6wv64-a-witchs-life-in-mongol"
mangadex = "bcfe1b36-daee-40fd-9984-d9597caf9da7"
mangaupdates = ""                      # se rellena con `mangaser add`
anilist = 158672
proteger_adoptados = true              # los tomos 1–6 actuales no se tocan
tomo_en_curso = 7                      # tu tomo 7 (caps. 43–46) pasa a ser el tomo en curso
tengo_hasta = 46                       # último capítulo incluido en tus tomos actuales
```

El ejemplo completo y comentado está en `ejemplos/series.toml`.

## Ciclo de una serie

### Cada hora: capítulos y mejoras

1. Se comprueba rápidamente si la fuente responde (unos 15 s como máximo). Si no responde, por ejemplo por un bloqueo de LaLiga, se reintenta a la hora siguiente sin considerarlo un error.
2. Se piden todas las versiones de cada capítulo, en todos los idiomas.
3. **Capítulos nuevos** (número mayor que el último que hay): se descargan al almacén y se añaden al final del tomo en curso.
4. **Mejoras** (si `mejorar = true`): según las reglas del perfil.
5. Komga escanea la biblioteca. Se envía un **resumen** a Discord si hubo novedades y, siempre, el latido a Kuma.

### Una vez al día: cierre de tomos (automático)

1. **MangaUpdates** dice cuántos tomos hay publicados en Japón.
2. **MangaDex** (`aggregate`) dice qué capítulos forman cada tomo.
3. El tomo en curso N se **cierra automáticamente** cuando se cumplen las dos condiciones:
   - MangaUpdates indica que el tomo N está publicado, **y**
   - MangaDex le asigna capítulos al tomo N **y** al menos uno al N+1. Esto garantiza que el tomo N está completo: la fase 1 demostró que el último tomo de MangaDex puede ser una suposición.
4. **Al cerrarlo:**
   - se reconstruye con el reparto real, con nombre y ComicInfo `Volume=N` definitivos;
   - los capítulos sobrantes pasan al tomo N+1, que queda en curso;
   - Komf pone la portada.
5. **Si no se cumplen las dos condiciones, no pasa nada malo:** el tomo sigue en curso y se puede leer igual. Cerrarlo solo ajusta dónde empieza y dónde acaba.
6. **Comando manual** por si las fuentes nunca llegan a coincidir: `mangaser tomo <serie> <N> --caps 43-49`.

## Fuente de capítulos intercambiable

Las webs de scanlation cierran o cambian a menudo:
- en 2026 cerraron Bato.to y TuMangaOnline;
- en diciembre de 2026, WEBTOON fue contra MangaFire y otras 137 webs.

Por eso la fuente es un módulo con una interfaz fija:
- `disponible()`: si responde;
- `listar_capitulos(serie)`: todas las versiones, con su idioma y su tipo;
- `descargar(version, destino)`.

MangaFire (a través de mangafire-dl) es la primera implementación.

## Comandos

```
mangaser add <URL>              # detecta título, idiomas e ID; copia de seguridad; adopta la carpeta
mangaser list                   # serie, tomo en curso, último capítulo, idiomas, mejoras pendientes
mangaser check [serie]          # qué hay nuevo o mejorable (solo lectura, nunca cambia nada)
mangaser run [--dry-run]        # lo que ejecuta el timer
mangaser tomo <serie> <N> ...   # cierre manual de un tomo
mangaser remove <serie>         # deja de seguirla (no borra archivos)
```

## Datos de la fase 1 (Jaadugar, 14-dic-2026)

- La numeración de MangaFire y la de MangaDex **coinciden exactamente**, incluido el capítulo 15.5.
- **Inglés:** capítulos 1–46 sin huecos; 28 de ellos oficiales (tomos 1–4 de la edición inglesa). **es-la:** 8–14 y 18–26, con huecos. **pt-br:** 1–17.
- MangaDex y MangaFire coinciden en un "tomo 7" de 4 capítulos (43–46). MangaFire parece copiar el reparto de MangaDex, así que no es una confirmación independiente. En Japón había 6 tomos en julio de 2026.
- Ninguna fuente tiene capítulos después del 46.

## Riesgos conocidos

| Riesgo | Mitigación |
|---|---|
| La fuente cambia, cierra o la bloquea LaLiga | Fuente intercambiable, reintento cada hora y aviso de Kuma solo tras 24 horas sin una ejecución correcta |
| Sincronización entre dispositivos al ampliar un tomo | En el Kobo, el progreso local se conserva (la carpeta `.sdr` va por ruta). Entre dispositivos, la coincidencia **binaria** cambia con cada ampliación; la coincidencia **por nombre de archivo** no. Hay que comprobar que Readest admite la coincidencia por nombre antes de cambiarla |
| Komga, al detectar que el archivo cambió, podría reiniciar el progreso de ese libro | Se comprueba en la fase 3 con la biblioteca de pruebas |
| Komf podría poner una portada que no corresponde a un tomo en curso | Se comprueba en la fase 6 |
| Cierre de un tomo con un reparto erróneo | Doble condición (MangaUpdates más el tomo N+1 en MangaDex); el tomo sigue siendo legible aunque no se cierre |
| Perder tomos curados a mano | Copia de seguridad al adoptar la carpeta, más `proteger_adoptados = true` |
| Secretos en un repositorio público | `.env` y configuración fuera del repositorio, más `.gitignore` |

## Fases

| Fase | Contenido | ¿Cambia algo? |
|---|---|---|
| 0 ✅ | Preparativos: Python, venv, git, repositorio en GitHub | No |
| 1 ✅ | Sondeo: MangaFire como librería y `aggregate` de MangaDex | No |
| 2 ✅ | Núcleo de solo lectura: `config`, `estado`, fuente MangaFire (con comprobación de bloqueo), `mangadex`, `list`, `check` | No |
| 3 | Almacén y construcción de tomos (en curso y cerrados) con ComicInfo, en la **biblioteca de pruebas** | Solo en la carpeta de pruebas |
| 4 | Perfil de calidad y mejoras | Solo en la carpeta de pruebas |
| 5 | MangaUpdates y cierre automático de tomos | Solo en la carpeta de pruebas |
| 6 | Paso a la biblioteca real: `add` con copia de seguridad, escaneo de Komga, Discord, Kuma y timer de systemd | Sí |
| — | Proyecto B: taller con interfaz en el PC | Más adelante |
