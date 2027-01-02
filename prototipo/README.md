# Prototipo: interfaz web con Tauri

Responde a una pregunta antes de rehacer la app: **¿la selección en una vista web es
tan rápida y exacta como la actual?** No sustituye a QuickSnap y puede convivir con ella.

`Ctrl+Shift+X` (o el botón) → capturar → elegir región → copiar o guardar en
`Imágenes\QuickSnap prototipo`. Desde la ventana principal, **Editar** abre la última
captura para anotarla: seleccionar y mover, flecha, rectángulo, elipse, lápiz,
resaltador, texto, pasos, pixelar y bloque sólido, con deshacer y rehacer. Los
objetos se redimensionan con sus tiradores; `C` recorta (no destructivo) y el zoom va
con `Ctrl`+rueda, `Ctrl 0` ajusta, `Ctrl 1` es tamaño real y espacio+arrastrar desplaza.

## La selección

| Acción | Resultado |
|---|---|
| Arrastrar | Región (puede cruzar monitores) |
| Clic | La ventana resaltada bajo el cursor |
| `Enter` | El monitor actual; otra vez, copiar |
| `A` | Todos los monitores |
| `R` | La última región capturada |
| `C` | Copiar el color bajo el cursor |
| Flechas | Mover el cursor o la región; con `Shift`, cambiar su tamaño; con `Ctrl`, de 10 en 10 |
| `Esc` | Soltar la región; otra vez, salir |
| Clic derecho | Salir |

## Ajustes

Atajo de captura, carpeta donde guardar, cuántas capturas conserva el historial (o
desactivarlo) y abrir al iniciar Windows, en la bandeja. Se guardan en
`%APPDATA%\com.quicksnap.prototipo\ajustes.json`. El atajo necesita Ctrl, Alt o
Windows, o ser una tecla F o Impr Pant. Con el historial desactivado la última captura
se puede editar, pero vive solo en memoria.

### Aspecto

El estilo sigue el «Liquid Glass» de iOS: es de cristal solo lo que flota (barras, menús y
avisos); tarjetas, listas y capturas son sólidas para leerse bien. En Ajustes:

- **Tema**: el de Windows, claro u oscuro. Lo que sale sobre la pantalla al capturar es
  siempre oscuro.
- **Cristal**: de casi transparente a opaco, que además quita el desenfoque.

Si en Windows quitas los efectos de transparencia o pides más contraste, el cristal sale
opaco; si quitas las animaciones, no se mueve nada.

El cristal es `src/Glass.tsx` (desenfoca y curva lo de detrás) y los colores están al
principio de `src/styles.css`. Letra: Inter (OFL 1.1). Iconos: Lucide (ISC).

## Editor

`V` mover · `A` flecha · `L` línea · `R` rectángulo · `E` elipse · `D` lápiz ·
`H` resaltador · `T` texto · `N` pasos · `P` pixelar · `B` desenfocar · `K` bloque ·
`M` borrador mágico · `I` cuentagotas · `C` recortar · `O` texto de la imagen.

El borrador rellena a partir del entorno: queda limpio sobre fondos lisos o degradados,
y se nota sobre fotos o tramas. Es un trazo más (se deshace y se borra con `V` y `Supr`);
la original del historial no cambia. Pixelar y desenfocar se pueden llegar a
reconstruir: para secretos, `K`.

## Traducción sobre la imagen

**Traducir** dibuja el texto traducido encima del original, y se puede seleccionar y
copiar. Debajo de la imagen, **Original / Traducción** cambia entre las dos versiones;
al pasar el ratón sobre un párrafo traducido (con `O` o `V`) se ve lo que decía, y
cambiar de idioma vuelve a traducir.

## Isla dinámica

Es la misma `isla.exe` de la app actual (`island/`); debe estar junto al programa. Su botón
abre la selección y su menú lleva a la ventana, a Ajustes o la oculta. Se apaga y se
enciende en Ajustes. Windows solo deja una isla abierta: si la app actual ya muestra la
suya, ciérrala primero.

## Corregir texto

Selecciona texto en cualquier programa y pulsa **Ctrl+Alt+C** (o «Corregir texto
seleccionado» en el menú de la isla). Se abre una ventana con las faltas subrayadas;
«Reemplazar» deja el texto corregido donde estaba. Desde la bandeja se abre en blanco.

**Corrección rápida (F8):** corrige en el sitio, sin ventana, la selección o la línea
desde el principio del párrafo hasta el cursor. Aplica la primera sugerencia de cada falta, así
que conviene mirar el resultado; se deshace con Ctrl+Z. La app no vigila el teclado.
F8 deja de llegar a otros programas (en Word amplía la selección): cámbialo en Ajustes.

- Revisa español e inglés **en tu equipo, sin internet y sin límites**, con el motor de
  código abierto de [LanguageTool](https://github.com/languagetool-org/languagetool)
  (LGPL 2.1; sus `.jar` van sueltos en `corrector/lib`). No incluye el parafraseo ni las
  reglas de pago de su servicio, ni subraya mientras escribes en otros programas.
- Ocupa unos 125 MB en disco y, abierto, varios cientos de MB de memoria; se cierra
  tras 5 minutos sin uso. La primera revisión tarda unos segundos.
- F8 y «Corregir todo» no tocan lo dudoso (nombres a mitad de frase, código, cambios
  muy distintos de lo escrito). `python tools/corrector_bench.py -v` mide los aciertos.
- Usa el portapapeles para copiar y pegar, y luego lo deja como estaba (también los
  archivos y el texto con formato). Si F8 no puede corregir, suena el aviso de Windows.
- Esc cierra la ventana del corrector.
- En consolas no copia nada (Ctrl+C cortaría el programa): se abre en blanco.
- En programas abiertos como administrador, Windows no deja copiar ni pegar.
- Se compila con `python corrector/empaquetar.py` (JDK 21 y Maven).

## Zoom al capturar

La **rueda** amplía hasta 16× alrededor del ratón, antes, durante o después de elegir la
región, y también al dibujar. El **botón central** arrastra la imagen, `+` y `-` hacen lo mismo que la
rueda y `0` vuelve a verlo todo. Ampliar solo cambia lo que ves: la captura sale a su tamaño
real, y así se elige con exactitud de un píxel. Las flechas mueven el ratón de píxel en píxel.

## Leer, traducir y Lens sin salir de la captura

En la misma barra, sin abrir el editor ni añadir nada al historial:

- **Leer texto** (`T`): copia el texto y lo muestra al lado. Lee letra latina, china,
  japonesa y cirílica.
- **Traducir** (`Ctrl+Z` sin dibujos): dibuja la traducción sobre la región; otra vez,
  vuelve al original. El botón de al lado (**ES**) elige el idioma y traduce; se recuerda
  para la próxima vez, también en el editor. `Esc` cancela lo que esté en marcha. Con las
  traducciones rápida y avanzada descargadas, la rápida sale al momento y la avanzada la va
  mejorando; mientras tanto ya puedes copiar, guardar o fijar lo que ves. Sin internet y sin la
  traducción avanzada solo se traduce desde inglés; lo que esté en otro alfabeto se deja como
  está y se avisa.
- **Lens** (`L`): manda la región a Google Lens en el navegador.

`Ctrl+C` copia el texto leído o traducido; sin él, la imagen.

Si en las últimas dos horas usaste el texto, la zona se va leyendo sola en cuanto la dejas
quieta, para que **Leer texto** y **Traducir** salgan antes. Se hace en tu equipo: por
adelantado no se envía nada. Si cambias la zona o la sueltas, se deja de leer.

## Anotar sin salir de la captura

Con la región elegida, la barra trae flecha, rectángulo, lápiz, resaltador, pasos y bloque
(teclas `1` a `6`), cuatro colores y deshacer (`Ctrl+Z`). `Esc` deja la herramienta; otra
vez, suelta la región y los dibujos. Copiar, guardar y fijar salen ya anotados. Lo tapado con
el bloque se graba en la imagen del historial y no se puede destapar; las demás anotaciones
quedan aparte, para cambiarlas en el editor. Con el bloque del editor y
con **Censurar** pasa lo mismo al cerrar la captura (volver o cerrar la ventana): mientras
está abierta se puede deshacer; después ya no. Si la app se cierra antes, se graba al
volver a abrirla. Pixelar, desenfocar y el borrador no se graban.

## Preferencias y registro

En Ajustes, **Después de capturar** elige entre mostrar la ventana, abrir el editor, no
abrir nada o además guardar un archivo. El editor recuerda la herramienta de dibujo, el
color y el grosor. `registro.log` (botón **Abrir carpeta**) apunta monitores, escalado,
procesador, tiempos y fallos; no el contenido de las capturas, aunque las rutas pueden
llevar tu nombre de usuario.

## Nube (opcional): Azure

Apagada por defecto. En **Ajustes → Nube** hay dos servicios, cada uno con su recurso de
Azure (créalos en la capa gratuita **F0**, que no cobra):

- **Traducir** (recurso *Translator*): clave y región. Sale solo el texto, sin lo censurado.
- **Leer la imagen** (recurso *Computer Vision*): clave y dirección
  `https://…cognitiveservices.azure.com`. Sale la imagen con las censuras puestas.

La clave se guarda cifrada con tu cuenta de Windows. QuickSnap cuenta lo enviado, lo
muestra por día y deja de enviar al llegar al tope (por defecto, el 95 % de 2.000.000 de
caracteres y 5.000 imágenes al mes); entonces usa el lector y el traductor de siempre.
**Censurar** y **Traducir sin internet** nunca envían nada a Azure.

## Fijar, temporizador, Lens y enlaces

- **Fijar** (`F` en la selección, o el botón del editor): la captura queda encima de las
  demás ventanas. Se arrastra, la rueda la escala, `Ctrl+C` la copia y `Esc` o doble clic
  la cierran.
- **En 5 s** (ventana principal o icono de la bandeja): cuenta atrás antes de capturar.
  Un clic en el número o repetir el atajo la cancela.
- **Lens**: abre tu navegador, que sube la imagen (con sus censuras) a Google. La página
  temporal con la imagen se borra al usarlo otra vez o al reiniciar la app.
- **Enlaces**: con `O`, las direcciones y correos leídos aparecen como botones. Solo se
  abren `http`, `https` y `mailto`; mira la dirección antes, la escribió la imagen.

## Historial

Las últimas capturas (100 salvo que lo cambies) quedan en la pantalla principal para volver a abrirlas, con
sus anotaciones, recorte y la traducción que estuviera a la vista (marcadas como
«editada»). Lo anotado se guarda aparte: la captura original **no se modifica**, así que
lo que taparas sigue en `%LOCALAPPDATA%\com.quicksnap.prototipo\historial`, en esta
máquina y sin censurar. Bórrala (✕ al pasar el ratón, o **Borrar todo**) si contiene algo
delicado. La miniatura muestra la original, y los pasos de deshacer no se conservan al
reiniciar.

## Texto y traducción

`O` lee el texto de la imagen para seleccionarlo encima (`Ctrl+A`, `Ctrl+C`); **Traducir**
lo escribe traducido sobre el original. Lo hace el OCR y el traductor de la app actual,
en un proceso aparte (`motor/`) que se cierra tras 5 minutos sin uso para soltar la memoria. Lo censurado no se lee ni se envía. La traducción en
línea manda el texto a Google. **Censurar** (`Ctrl+H`) tapa correos, teléfonos, tarjetas
y claves que reconozca: es una ayuda, revisa que no falte nada. En **Traductor…** se
descargan idiomas para la traducción rápida, que actúa si la línea falla, o siempre.

### Traducción rápida (sin internet)

Cada idioma ocupa unos 50 MB (se comparten con la app actual) y va y vuelve del inglés; con dos
descargados se traduce entre ellos, pasando por el inglés. Hay 22: alemán, catalán, checo, chino,
danés, español, euskera, finés, francés, gallego, húngaro, italiano, japonés, neerlandés, noruego,
polaco, portugués, rumano, ruso, sueco, turco y ucraniano. Al chino y al japonés no traduce, solo
desde ellos. El idioma de cada párrafo se averigua en tu equipo mirando toda la captura; si falta
alguno por descargar, ese párrafo se queda como está y se dice cuál es.

Son los modelos de Firefox Translations (Mozilla, MPL 2.0), que se bajan de su almacén con la
huella de cada archivo fijada en `core/models/idiomas.json`. Los hace funcionar un motor propio,
`core/marian.py`, sobre OpenVINO. Se miden con `tools/interfaz_bench.py` (2.347 textos de
programas libres traducidos por personas), `tools/translation_bench.py` y
`tools/translation_dificil.py`.

### Traducción avanzada (opcional, gratis)

En **Ajustes → Traducción en tu equipo**, o en **Traductor…** del editor, se descarga
Hy-MT3 1.8B, un modelo que traduce con más naturalidad y sin límites. Todo ocurre en tu
equipo, tengas internet o no; el texto no sale. El orden al traducir es:

1. Azure, si lo configuraste y no marcaste «siempre sin internet».
2. La avanzada, si está descargada y encendida. Si también tienes la rápida en los idiomas que
   hacen falta, va **en dos pasos**: primero se ve la rápida, entera, y cada párrafo se cambia por el
   de la avanzada en cuanto está. En **Automático** (lo normal) calcula, con la velocidad medida
   en tu equipo, cuánto tardaría: si pasa de un minuto se queda la rápida. Con otros idiomas,
   o sin la rápida, si pasa de unos 12 s usa Google en línea (salvo con «siempre sin
   internet»). Con **Siempre** no sale nada más que lo que la avanzada no pueda.
3. La de siempre: Google en línea, o la rápida sin internet. También hace lo que la
   avanzada no pueda, y se avisa.

De español a inglés usa la rápida si la tienes: acierta lo mismo y es inmediata.

| Memoria del equipo | Modelo | Descarga | Memoria al traducir |
|---|---|---|---|
| 8 GB o más | normal (Q4) | 1,4 GB | 1,6 GB |
| menos de 8 GB | ligero (Q3), algo menos preciso | 1 GB | 1,25 GB |

Mientras traduce, cada párrafo aparece sobre la imagen en cuanto está. Con `Esc` o **Cancelar**
se corta en el acto; el modelo sigue abierto y lo ya traducido no se repite. En el editor, mientras
se mejora la rápida, **Dejar así** la deja como esté.

Las dos conocen los términos de informática que al pie de la letra salen mal («push your
changes», «merge conflict», «kill the process»), solo de inglés a español y solo cuando el resto
de la frase lo indica: «push the button» sigue siendo pulsar un botón. Están en
`core/vocabulary.py` y se comprueban con `tools/vocabulario_bench.py`.

Al terminar la descarga prueba la tarjeta gráfica y el procesador, y se queda con lo más
rápido. Traduce varios párrafos a la vez, con prioridad baja para no frenar lo demás, y se
cierra con el motor tras 5 minutos sin uso. Si no hay memoria libre, usa la de siempre.
**Quitar** borra la descarga. Solo Windows de 64 bits (Intel/AMD).

Licencias: Hy-MT3, de Tencent, Apache 2.0; la versión ligera la convirtió mradermacher;
llama.cpp, MIT. Se bajan de Hugging Face y GitHub, con versión y huella fijas.

## Instalador y actualizaciones

`QuickSnap_<versión>_x64-setup.exe` instala la app con todo lo suyo (motor, corrector e
isla) en `%LOCALAPPDATA%\QuickSnap`, solo para tu usuario y sin pedir permisos de
administrador. Crea el acceso en el menú Inicio y se desinstala desde Windows; al hacerlo
puedes marcar que borre también las capturas, los ajustes y los modelos de traducción.

La app instalada pregunta a GitHub por versiones nuevas a los 30 segundos de abrirse y cada
6 horas (se apaga en **Ajustes**). Si hay una, lo dice en la ventana principal y en el menú
de la bandeja, y espera: no instala nada hasta que pulses **Actualizar**. Entonces la
descarga, comprueba la firma, se cierra, se instala y vuelve a abrirse. Una descarga que no
lleve la firma de QuickSnap se rechaza, igual que una versión vieja anunciada como nueva.

El instalador no lleva un certificado de Windows, que es de pago. La primera vez puede
salir «Windows protegió su PC»: **Más información** → **Ejecutar de todas formas**.

### Publicar una versión

Solo la primera vez, la clave que firma las actualizaciones:

1. En tu equipo, con Node instalado: `npx @tauri-apps/cli signer generate -w quicksnap.key`.
   Pide una contraseña y crea `quicksnap.key` (secreta) y `quicksnap.key.pub` (pública).
   **Guarda la secreta y la contraseña en dos sitios seguros**: sin ellas, las apps ya
   instaladas no aceptarían ninguna versión más. No la subas al repositorio.
2. En GitHub: **Settings** → **Secrets and variables** → **Actions** → **New repository
   secret**. Crea `TAURI_SIGNING_PRIVATE_KEY` con el contenido de `quicksnap.key` y
   `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` con la contraseña.
3. Pon el contenido de `quicksnap.key.pub` en `pubkey`, en `src-tauri/tauri.conf.json`.

Cada vez:

1. Sube el número en `package.json` (`npm version 0.3.0 --no-git-tag-version`) y cuenta
   los cambios en `NOVEDADES.md`. Pásalo a `main`.
2. En GitHub: **Actions** → **Instalador** → **Run workflow**, con la casilla marcada.
   Prueba la instalación y la actualización, y deja un borrador en **Releases**.
3. Revisa el borrador y pulsa **Publish release**. Desde ese momento se ofrece a todos.

`instalador/tauri.json` es lo que se empaqueta, `instalador/propio.nsh` lo que se añade al
instalador de Tauri y `instalador/probar.mjs` la prueba completa en Windows.

## Probarlo sin instalar nada

En GitHub: pestaña **Actions** → la última ejecución de **CI** en verde → **Artifacts**
→ `quicksnap-prototipo`. Descomprime **todo** y abre `quicksnap-prototipo.exe`: la carpeta
`motor` y `corrector` tienen que quedar a su lado.

El ejecutable no está firmado: Windows puede avisar («Más información» → «Ejecutar de
todas formas»). Necesita WebView2, que Windows 11 ya trae. Para salir: icono de la
bandeja → **Salir**.

## Qué comprobar

| Criterio | Cómo |
|---|---|
| Rapidez | Captura 10 veces y mira la mediana. Compárala a ojo con QuickSnap. |
| Exactitud | Selecciona pegado a un borde conocido y revisa el recorte, en cada monitor. |
| Varios monitores | Arrastra de un monitor a otro. |
| Primera vez | Fíjate en si hay parpadeo o una imagen anterior al abrir la selección. |
| Memoria | La cifra es memoria privada reservada por todos sus procesos; el Administrador de tareas muestra otra medida, normalmente menor. |

El tiempo se cuenta desde que la app recibe el atajo hasta que la selección se pinta.

## Prueba de extremo a extremo

La CI abre la app en un escritorio de Windows y la maneja con el ratón y el teclado del
sistema (`e2e/smoke.mjs`): atajo, selección, portapapeles comprobado píxel a píxel,
`Esc`, editor, copiar y guardar. Cubre un solo monitor al 100 %: varios monitores y
otros escalados hay que probarlos a mano. Usa una variante compilada con
`e2e/tauri.e2e.json`; el `.exe` que se descarga no lleva el puerto de depuración.

## Desarrollo

```bat
npm ci
npm run tauri dev
npm run tauri build -- --no-bundle
```

Pruebas: `npm test` (anotaciones) y `cargo test` en `src-tauri` (geometría y recorte).
