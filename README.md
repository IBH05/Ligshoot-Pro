# QuickSnap 2.8

Capturas de pantalla para Windows 10/11: captura, anota, censura, lee el texto y comparte.

## Empezar

Doble clic en `run.bat` (la primera vez crea el entorno e instala lo necesario).
La app queda en la bandeja del sistema; pulsa **Impr Pant** desde cualquier programa.

A mano:

```bat
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py
```

Argumentos: `--capture` (capturar ya), `--repeat` (repetir la última región), `--tray` (arrancar oculto) o rutas de imágenes.

## Capturar

| Acción en el overlay | Resultado |
|---|---|
| Arrastrar | Región (puede cruzar monitores) |
| Clic | La ventana bajo el cursor |
| `Enter` | El monitor actual |
| `A` | Todos los monitores |
| `C` | Copiar el color bajo el cursor |
| Flechas | Mover el cursor píxel a píxel |
| `Esc` / clic derecho | Cancelar |

Tras elegir la región puedes ajustarla y trabajar **sin salir de la captura**:

- **Anotar** con la barra lateral: flecha `A`, línea `L`, rectángulo `R`, elipse
  `E`, lápiz `D`, resaltador `H`, texto `T`, pasos `N`, pixelar `P`, bloque `K`
  y mover objetos `V`. La rueda cambia el grosor. `Ctrl+Z` deshace.
- **Copiar** (`Ctrl+C`), **Guardar** (`Ctrl+S`), **Fijar** (`F`) o **Editar** (`Ctrl+E`).
- **Traducir** (`Ctrl+Shift+T`): escribe la traducción sobre el texto original;
  repite para volver. El idioma se elige en el panel de **Texto** (`Ctrl+T`).
- **Censurar** (`Ctrl+H`): tapa correos, teléfonos, tarjetas, IBAN, DNI y claves
  que reconozca. Es una ayuda: revisa que no falte nada.
- **Lens** (`Ctrl+L`): abre Google Lens en tu navegador con la imagen.

`Enter` aplica la acción de Ajustes; si has anotado y la acción era abrir el
editor, copia directamente. `Esc` retrocede un paso cada vez.
Anotar en el sitio requiere que la región quepa en un solo monitor.

La cuenta atrás del temporizador se cancela con un clic o repitiendo el atajo.

**El texto se selecciona sobre la propia imagen.** Al marcar una región,
QuickSnap lee su texto por adelantado: en cuanto aparece resaltado, arrastra
sobre él sin pulsar nada (para mover la región, arrastra donde no haya texto).
Se desactiva en Ajustes. También: `Ctrl+T` (Leer texto) o
traducir activan el modo: arrastra sobre las letras, doble clic para la palabra,
otro para la línea, `Ctrl+A` todo y `Ctrl+C` copia. La barra junto a la
selección permite buscar, cambiar de idioma o volver al original.

Si lo seleccionado es un enlace o un correo, la barra ofrece abrirlo.

**Isla dinámica.** Arriba en el centro: hora, batería, música, temporizadores y
un botón para capturar. La abre y la cierra QuickSnap (un solo icono en la
bandeja) y se desactiva en Ajustes. Está en `island/` (Rust); `build.py` la
compila y la incluye si Rust está instalado.

Mientras se traduce o censura no se puede copiar ni guardar, para que no salga
nada a medias; `Esc` cancela. En el editor valen los mismos atajos
(`Ctrl+Shift+T`, `Ctrl+H`, `Ctrl+L`). El idioma de traducción está en Ajustes.

En **Ajustes** puedes grabar un atajo para cada tipo de captura y cambiar el temporizador, la carpeta, el tema,
el arranque con Windows y qué ocurre tras capturar.

> Si al pulsar Impr Pant se abre la Herramienta Recortes, desactívalo en
> *Configuración de Windows → Accesibilidad → Teclado*.

## Editor

Las anotaciones son objetos: se seleccionan, mueven, redimensionan y recolorean.

| Tecla | Herramienta | Tecla | Herramienta |
|---|---|---|---|
| `V` | Seleccionar | `P` | Pixelar |
| `A` | Flecha | `B` | Desenfocar |
| `L` | Línea | `K` | Bloque sólido |
| `R` | Rectángulo | `M` | Borrador mágico |
| `E` | Elipse | `C` | Recortar (`Enter` aplica) |
| `D` | Lápiz | `I` | Cuentagotas |
| `H` | Resaltador | `O` | Texto de una zona |
| `T` | Texto | `N` | Pasos numerados |

`Ctrl+Z`/`Ctrl+Y` deshacer y rehacer · `Ctrl+C` copiar · `Ctrl+S` guardar ·
`Ctrl+Shift+S` guardar como (PNG, JPG, WebP, PDF) · `Ctrl+D` duplicar ·
`Supr` borrar · `Ctrl+rueda` zoom · `Espacio`+arrastrar desplazar ·
`Mayús` al dibujar fuerza proporciones.

Guardar crea una copia `_editada`; **la captura original no se sobrescribe**.

### Sobre los datos sensibles

- Para secretos usa el **bloque sólido** (`K`): es la única opción irreversible con seguridad.
- La captura original, sin censurar, sigue en la carpeta de capturas. Bórrala
  desde la Biblioteca si contiene datos que no quieres conservar.
- El OCR y el análisis ven las censuras aplicadas, no lo que hay debajo.
- La traducción en línea envía el texto a Google; **Lens envía la imagen**.
  Nada más sale del equipo salvo que pulses un enlace o una búsqueda.

## OCR, traducción y análisis

- **OCR preciso** (predeterminado): PP-OCRv6 con OpenVINO, local (latinos, chino y japonés; los
  modelos vienen incluidos). Para otros alfabetos, elige un idioma en Ajustes (usa el de Windows).
- **Traducción**: servicio no oficial de Google. En Ajustes puedes descargar idiomas para
  traducir en tu equipo (unos 50 MB cada uno, 22 idiomas), que actúan si la línea falla, o
  siempre. Son los modelos de Firefox Translations, de Mozilla (MPL 2.0), sobre un motor
  propio (`core/marian.py`). Del francés al español hacen falta los dos idiomas: todo pasa
  por el inglés.
- **Lens**: no tiene API oficial; puede dejar de funcionar si Google lo cambia.
- **Analizar** lee códigos QR. Para reconocer objetos:
  `pip install -r requirements-vision.txt` (descarga grande).
- **Quitar fondo**: `pip install -r requirements-background.txt`.

## Desarrollo

```bat
.venv\Scripts\python -m unittest discover -s tests -v
.venv\Scripts\pip install pyinstaller
.venv\Scripts\python build.py
```

`build.py` genera `dist\QuickSnap\QuickSnap.exe` y lo autocomprueba. Los
opcionales de IA no se incluyen en el ejecutable.

```
main.py          Controlador: bandeja, atajo, captura y ventanas
core/            Lógica sin interfaz: captura, imagen, OCR, traducción, ajustes
ui/              Overlay, lienzo, anotaciones, editor, biblioteca, ajustes, temas
utils/           Win32, registro e instancia única
tests/           Pruebas de lógica e interfaz
```

Registro de errores: `%APPDATA%\QuickSnap\quicksnap.log`.

GitHub Actions ejecuta en Windows las pruebas de Python y de la isla en cada
`push` y pull request (`.github/workflows/ci.yml`).

`PLAN.md` describe las fases de la 2.0.

## Licencia

MIT.
