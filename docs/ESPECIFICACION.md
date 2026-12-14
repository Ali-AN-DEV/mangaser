# mangaser — Especificación

Versión 0.2 · 14-dic-2026

## Objetivo

Seguir series de manga **en emisión** en MangaFire. Cada capítulo nuevo se deja en la biblioteca de Komga en cuanto sale. Cuando la editorial publica el tomo, esos capítulos se sustituyen por un único CBZ del tomo, con metadatos y portada.

Todo esto sin servicios encendidos de forma permanente y sin romper la sincronización de lectura.

## Principios (no negociables)

1. **Ligero.** El proceso arranca, trabaja unos segundos y termina. En reposo consume 0 MB.
2. **Nunca modifica un archivo que ya esté en la biblioteca.** Solo crea archivos nuevos: los escribe primero como `.tmp` y luego los renombra.
3. **Nunca borra.** Lo que sobra va a `~/papelera-homelab/mangaser/<fecha>/`.
4. **Solo toca los archivos que él mismo creó**, los que figuran en su estado. Los tomos que ya tenías no se tocan.
5. **Ante la duda, avisa y no actúa.** Por ejemplo, si el reparto de un tomo no cuadra.
6. **Todo lo que cambia algo se puede ejecutar antes con `--dry-run`.**

## Tecnologías

| Pieza | Elección | Motivo |
|---|---|---|
| Lenguaje | Python 3 (el del sistema) | mangafire-dl, cbz-merge y cbz-cover ya son Python |
| Dependencia | `mangafire-dl`, que trae `requests` y `gallery-dl` | Se usa como librería, sin leer su salida de texto; gallery-dl descarga las imágenes |
| Resto | Librería estándar (`zipfile`, `xml.etree`, `tomllib`, `json`, `argparse`) | No hay que instalar nada más |
| Aislamiento | Entorno virtual (`.venv`) | No mezcla paquetes con el Python del sistema ni con pipx |
| Configuración | TOML | Se lee bien y admite comentarios |
| Estado | JSON con escritura atómica | Sobra para unas pocas series; no hace falta base de datos |
| Programación | Timer de systemd, ejecutado con el usuario `alio21` | Igual que vigila-bateria |
| Registros | journald | `journalctl -u mangaser` |
| Avisos | Webhook de Discord (novedades) y monitor Push de Uptime Kuma (salud) | Reutiliza lo que ya tienes |
| Fuera a propósito | Docker, Java, Node, servidores web, bases de datos | Para algo que se ejecuta unos segundos cada hora sobran |

## Ubicaciones

| Qué | Dónde |
|---|---|
| Código (repositorio git) | `~/proyectos/mangaser` |
| Entorno virtual | `~/proyectos/mangaser/.venv` (en `.gitignore`) |
| Configuración | `~/.config/mangaser/series.toml` |
| Secretos | `~/.config/mangaser/.env` (chmod 600, **fuera del repositorio**) |
| Estado | `~/.local/share/mangaser/estado.json` |
| Descargas temporales | `~/.local/share/mangaser/staging/` (en el mismo disco que `/mnt/media`, así que mover es instantáneo y atómico) |
| Papelera | `~/papelera-homelab/mangaser/` |
| Biblioteca | `/mnt/media/Manga/<carpeta>/` |
| Timer | `/etc/systemd/system/mangaser.{service,timer}` |

La configuración y los secretos están fuera del repositorio. Así el repositorio puede ser público sin exponer nada personal.

## Organización en Komga: una sola biblioteca

Los capítulos sueltos van en la misma carpeta que los tomos de su serie. Esa carpeta es la que indica el campo `carpeta` de la configuración y puede llevar apóstrofos, tildes o comas:

```
/mnt/media/Manga/A Witch's Life in Mongol/
  ... - Volume 01.cbz … Volume 06.cbz   ← tomos (no se tocan)
  ... - Ch. 061.cbz, Ch. 062.cbz …      ← capítulos sueltos creados por mangaser
```

- Cada capítulo lleva un ComicInfo con `Number` = número del capítulo. Así Komga lo ordena después del último tomo.
- Las series seguidas se añaden a la colección **"En emisión"** de Komga, que también aparece por OPDS.
- OPDS y KOReader sync siguen funcionando con una sola dirección, como ahora.

## Configuración (ejemplo)

```toml
[general]
biblioteca = "/mnt/media/Manga"
idiomas = ["es-la", "en"]        # preferencia si varios aparecen a la vez
coleccion_komga = "En emisión"

[[serie]]
nombre = "Jaadugar"
carpeta = "A Witch's Life in Mongol"   # nombre EXACTO de la carpeta en la biblioteca
mangafire = "https://mangafire.to/title/6wv64-a-witchs-life-in-mongol"
mangadex = "bcfe1b36-daee-40fd-9984-d9597caf9da7"
anilist = 158672
desde_capitulo = 43              # tomo 6 = caps. 36-42 (MangaDex); se ajusta tras el sondeo
```

## Ciclo de una serie

### Cada hora: capítulos nuevos

1. Se piden a MangaFire los capítulos en todos los idiomas. **Un capítulo es nuevo** si su número es mayor que el último registrado.
2. **Idioma:** si en esa comprobación hay varios disponibles, se elige el primero de `idiomas`; si solo hay uno (normalmente inglés), ese. Entre dos versiones en el mismo idioma, la oficial va antes que la no oficial. **Un capítulo ya descargado no se sustituye.**
3. Se descarga en `staging` y se le añade el ComicInfo (`Series`, `Number`, `Title`, `LanguageISO`, `Manga=YesAndRightToLeft`). Después se mueve a `/mnt/media/Manga/<carpeta>/<carpeta> - Ch. NNN.cbz`.
4. Se lanza el escaneo de la biblioteca en Komga.
5. Si hubo novedades, se envía un **resumen** a Discord. En cualquier caso se envía el latido a Kuma.

### Una vez al día: tomos nuevos (semiautomático)

Datos de la fase 1 con Jaadugar:

- MangaDex conoce bien el reparto de los tomos ya publicados.
- Su tomo más reciente puede ser una suposición: puso un "tomo 7" con 4 capítulos cuando en Japón había 6 tomos.
- En las series con licencia deja de tener capítulos nuevos (en Jaadugar se queda en el 46).

**Conclusión: MangaDex dice qué capítulos forman un tomo, pero no si ese tomo existe.**

1. Se consulta en MangaUpdates el estado en el país de origen ("N Volumes (Ongoing)"): cuántos tomos hay publicados.
2. Se consulta `GET /manga/{id}/aggregate` en MangaDex para conocer el reparto de capítulos.
3. Si MangaUpdates indica un tomo N que aún no está en la biblioteca, mangaser **solo avisa** por Discord con el reparto propuesto. Por ejemplo: *"Jaadugar: tomo 7 publicado. Capítulos 43–49 según MangaDex. Para montarlo: `mangaser tomo jaadugar 7 --caps 43-49`"*.
4. **Tú confirmas** ejecutando el comando, que:
   - si MangaFire tiene el tomo N en es-la y su número de capítulos coincide, descarga ese tomo; si no, junta los capítulos, **todos en el mismo idioma**;
   - crea `<carpeta> - Volume NN.cbz` con ComicInfo `Volume=N`;
   - mueve los capítulos de ese tomo a la papelera y lanza el escaneo de Komga. Komf pone la portada y los metadatos.
5. Ventaja: los tomos salen una o dos veces al año por serie, así que confirmarlos a mano apenas cuesta y evita tomos mal montados. Si con el tiempo siempre acierta, se podrá automatizar el paso 4.

## Fuente de capítulos intercambiable

Las webs de scanlation cierran o cambian a menudo:
- en 2026 cerraron Bato.to y TuMangaOnline;
- en diciembre de 2026, WEBTOON fue contra MangaFire y otras 137 webs.

Por eso la fuente es un **módulo con una interfaz fija**: `listar_capitulos(serie)` y `descargar(capitulo, destino)`. MangaFire (a través de mangafire-dl) es la primera implementación. Si desaparece, solo se cambia ese módulo.

## Tolerancia a bloqueos (LaLiga)

En España se bloquean IPs de Cloudflare durante los partidos de fútbol, así que la fuente puede no responder durante horas, normalmente en fines de semana.

- Antes de cada ejecución se comprueba rápidamente si la fuente responde (unos 15 s como máximo). Si no responde, se registra y **se reintenta a la hora siguiente, sin considerarlo un error**.
- El latido de Kuma solo se envía tras una ejecución correcta, y el monitor está configurado para avisar si **no llega ninguno en 24 horas**. Así los partidos no generan falsas alarmas.

## Comandos

```
mangaser add <URL>             # detecta título, idiomas e ID de MangaDex/AniList; pide confirmación
mangaser list                  # serie, último capítulo, idioma, tomos pendientes
mangaser check [--dry-run]     # comprueba sin descargar (o dice qué haría)
mangaser run [--dry-run]       # lo que ejecuta el timer
mangaser tomo <serie> <N> ...  # montaje manual de un tomo
mangaser remove <serie>        # deja de seguirla (no borra archivos)
```

## Riesgos conocidos

| Riesgo | Mitigación |
|---|---|
| MangaFire cambia su API, cierra o lo bloquea LaLiga | Fuente intercambiable, reintento cada hora y aviso de Kuma solo tras 24 horas sin una ejecución correcta |
| MangaDex no tiene datos de tomos para una serie, o su último tomo es una suposición (comprobado en la fase 1 con Jaadugar) | Los tomos son semiautomáticos: mangaser avisa y tú confirmas |
| La numeración de MangaFire y MangaDex no coincide | Comprobación de coherencia antes de montar; si falla, solo se avisa |
| Komf intenta poner portadas de tomo a los capítulos sueltos | Se comprueba en la fase 3 |
| "Marcar el tomo como leído" solo ve lo que leíste en Komga o Komic: el Kobo sincroniza con koreader-sync (puerto 3000), que Komga no conoce | Baja prioridad (fase 6) |
| Secretos en un repositorio público | `.env` y configuración fuera del repositorio, más `.gitignore` |

## Fases

| Fase | Contenido | ¿Cambia algo? |
|---|---|---|
| 0 | Preparativos: Python, venv, git, carpetas, repositorio en GitHub | No |
| 1 | Prueba de concepto: mangafire-dl como librería y `aggregate` de MangaDex con Jaadugar | No |
| 2 | v0.1: `add`, `list`, `check --dry-run` | Solo su propia configuración |
| 3 | Descarga real de capítulos, escaneo de Komga, avisos a Discord y Kuma | Sí (archivos nuevos) |
| 4 | Timer de systemd | Sí |
| 5 | Tomos: aviso (MangaUpdates + MangaDex) y comando `tomo` | Sí |
| 6 | Extras: colección "En emisión", marcar como leído | Sí |
| — | Proyecto B: taller con interfaz en el PC | Más adelante |