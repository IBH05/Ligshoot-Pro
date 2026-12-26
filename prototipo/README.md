# Prototipo: interfaz web con Tauri

Responde a una pregunta antes de rehacer la app: **¿la selección en una vista web es
tan rápida y exacta como la actual?** No sustituye a QuickSnap y puede convivir con ella.

`Ctrl+Shift+X` (o el botón) → capturar → elegir región → copiar o guardar en
`Imágenes\QuickSnap prototipo`. Desde la ventana principal, **Editar** abre la última
captura para anotarla: seleccionar y mover, flecha, rectángulo, elipse, lápiz,
resaltador, texto, pasos, pixelar y bloque sólido, con deshacer y rehacer. Los
objetos se redimensionan con sus tiradores; `C` recorta (no destructivo) y el zoom va
con `Ctrl`+rueda, `Ctrl 0` ajusta, `Ctrl 1` es tamaño real y espacio+arrastrar desplaza.

## Probarlo sin instalar nada

En GitHub: pestaña **Actions** → la última ejecución de **CI** en verde → **Artifacts**
→ `quicksnap-prototipo`. Descomprime y abre `quicksnap-prototipo.exe`.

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
