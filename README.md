# QuickSnap 2.0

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

Argumentos: `--capture` (capturar ya), `--tray` (arrancar oculto) o rutas de imágenes.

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

En **Ajustes** puedes cambiar el atajo, el temporizador, la carpeta, el tema,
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
- La traducción envía el texto a Google Translate. Nada más sale del equipo
  salvo que pulses un enlace o una búsqueda.

## OCR y análisis

- **Texto** usa el OCR integrado de Windows. Para más idiomas, añádelos en
  *Configuración → Hora e idioma*. Puede omitir alguna línea: revisa el resultado.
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

`PLAN.md` describe las fases de la 2.0. `ANALISIS.md`, `new-modules.md` y
`plan-implementacion.md` son notas de la versión 1.0.

## Licencia

MIT.
