# mangaser — Especificación

Versión 0.4 · 14-dic-2026

## Objetivo

Hacer con el manga (y más adelante con el manhwa y las novelas) lo que Sonarr hace con las series:

- seguir cada serie **según lo que te interese de ella**;
- descargar lo nuevo;
- organizarlo en la biblioteca;
- **sustituir lo descargado por versiones mejores** según un perfil.

Todo con un proceso que se ejecuta unos segundos cada hora y no deja nada en marcha.

**Diseño:** pocas piezas independientes que se combinan. Un caso nuevo debe resolverse con una línea en `series.toml` o con un módulo nuevo, sin tocar el resto.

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
| Imágenes | `Pillow` | Calidad de portadas, detectar portadas repetidas y recortar sobrecubiertas |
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

## Las cuatro decisiones de cada serie

Cada serie se describe con cuatro ejes independientes. Todos tienen valores por defecto. Y normalmente **no se escriben a mano**: `mangaser add <URL>` averigua todo y propone el bloque completo.

### Alta automática (`mangaser add <URL>`)

1. **Título** en la fuente.
2. **MangaDex** (búsqueda por título): ID, estado (en emisión, terminada…), idioma original y, en su campo `links`, los ID de **AniList** (`al`) y **MangaUpdates** (`mu`).
3. **¿Ya la tienes?** Busca una carpeta con ese título en la biblioteca, ignorando mayúsculas, tildes y signos. Si la encuentra, mira qué tomos o capítulos tiene y, con el reparto de MangaDex, deduce `tengo_hasta`. Por ejemplo, si tienes hasta el tomo 7 y MangaDex dice que acaba en el cap. 46, `tengo_hasta = 46`.
4. **Ajustes según el caso:**

| Caso | `seguir` | `organizar` |
|---|---|---|
| Ya la tienes y se sabe hasta dónde | `todo` + `tengo_hasta` (lo que falte después) | `tomos` |
| Ya la tienes pero no se sabe hasta dónde | `nuevos` (prudente) | `tomos` |
| No la tienes, en emisión | `todo` | `tomos` |
| No la tienes, terminada | `todo` | `solo_tomos` |
| Original coreano o chino | igual que arriba | `capitulos` (`tipo = "manhwa"`) |

5. Muestra el bloque, pide confirmación (o no, con `--si`) y lo **añade al final de `series.toml`** sin tocar el resto. Antes guarda una copia `.bak` y comprueba que el resultado sigue siendo una configuración válida.

### 1. `seguir`: qué capítulos interesan (como "Monitor" en Sonarr)

| Valor | Significado | Ejemplo de uso |
|---|---|---|
| `"nuevos"` (por defecto) | Solo los que salgan a partir de ahora (o desde `tengo_hasta`) | Una serie que ya tienes al día |
| `"todo"` | Todos, desde el capítulo 1 | Empezar una serie desde cero |
| `"desde:120"` | Del capítulo 120 en adelante | Seguir una serie larga por donde vas |
| `"lista:1-10,35"` | Solo esos capítulos (más los nuevos, si se añade `+nuevos`: `"lista:1-10+nuevos"`) | Capítulos concretos |
| `"pausa"` | Nada (se mantiene en la configuración) | Una serie aparcada |

### 2. `organizar`: cómo queda en la biblioteca

| Valor | Significado | Para |
|---|---|---|
| `"tomos"` (por defecto en manga) | **Capítulos sueltos** hasta que sale el tomo oficial; entonces se **envuelven en el tomo** y los sueltos van a la papelera | Manga en emisión |
| `"solo_tomos"` | No deja capítulos sueltos: solo construye o descarga **tomos ya publicados** | "Quiero los tomos, no los capítulos" |
| `"capitulos"` | Siempre capítulos sueltos, sin tomos | Manhwa o webtoon (no suelen tener tomos) |

### 3. `perfil`: qué versión es mejor (como los perfiles de calidad)

Perfiles con nombre en `[perfiles.<nombre>]`. Cada serie elige uno (por defecto, `"normal"`).

### 4. `tipo`: qué es

| Valor | Efecto |
|---|---|
| `"manga"` (por defecto) | CBZ, lectura de derecha a izquierda (`Manga=YesAndRightToLeft` en ComicInfo) |
| `"manhwa"` | CBZ, lectura de izquierda a derecha y en vertical; por defecto `organizar = "capitulos"` |
| `"novela"` (futuro) | EPUB, con otra fuente y otro constructor |

## Arquitectura: planificar y ejecutar

El corazón del programa separa **decidir** de **hacer**:

```
fuente.listar()  ──┐
estado actual    ──┼──▶  planificar()  ──▶  lista de ACCIONES  ──▶  ejecutar()
series.toml      ──┘    (función pura)      (Descargar cap. 47,      (descarga, construye,
                                             Construir tomo 7,        mueve a la papelera,
                                             Papelera caps. 43-49)    guarda el estado)
```

- **`planificar`** no toca nada: recibe datos y devuelve una lista de acciones. Es fácil de probar con datos simulados y es exactamente lo que muestra `--dry-run`.
- **`ejecutar`** solo sabe aplicar acciones sencillas, una a una, guardando el estado tras cada una. Si se corta a mitad, la siguiente ejecución continúa donde se quedó.

### Piezas intercambiables (un módulo por variante)

| Pieza | Interfaz | Implementaciones |
|---|---|---|
| **Fuentes** (`fuentes/`) | `disponible()`, `listar_versiones()`, `descargar()` | `mangafire` (hoy). Se elige sola **por el dominio de `url`** |
| **Organizadores** (`organizadores/`) | `planificar(serie, estado, disponibles, tomos_publicados) -> acciones` | `tomos`, `solo_tomos`, `capitulos` |
| **Metadatos** (`metadatos/`) | Reparto en tomos, tomos publicados, ID | `mangadex` (reparto), `mangaupdates` (tomos publicados) |
| **Constructores** (`constructores/`) | Crear el archivo final | `cbz` (hoy), `epub` (novelas, futuro) |

Para añadir una web nueva: un archivo en `fuentes/`. Para el manhwa: valores por defecto distintos según `tipo`. Para las novelas: una fuente y un constructor nuevos. **El resto no cambia.**

## Almacén y biblioteca

- **Estado** (`estado.json`): la ficha de cada capítulo descargado (idioma, oficial, fuente, archivo, páginas).
- **Almacén** (`~/.local/share/mangaser/almacen/`): solo para `solo_tomos`, que necesita los capítulos fuera de la biblioteca hasta construir el tomo. En `tomos` y `capitulos`, los propios capítulos sueltos de la biblioteca hacen de almacén.
- **Biblioteca:** lo que lees:
  - capítulos sueltos: `<carpeta> - Ch. 047.cbz`, con ComicInfo `Number=47`, que Komga ordena después del último tomo;
  - tomos: `<carpeta> - Volume 07.cbz`.

## Configuración (ejemplo)

```toml
[general]
biblioteca = "/mnt/media/Manga"

[perfiles.normal]
idiomas = ["es-la", "en"]      # orden de preferencia
oficial_primero = true
mejorar = true

[perfiles.solo_ingles]
idiomas = ["en"]

[[serie]]                       # en emisión, ya tengo hasta el 46
nombre = "Jaadugar"
carpeta = "A Witch's Life in Mongol"
url = "https://mangafire.to/title/6wv64-a-witchs-life-in-mongol"
mangadex = "bcfe1b36-daee-40fd-9984-d9597caf9da7"
tengo_hasta = 46

[[serie]]                       # en emisión, desde cero
nombre = "Ichi the Witch"
carpeta = "Ichi the Witch"
url = "https://mangafire.to/title/w5x17-ichi-the-witch"
seguir = "todo"

[[serie]]                       # terminada: solo los tomos
nombre = "Tokyo Ghoul"
carpeta = "Tokyo Ghoul"
url = "https://mangafire.to/title/511q-tokyo-ghoul"
seguir = "todo"
organizar = "solo_tomos"
```

El ejemplo completo y comentado está en `ejemplos/series.toml`.

## Ciclo de una serie (`organizar = "tomos"`)

### Cada hora

1. Se comprueba en unos segundos si la fuente responde. Si no responde (bloqueo de LaLiga, caída), se reintenta a la hora siguiente sin considerarlo un error.
2. Se listan todas las versiones de los capítulos que interesan según `seguir`.
3. **Capítulo nuevo:** se descarga la mejor versión disponible en ese momento y queda **suelto** en la biblioteca.
4. **Mejoras** (si el perfil lo permite): un capítulo suelto se sustituye en cuanto aparece una versión mejor. Un tomo se sustituye solo si aparece un idioma mejor con **todos** sus capítulos. Los tomos adoptados y protegidos no se tocan.
5. Komga escanea la biblioteca. Se envía un **resumen** a Discord si hubo novedades y, siempre, el latido a Kuma.

### Una vez al día: tomos publicados

1. **MangaUpdates** indica cuántos tomos hay publicados en Japón; **MangaDex** (`aggregate`), qué capítulos forman cada tomo.
2. El tomo N se **construye** cuando MangaUpdates lo da por publicado **y** MangaDex asigna capítulos al tomo N **y** al menos uno al N+1. La segunda condición garantiza que el reparto del tomo N está completo (en la fase 1, el último tomo de MangaDex resultó ser una suposición).
3. **Al construirlo:**
   - se juntan sus capítulos en un solo idioma (el mejor que esté completo) en `<carpeta> - Volume NN.cbz`;
   - los capítulos sueltos de ese tomo van a la papelera;
   - **portada** (va DENTRO del archivo, así que se ve en Komga, en el Kobo y en el iPad; las de Komf solo cambian la miniatura de Komga):
     1. Si la primera página del tomo **ya es** una de las portadas de MangaDex de ese tomo (se comparan las imágenes con un dHash, aunque cambie el tamaño), no se añade nada. Pasa con los tomos montados con capítulos oficiales.
     2. Si no, se añade la primera que tenga **buena calidad** (al menos 500×700 y forma vertical de tomo), en este orden: **idioma del tomo** (español: es > es-la), después **inglés** y, solo si no hay otra, **japonés**.
4. **Si las fuentes no coinciden, no se construye nada:** los capítulos siguen sueltos y se pueden leer igual.
5. **Reparto indicado por ti**, para las series que MangaDex no reparte (las licenciadas, como Fairy Tail 100YQ) o reparte mal (NANA). `check` avisa de que falta y te sugiere qué escribir:

   ```toml
   reparto = "1-9, 10-18, 19-27"     # tomos 1, 2, 3...
   reparto = "1=0-2, 2=3-4"          # solo esos tomos; el resto sigue saliendo de MangaDex
   capitulos_por_tomo = 9            # todos los tomos publicados (según MangaUpdates), de 9 en 9
   ```

   - Los extras (9.5) van en el tomo de su capítulo entero y son **opcionales**: si un extra no existe en el idioma del tomo (en Fairy Tail, el 85.5 solo está en francés), se omite. Los capítulos enteros sí son obligatorios.
   - Fuentes útiles para el reparto: la wiki de Fandom de la serie y Wikipedia. Conviene cruzarlas: en Fairy Tail 100YQ, Fandom repetía el cap. 207 en los tomos 23 y 24, y Wikipedia aclaraba que el 23 acaba en el 206.
   - Un tomo solo se monta si **todos** los capítulos enteros de su tramo existen en la fuente; si no, se queda en sueltos con un aviso.
   - Lo que pase de tus tramos sigue suelto.
   - Tus tomos se dan por confirmados: los has comprobado tú.

## Espacio

- **Espacio mínimo** (`espacio_minimo_gb`, 20 por defecto): antes de cada descarga se mira el espacio libre del disco de la biblioteca. Si no llega, no se descarga nada más; el aviso dice cuánto queda y se sigue en otra ejecución.
- **Papelera con caducidad** (`papelera_dias`, 30 por defecto): lo sustituido va a `<papelera>/<AAAA-MM-DD>/` y, en cada `run`, se vacían las carpetas de fecha con más días. Solo se tocan carpetas con nombre de fecha dentro de la papelera de mangaser. Con `0` no se vacía nunca.
- **`mangaser espacio`**: cuánto ocupa cada serie, la papelera y los temporales, y cuánto queda libre.
- **Más adelante (fase 6, con la clave de Komga):** opción para no conservar los capítulos sueltos que ya hayas leído en Komga, para series largas que solo lees una vez.

## Integración con el homelab (fase 6)

- **Secretos** en `~/.config/mangaser/.env` (permisos 600; si son más abiertos, mangaser avisa): `KOMGA_API_KEY`, `DISCORD_WEBHOOK` y `KUMA_PUSH`. Cada uno es opcional. Plantilla: `ejemplos/env.ejemplo`.
- **Komga** (`[komga]` en `series.toml`, con `url` y `biblioteca_id`): si una ejecución añade o cambia algo, se pide un escaneo de la biblioteca (`POST /api/v1/libraries/{id}/scan` con la cabecera `X-API-Key`).
- **Discord:** un **resumen** por ejecución, solo si hay novedades, fallos o falta de espacio.
- **Uptime Kuma** (monitor Push con intervalo de 24 h):

| Situación | Latido |
|---|---|
| Ejecución correcta, con o sin novedades | `up` |
| Fuente caída o bloqueada (LaLiga) | ninguno: si dura 24 h, Kuma avisa |
| Sin espacio, o la biblioteca no existe (¿disco sin montar?) | `down`: Kuma avisa en el momento |

- **`mangaser probar`**: comprueba las tres integraciones y envía un mensaje de prueba.
- **`run --silencioso`**: ejecución manual sin avisos.
- **Copia al adoptar:** cuando `add` adopta una carpeta tuya con contenido, la copia antes a `~/copias/mangaser/<carpeta>-<fecha>`, salvo que dejara el disco por debajo del mínimo.
- **Dos ritmos:** el **timer** va de `max_descargas` en `max_descargas` (20 por defecto): discreto con la fuente y suave con el portátil, de sobra para lo nuevo de cada semana. Las **importaciones** (`mangaser importar`) van sin límite, con progreso y tiempo restante. Si el timer llega mientras hay una importación en marcha, ve el cerrojo y sale sin hacer nada (código 5, que systemd no cuenta como fallo).
- **Timer de systemd** (`systemd/mangaser.{service,timer}`):
  - se ejecuta cada hora, con hasta 10 min de margen aleatorio, y al arrancar si se perdió alguna ejecución;
  - con prioridad baja de CPU y de disco, para no molestar a Jellyfin ni a Immich;
  - el código 3 (fuente caída) no cuenta como fallo del servicio.

## Fuente de capítulos intercambiable

Las webs de scanlation cierran o cambian a menudo:
- en 2026 cerraron Bato.to y TuMangaOnline;
- en diciembre de 2026, WEBTOON fue contra MangaFire y otras 137 webs.

Por eso la fuente es un módulo con una interfaz fija:
- `disponible()`: si responde;
- `listar_versiones(serie)`: todas las versiones, con su idioma y su tipo;
- `descargar(version, destino)`.

MangaFire (a través de mangafire-dl) es la primera implementación. La fuente se elige por el dominio de `url`.

## Comandos

```
mangaser add <URL> [URL...] [--si]  # alta automática (una o varias series): título, IDs (MangaDex, AniList, MangaUpdates), carpeta
                                #   existente, hasta dónde la tienes y ajustes según el estado de la serie
mangaser list                   # series con su modo (seguir/organizar/perfil) y su último capítulo (sin conexión)
mangaser check [serie]          # qué hay en la fuente y el PLAN de acciones (solo lectura)
mangaser run [serie] [--max N]  # ejecutar el plan (lo que hará el timer)
mangaser espacio                # cuánto ocupa cada serie, la papelera y el espacio libre
mangaser --config otra.toml ... # otra configuración (p. ej. la de pruebas)
# Las series se pueden nombrar por un trozo del nombre o por sus iniciales: "tokyo", "tg", "orv".
mangaser portada X.cbz --pagina N | --imagen FOTO | --mangadex ID --tomo N
          [--recortar-derecha 0.7 | --recortar-izquierda 0.7] [--vista-previa]
                                # poner o cambiar la portada de cualquier CBZ (sustituye a cbz-cover)
mangaser tomo <serie> <N> ...   # cierre manual de un tomo (pendiente)
mangaser importar <URL> [URL...] [--si]
                                # alta + plan con espacio + descarga SIN límite por hora, con progreso
                                # y tiempo restante: para series completas o primeras importaciones
mangaser remove <serie> [--si]  # deja de seguirla: quita su bloque de series.toml (con .bak); no borra archivos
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
| Komga, al detectar que el archivo cambió, podría reiniciar el progreso de ese libro | Se comprueba en la fase 3 con la biblioteca de pruebas |
| Komf podría intentar poner portadas de tomo a los capítulos sueltos | Se comprueba en la fase 6 |
| Construir un tomo con un reparto erróneo | Doble condición (MangaUpdates más el tomo N+1 en MangaDex). Un capítulo en dos tomos solo se corrige en el caso claro de frontera (Tokyo Ghoul, cap. 80); cualquier otro solapamiento (NANA) deja esos tomos sin montar y avisa. Mientras tanto, los capítulos siguen sueltos y legibles |
| Perder tomos curados a mano | Copia de seguridad al adoptar la carpeta, más `proteger_adoptados = true` |
| Secretos en un repositorio público | `.env` y configuración fuera del repositorio, más `.gitignore` |

## Fases

Cada fase deja algo que ya funciona.

| Fase | Contenido | ¿Cambia algo? |
|---|---|---|
| 0 ✅ | Preparativos: Python, venv, git, repositorio en GitHub | No |
| 1 ✅ | Sondeo: MangaFire como librería y `aggregate` de MangaDex | No |
| 2 ✅ | Núcleo de solo lectura: configuración, estado, perfil, fuente MangaFire, `list`, `check` | No |
| 3 ✅ | Configuración 0.4 (`url`, `seguir`, `organizar`, `perfiles`, `tipo`), arquitectura planificar → ejecutar, descarga de capítulos sueltos con ComicInfo, `check`, `run` y **`add`** (alta automática). Pruebas con Ichi the Witch en `/mnt/media/MangaPruebas` (`ejemplos/pruebas.toml`) | Solo en la carpeta de pruebas |
| 4 ✅ | Tomos: MangaUpdates, construcción de tomos a partir de capítulos (con portada de MangaDex dentro del archivo), `solo_tomos` y `mangaser portada`. Pruebas: Jaadugar desde cero y Tokyo Ghoul | Solo en la carpeta de pruebas |
| 5 | Mejoras (sustituir por versiones mejores) | Solo en la carpeta de pruebas |
| 6 ✅ | Paso a la biblioteca real: copia de seguridad al adoptar, escaneo de Komga, resumen en Discord, latido de Kuma, `probar` y timer de systemd | Sí |
| — | `tipo = "manhwa"`, novelas, proyecto B (interfaz en el PC) | Más adelante |
