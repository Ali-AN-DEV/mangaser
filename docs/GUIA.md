# Guía de mangaser (una página)

mangaser sigue tus mangas, los descarga y los ordena en tomos para Komga. **Casi todo es automático**: tú solo le dices qué series quieres.

Si alguna vez no te acuerdas de algo, escribe `mangaser` y te lo recuerda.

## Lo único que necesitas

| Quiero… | Comando |
|---|---|
| seguir una serie (que se vaya bajando sola) | `mangaser add URL` |
| bajarla entera **ya** | `mangaser importar URL` (dentro de tmux: va despacio a propósito) |
| ver qué series sigo | `mangaser list` |
| ver qué hay nuevo y qué haría, sin tocar nada | `mangaser check` o `mangaser check fairy` |
| dejar de seguir una serie (no borra nada) | `mangaser remove fairy` |
| arreglar lo ya descargado | `mangaser reparar` |

Las URL son las de MangaFire, por ejemplo `https://mangafire.to/title/w5x17-ichi-the-witch`. Para nombrar una serie vale un trozo del nombre o sus iniciales: `fairy`, `orv`, `ichi`.

**`add` o `importar`?** Con `add`, el timer la va bajando sola: pasa cada 3 horas y baja 10 capítulos cada vez. `importar` empieza ya y va más seguido (unos 60 capítulos por hora), así que lánzalo en tmux. En los dos casos hay un **tope de 100 capítulos al día**: una serie larga tarda unos días en completarse, a propósito.

```bash
tmux new -s importar "mangaser importar URL; read"     # salir sin pararlo: Ctrl+B y luego D
```

## Lo que hace solo

- **Idioma.** Si al menos el 80 % de la serie existe en español (de España o latino), va en español; lo que falte, normalmente lo último, se baja en inglés y **se cambia solo** cuando sale en español. Si no llega al 80 %, todo en inglés.
- **Tomos.** Mientras un tomo no ha salido, sus capítulos están sueltos. Cuando sale, se juntan en el tomo y los sueltos van a la papelera. Cada tomo va entero en un solo idioma.
- **Portadas.** Todo tomo lleva portada: la del propio capítulo si la trae; si no, la de MangaDex en español o inglés; y, si solo existe la japonesa, la japonesa. Komf puede poner por encima, en Komga, la portada oficial en inglés (ver abajo).
- **Ritmo prudente.** Siempre hay una pausa de 30 a 60 segundos entre capítulo y capítulo, y como mucho 100 capítulos al día. La lista de capítulos de cada serie se consulta cada 12 horas, y las series terminadas y completas, una vez al mes. Si MangaFire nos bloquea, mangaser para en el acto, te avisa **una vez** por Discord y no vuelve a intentarlo en 12 horas. No tienes que hacer nada.
- **Descargas comprobadas.** Si un capítulo viene roto (1 página) o es en realidad un tomo entero, se descarta y se busca otra versión.
- **Nada se borra.** Lo que se quita va a `~/papelera-homelab/mangaser` y se vacía solo a los 30 días.

## Si pasa algo

| Ves… | Qué significa | Qué haces |
|---|---|---|
| Discord: «🚫 … ha bloqueado este servidor» | MangaFire nos ha frenado | Nada. mangaser espera 12 h y sigue solo |
| Kuma «mangaser» en rojo | Bloqueo, disco lleno o lleva 24 h sin funcionar | Mira el último mensaje de Discord |
| Discord: «fallida(s) (se reintentan solas)» | Algún capítulo no bajó | Nada, salvo que se repita días seguidos |
| Una serie con el título o los tomos raros en Komga | MangaDex la confundió con otra | `mangaser check serie` y pásame la salida |
| `check` dice «MangaDex no sabe qué capítulos forman cada tomo» | Serie con licencia (pasa con Fairy Tail) | Busca «List of … chapters» en Wikipedia y añade `reparto = "1-9, 10-18, …"` a su bloque |

## Fuentes (de dónde salen los capítulos)

Hoy hay dos: **MangaFire** y **MangaDex** (su API oficial; no tiene las series con licencia). Se eligen en `~/.config/mangaser/series.toml`, sin tocar nada más:

```toml
[fuentes]
activas = ["mangafire", "mangadex"]     # las que se usan, por orden de preferencia
```

- Sin `[fuentes]`, solo se usa MangaFire (como siempre).
- En una serie, `fuentes = ["mangadex"]` hace que esa serie use solo esas (manda sobre `activas`).
- En una serie, `idioma = "en"` la deja siempre en ese idioma, pase lo que pase con la regla del 80 %.
- Quitar una fuente = sacarla de la lista. Lo ya descargado no se toca.
- Si una fuente falla, las series que la usan se dejan para luego (no se planifican con datos a medias); las demás siguen.
- Cada fuente lleva su propio ritmo, su tope de 100 capítulos al día y su control de bloqueos.

## Portadas en inglés con Komf (opcional)

Komf puede poner en Komga la portada oficial de cada tomo de editoriales en inglés (Viz, Kodansha, Yen Press…), sin tocar el archivo. Se activa en su configuración (`bookCovers`, y los proveedores de esas editoriales). Lo configuramos juntos cuando quieras: pásame tu `application.yml` **quitando antes usuarios, contraseñas y claves**.

## Para el que venga detrás

- Configuración: `~/.config/mangaser/series.toml`. Secretos (Komga, Discord, Kuma): `~/.config/mangaser/.env`, con permisos 600.
- Estado y caché: `~/.local/share/mangaser/`.
- Detalles técnicos y decisiones: [ESPECIFICACION.md](ESPECIFICACION.md).
