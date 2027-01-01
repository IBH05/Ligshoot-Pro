// Sin consola en la versión final.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod cloud;
mod engine;
mod extras;
mod frame;
mod history;
mod island;
mod log;
mod platform;
mod selection;
mod settings;
mod speller;
mod updates;

use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, Instant};

use frame::Frame;
use selection::{Drag, Rect, View};
use serde::Serialize;
use settings::After;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{
    AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};

/// Si en este tiempo no se ve el overlay, algo falló: no se deja la pantalla tomada.
const WATCHDOG: Duration = Duration::from_secs(4);
const REPORTS: usize = 50;

#[derive(Default)]
struct Session {
    id: u32,
    frame: Option<Frame>,
    monitors: Vec<Rect>,
    /// Las ventanas que había al capturar, de arriba abajo.
    windows: Vec<Rect>,
    drag: Drag,
    /// Lo que se ve de cada monitor; al ampliar, una parte.
    views: Vec<View>,
    started: Option<Instant>,
    capture_ms: u64,
    visible_ms: Option<u64>,
}

impl Session {
    /// El píxel de la captura que hay bajo el ratón, y a cuánto se ve.
    fn pointed(&self, cursor: (i32, i32)) -> ((i32, i32), i32) {
        self.monitors
            .iter()
            .zip(&self.views)
            .find(|(monitor, _)| monitor.contains(cursor))
            .map_or((cursor, 1), |(monitor, view)| {
                (view.pixel(*monitor, cursor), view.zoom)
            })
    }
}

#[derive(Default)]
struct Shared {
    session: Session,
    reports: Vec<Report>,
    hotkey_error: Option<String>,
    /// La última captura cuando el historial está desactivado: solo en memoria.
    unsaved: Option<(u64, Frame)>,
    /// La última región capturada, para repetirla.
    last_rect: Option<Rect>,
}

type Config = Mutex<settings::Settings>;
/// Con esto arranca Windows: la app se queda en la bandeja sin abrir ventana.
const HIDDEN: &str = "--oculto";

type Store = Mutex<Shared>;

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct Report {
    id: u32,
    width: i32,
    height: i32,
    capture_ms: u64,
    visible_ms: Option<u64>,
    path: Option<String>,
    error: Option<String>,
    /// Su identificador en el historial.
    entry: Option<u64>,
    /// No está en disco: el historial estaba desactivado.
    temporary: bool,
    pinned: bool,
    annotated: bool,
}

#[derive(Clone, Serialize)]
struct Shot {
    id: u32,
    monitors: Vec<Rect>,
}

#[derive(Clone, Serialize)]
struct Selection {
    cursor: (i32, i32),
    rect: Option<Rect>,
    dragging: bool,
    pending: bool,
    /// Lo que elegiría un clic, mientras no haya región.
    hover: Option<Rect>,
    views: Vec<View>,
}

impl Selection {
    fn of(session: &Session, cursor: (i32, i32)) -> Selection {
        let drag = &session.drag;
        Selection {
            cursor,
            rect: drag.rect,
            dragging: drag.dragging,
            pending: drag.rect.is_some() && !drag.dragging,
            views: session.views.clone(),
            hover: match drag.rect {
                Some(_) => None,
                None => selection::hovered(&session.windows, &session.monitors, cursor),
            },
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct State {
    hotkey: String,
    hotkey_error: Option<String>,
    memory_mb: Option<u64>,
    reports: Vec<Report>,
}

fn lock(app: &AppHandle) -> MutexGuard<'_, Shared> {
    app.state::<Store>()
        .inner()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn config(app: &AppHandle) -> settings::Settings {
    app.state::<Config>()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
        .clone()
}

fn overlay(app: &AppHandle, index: usize) -> tauri::Result<WebviewWindow> {
    window(app, &format!("overlay-{index}"), "Selección")
}

/// Una ventana sin marco, encima de todo y aún oculta; si ya existe, esa.
fn window(app: &AppHandle, label: &str, title: &str) -> tauri::Result<WebviewWindow> {
    if let Some(window) = app.get_webview_window(label) {
        return Ok(window);
    }
    let mut builder = WebviewWindowBuilder::new(app, label, WebviewUrl::default());
    // WebView2 exige los mismos argumentos en todas las ventanas: los de la principal.
    if let Some(args) = app
        .config()
        .app
        .windows
        .first()
        .and_then(|window| window.additional_browser_args.as_deref())
    {
        builder = builder.additional_browser_args(args);
    }
    builder
        .title(title)
        .visible(false)
        .decorations(false)
        .shadow(false)
        .resizable(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .focused(false)
        .build()
}

fn monitors(app: &AppHandle) -> Result<Vec<Rect>, String> {
    let found = app.available_monitors().map_err(|e| e.to_string())?;
    Ok(found
        .iter()
        .map(|m| Rect {
            x: m.position().x,
            y: m.position().y,
            width: m.size().width as i32,
            height: m.size().height as i32,
        })
        .collect())
}

/// Crea (ocultos) los overlays que falten y los coloca sobre cada monitor.
fn prepare(app: &AppHandle, monitors: &[Rect]) -> tauri::Result<()> {
    for (index, m) in monitors.iter().enumerate() {
        let window = overlay(app, index)?;
        let position = PhysicalPosition::new(m.x, m.y);
        window.set_position(position)?;
        window.set_size(PhysicalSize::new(m.width as u32, m.height as u32))?;
        // Al cambiar de monitor cambia la escala: se vuelve a colocar.
        window.set_position(position)?;
    }
    Ok(())
}

fn start_capture(app: &AppHandle) -> Result<(), String> {
    let started = Instant::now();
    if extras::cancel_timer(app) {
        return Ok(()); // repetir el atajo cancela la cuenta atrás
    }
    if lock(app).session.frame.is_some() {
        close(app); // repetir el atajo cancela
        return Ok(());
    }
    if let Some(main) = app.get_webview_window("main") {
        if main.is_focused().unwrap_or(false) {
            let _ = main.hide();
            std::thread::sleep(Duration::from_millis(200));
        }
    }
    let monitors = monitors(app)?;
    let area = selection::union(&monitors).ok_or("No hay monitores")?;
    let before = Instant::now();
    let frame = platform::grab(area)?;
    let capture_ms = before.elapsed().as_millis() as u64;
    let windows = platform::windows();
    prepare(app, &monitors).map_err(|e| e.to_string())?;

    let id = {
        let mut shared = lock(app);
        let id = shared.session.id + 1;
        shared.session = Session {
            id,
            frame: Some(frame),
            views: monitors.iter().copied().map(View::whole).collect(),
            monitors: monitors.clone(),
            windows,
            started: Some(started),
            capture_ms,
            ..Default::default()
        };
        id
    };
    app.emit("shot", Shot { id, monitors })
        .map_err(|e| e.to_string())?;

    let handle = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(WATCHDOG);
        let stuck = {
            let shared = lock(&handle);
            shared.session.id == id
                && shared.session.frame.is_some()
                && shared.session.visible_ms.is_none()
        };
        if stuck {
            close(&handle);
            fail(&handle, "La pantalla de selección no llegó a abrirse");
        }
    });
    Ok(())
}

fn fail(app: &AppHandle, message: &str) {
    log::write(message);
    {
        let mut shared = lock(app);
        let id = shared.session.id;
        shared.reports.push(Report {
            id,
            width: 0,
            height: 0,
            capture_ms: 0,
            visible_ms: None,
            path: None,
            error: Some(message.to_owned()),
            entry: None,
            temporary: false,
            pinned: false,
            annotated: false,
        });
    }
    show_main(app);
}

fn close(app: &AppHandle) {
    let count = {
        let mut shared = lock(app);
        shared.session.frame = None;
        shared.session.monitors.len()
    };
    for index in 0..count {
        if let Some(window) = app.get_webview_window(&format!("overlay-{index}")) {
            let _ = window.hide();
        }
    }
    let _ = app.emit("closed", ());
}

fn show_main(app: &AppHandle) {
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.show();
        let _ = main.unminimize();
        let _ = main.set_focus();
    }
    let _ = app.emit("changed", ());
}

fn history_folder(app: &AppHandle) -> Result<std::path::PathBuf, String> {
    let data = app.path().app_local_data_dir().map_err(|e| e.to_string())?;
    Ok(data.join("historial"))
}

fn save_folder(app: &AppHandle) -> Result<std::path::PathBuf, String> {
    if let Some(folder) = config(app).save_dir {
        return Ok(folder);
    }
    let pictures = app.path().picture_dir().map_err(|e| e.to_string())?;
    Ok(pictures.join("QuickSnap prototipo"))
}

fn save(frame: &Frame, app: &AppHandle) -> Result<String, String> {
    let folder = save_folder(app)?;
    std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_millis();
    let path = folder.join(format!("captura_{stamp}.png"));
    std::fs::write(&path, frame.png()?).map_err(|e| e.to_string())?;
    Ok(path.display().to_string())
}

fn copy(frame: &Frame) -> Result<(), String> {
    let image = arboard::ImageData {
        width: frame.rect.width as usize,
        height: frame.rect.height as usize,
        bytes: frame.rgba().into(),
    };
    arboard::Clipboard::new()
        .and_then(|mut clipboard| clipboard.set_image(image))
        .map_err(|e| format!("No se pudo copiar: {e}"))
}

// Los comandos `async` corren fuera del hilo de la interfaz, que es lo que
// necesita Windows para poder crear ventanas desde ellos.
#[tauri::command]
async fn capture(app: AppHandle) {
    if let Err(error) = start_capture(&app) {
        fail(&app, &error);
    }
}

#[tauri::command]
async fn ready(app: AppHandle, id: u32, index: usize) {
    {
        let shared = lock(&app);
        if shared.session.id != id || shared.session.frame.is_none() {
            return;
        }
    }
    let Some(window) = app.get_webview_window(&format!("overlay-{index}")) else {
        return;
    };
    let _ = window.show();
    let cursor = platform::cursor();
    let under_cursor = {
        let mut shared = lock(&app);
        let session = &mut shared.session;
        let elapsed = session.started.map(|t| t.elapsed().as_millis() as u64);
        // El dato que cuenta es cuando se ve el último monitor.
        session.visible_ms = elapsed.max(session.visible_ms);
        session
            .monitors
            .get(index)
            .is_some_and(|m| m.contains(cursor))
    };
    if under_cursor {
        let _ = window.set_focus();
    }
}

#[tauri::command]
fn painted(app: AppHandle, id: u32) {
    let mut shared = lock(&app);
    let session = &mut shared.session;
    if session.id == id {
        let elapsed = session.started.map(|t| t.elapsed().as_millis() as u64);
        session.visible_ms = elapsed.max(session.visible_ms);
    }
}

#[tauri::command]
fn pointer(app: AppHandle, phase: &str) {
    let cursor = platform::cursor();
    let message = {
        let mut shared = lock(&app);
        let session = &mut shared.session;
        if session.frame.is_none() {
            return;
        }
        let (cursor, zoom) = session.pointed(cursor);
        session.drag.zoom = zoom;
        match phase {
            "down" => session.drag.down(cursor),
            "up" => {
                let clicked = selection::hovered(&session.windows, &session.monitors, cursor);
                session.drag.up(cursor, clicked);
            }
            _ => session.drag.moved(cursor),
        }
        Selection::of(session, cursor)
    };
    let _ = app.emit("selection", message);
}

/// Cambia lo que se ve de un monitor y lo cuenta a todas las ventanas.
fn look(app: &AppHandle, change: impl FnOnce(&[Rect], &mut [View])) {
    let cursor = platform::cursor();
    let message = {
        let mut shared = lock(app);
        let session = &mut shared.session;
        if session.frame.is_none() {
            return;
        }
        change(&session.monitors, &mut session.views);
        let (cursor, _) = session.pointed(cursor);
        Selection::of(session, cursor)
    };
    let _ = app.emit("selection", message);
}

/// Rueda del ratón: amplía o aleja alrededor del cursor; sin `steps`, lo deja entero.
#[tauri::command]
fn zoom(app: AppHandle, steps: Option<i32>) {
    let cursor = platform::cursor();
    look(&app, |monitors, views| {
        for (monitor, view) in monitors.iter().zip(views) {
            match steps {
                None => *view = View::whole(*monitor),
                Some(steps) if monitor.contains(cursor) => {
                    *view = view.zoomed(*monitor, cursor, steps);
                }
                _ => {}
            }
        }
    });
}

/// Mueve la imagen ampliada del monitor `index`, en píxeles de pantalla.
#[tauri::command]
fn pan(app: AppHandle, index: usize, dx: f64, dy: f64) {
    look(&app, |monitors, views| {
        if let (Some(monitor), Some(view)) = (monitors.get(index), views.get_mut(index)) {
            *view = view.panned(*monitor, (dx, dy));
        }
    });
}

/// Elegir con el teclado: `monitor`, `all`, `repeat` o `none` (soltar la región).
#[tauri::command]
fn choose(app: AppHandle, what: &str) {
    let cursor = platform::cursor();
    let message = {
        let mut shared = lock(&app);
        let last = shared.last_rect;
        let session = &mut shared.session;
        let desktop = selection::union(&session.monitors);
        let rect = match what {
            "monitor" => session
                .monitors
                .iter()
                .copied()
                .find(|m| m.contains(cursor)),
            "all" => desktop,
            "repeat" => last.zip(desktop).and_then(|(r, d)| r.intersect(d)),
            _ => None,
        };
        if session.frame.is_none() || (rect.is_none() && what != "none") {
            return;
        }
        session.drag.select(rect);
        let (cursor, _) = session.pointed(cursor);
        Selection::of(session, cursor)
    };
    let _ = app.emit("selection", message);
}

/// Flechas: sobre una región la mueven o redimensionan; sin ella, mueven el ratón.
#[tauri::command]
fn arrow(app: AppHandle, dx: i32, dy: i32, resize: bool) {
    let mut cursor = platform::cursor();
    let message = {
        let mut shared = lock(&app);
        let session = &mut shared.session;
        let Some(desktop) = selection::union(&session.monitors) else {
            return;
        };
        if session.frame.is_none() || session.drag.dragging {
            return;
        }
        match session.drag.rect {
            Some(rect) => {
                let next = selection::nudge(rect, (dx, dy), resize, desktop);
                session.drag.select(Some(next));
            }
            None => {
                // Un paso es un píxel de la captura, también ampliada.
                let (_, zoom) = session.pointed(cursor);
                cursor = (cursor.0 + dx * zoom, cursor.1 + dy * zoom);
                platform::set_cursor(cursor);
            }
        }
        let (cursor, _) = session.pointed(cursor);
        Selection::of(session, cursor)
    };
    let _ = app.emit("selection", message);
}

/// Copia el color que hay bajo el cursor y cierra.
#[tauri::command]
async fn pick_color(app: AppHandle) {
    let color = {
        let shared = lock(&app);
        let (pixel, _) = shared.session.pointed(platform::cursor());
        let frame = shared.session.frame.as_ref();
        frame.and_then(|frame| frame.color_at(pixel))
    };
    let Some(color) = color else { return };
    close(&app);
    let copied = arboard::Clipboard::new().and_then(|mut c| c.set_text(color));
    if let Err(error) = copied {
        fail(&app, &format!("No se pudo copiar el color: {error}"));
    }
}

#[tauri::command]
async fn accept(app: AppHandle, save: bool, pin: Option<bool>) {
    deliver(app, save, pin.unwrap_or(false), None);
}

/// Los píxeles de la región elegida, para dibujar sobre ellos.
#[tauri::command]
async fn region_image(app: AppHandle) -> Result<tauri::ipc::Response, String> {
    let shared = lock(&app);
    let session = &shared.session;
    session
        .frame
        .as_ref()
        .zip(session.drag.rect)
        .and_then(|(frame, rect)| frame.crop(rect))
        .map(|part| tauri::ipc::Response::new(part.rgba()))
        .ok_or_else(|| "No hay región elegida".into())
}

/// Como `accept`, con la región ya anotada y lo dibujado para el historial.
#[tauri::command]
async fn accept_drawn(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<(), String> {
    let header = |name: &str| {
        request
            .headers()
            .get(name)
            .and_then(|value| value.to_str().ok())
            .ok_or_else(|| format!("Falta el dato {name}"))
    };
    let tauri::ipc::InvokeBody::Raw(rgba) = request.body() else {
        return Err("La imagen no llegó como datos binarios".into());
    };
    // Vacíos, estos dos no llegan: sin anotaciones que guardar o sin nada tapado.
    let optional = |name: &str| match request.headers().get(name) {
        None => Ok(""),
        Some(_) => header(name),
    };
    let drawn = Drawn {
        rgba: rgba.clone(),
        edits: optional("edits")?.to_owned(),
        hide: rects(optional("hide")?).ok_or("Zonas tapadas ilegibles")?,
    };
    deliver(
        app.clone(),
        header("save")? == "true",
        header("pin")? == "true",
        Some(drawn),
    );
    Ok(())
}

struct Drawn {
    rgba: Vec<u8>,
    /// Las anotaciones que se pueden seguir cambiando; vacío si no hay.
    edits: String,
    /// Lo tapado, relativo a la región: se graba en lo que guarda el historial.
    hide: Vec<Rect>,
}

/// `x,y,ancho,alto;…`
fn rects(text: &str) -> Option<Vec<Rect>> {
    text.split(';')
        .filter(|part| !part.is_empty())
        .map(|part| {
            let mut numbers = part.split(',').map(|n| n.parse::<i32>().ok());
            let mut next = || numbers.next().flatten();
            Some(Rect {
                x: next()?,
                y: next()?,
                width: next()?,
                height: next()?,
            })
        })
        .collect()
}

fn deliver(app: AppHandle, save: bool, pin: bool, drawn: Option<Drawn>) {
    let taken = {
        let shared = lock(&app);
        let session = &shared.session;
        match (&session.frame, session.drag.rect, session.drag.dragging) {
            (Some(frame), Some(rect), false) => frame
                .crop(rect)
                .map(|part| (part, session.id, session.capture_ms, session.visible_ms)),
            _ => None,
        }
    };
    let Some((part, id, capture_ms, visible_ms)) = taken else {
        return;
    };
    // Lo que sale: la región, o la región anotada.
    let out = match &drawn {
        Some(drawn) => {
            Frame::from_rgba(part.rect.width, part.rect.height, &drawn.rgba).map(|mut f| {
                f.rect = part.rect;
                f
            })
        }
        None => Some(part.clone()),
    };
    // Si la región cambió mientras se dibujaba, no se hace nada.
    let Some(out) = out else { return };
    close(&app);
    let after = config(&app).after_capture;
    let result = if pin {
        extras::pin(&app, out.clone(), Some((out.rect.x, out.rect.y))).map(|()| None)
    } else if save {
        self::save(&out, &app).map(Some)
    } else if after == After::Save {
        copy(&out).and_then(|()| self::save(&out, &app)).map(Some)
    } else {
        copy(&out).map(|()| None)
    };
    // Lo tapado no puede quedar en el disco: se graba antes de guardar.
    let mut kept = part.clone();
    for area in drawn.iter().flat_map(|drawn| &drawn.hide) {
        kept.black_out(Rect {
            x: kept.rect.x + area.x,
            y: kept.rect.y + area.y,
            ..*area
        });
    }
    let edits = drawn
        .as_ref()
        .map(|drawn| drawn.edits.as_str())
        .filter(|edits| !edits.is_empty());
    let limit = config(&app).history_limit;
    let entry = match limit {
        0 => history::now(),
        _ => history_folder(&app).and_then(|folder| history::add(&folder, &kept, limit)),
    };
    // Las demás anotaciones van aparte, como las del editor.
    if let (Some(edits), Ok(id), 1..) = (edits, &entry, limit) {
        let written =
            history_folder(&app).and_then(|folder| history::save_edits(&folder, *id, Some(edits)));
        if let Err(error) = written {
            log::write(&format!("No se guardaron las anotaciones: {error}"));
        }
    }
    let entry_error = entry.as_ref().err().map(|e| format!("Sin historial: {e}"));
    let problem = result.as_ref().err().cloned().or(entry_error.clone());
    let opened = entry.as_ref().ok().map(|id| history::Entry {
        id: *id,
        width: part.rect.width,
        height: part.rect.height,
        edited: edits.is_some(),
        temporary: limit == 0,
    });
    log::write(&format!(
        "captura {}×{}: capturar {capture_ms} ms, selección visible {} ms",
        part.rect.width,
        part.rect.height,
        visible_ms.map_or("?".into(), |ms| ms.to_string()),
    ));
    {
        let mut shared = lock(&app);
        shared.reports.push(Report {
            id,
            width: part.rect.width,
            height: part.rect.height,
            capture_ms,
            visible_ms,
            path: result.as_ref().ok().cloned().flatten(),
            error: result.err().or(entry_error),
            entry: entry.as_ref().ok().copied(),
            temporary: limit == 0,
            pinned: pin,
            annotated: edits.is_some(),
        });
        let excess = shared.reports.len().saturating_sub(REPORTS);
        shared.reports.drain(..excess);
        shared.last_rect = Some(part.rect);
        shared.unsaved = match (limit, entry) {
            // Sin historial no hay dónde anotar aparte: se conserva ya anotada.
            (0, Ok(entry)) => Some((entry, out)),
            _ => None,
        };
    }
    // Un fallo se enseña siempre, haya lo que haya elegido.
    if let Some(error) = &problem {
        log::write(error);
        show_main(&app);
    } else if pin || matches!(after, After::Quiet | After::Save) {
        let _ = app.emit("changed", ());
    } else {
        show_main(&app);
        if let (After::Editor, Some(entry)) = (after, opened) {
            let _ = app.emit("open-capture", entry);
        }
    }
}

#[tauri::command]
async fn cancel(app: AppHandle) {
    close(&app);
}

#[tauri::command]
async fn state(app: AppHandle) -> State {
    let memory_mb = platform::memory_mb();
    let hotkey = config(&app).hotkey;
    let shared = lock(&app);
    State {
        hotkey,
        hotkey_error: shared.hotkey_error.clone(),
        memory_mb,
        reports: shared.reports.clone(),
    }
}

/// Los píxeles RGBA de una captura del historial, para el editor.
#[tauri::command]
async fn last_image(app: AppHandle, id: u64) -> Result<tauri::ipc::Response, String> {
    let unsaved = lock(&app)
        .unsaved
        .as_ref()
        .filter(|(entry, _)| *entry == id)
        .map(|(_, frame)| frame.rgba());
    let folder = history_folder(&app)?;
    unsaved
        .or_else(|| {
            let png = history::read(&folder, id, false)?;
            Some(Frame::from_png(&png)?.rgba())
        })
        .map(tauri::ipc::Response::new)
        .ok_or_else(|| "Esa captura ya no está en el historial".into())
}

#[tauri::command]
async fn history_list(app: AppHandle) -> Result<Vec<history::Entry>, String> {
    Ok(history::list(&history_folder(&app)?))
}

/// Borra una captura del historial o, sin `id`, todas.
#[tauri::command]
async fn history_delete(app: AppHandle, id: Option<u64>) -> Result<(), String> {
    let folder = history_folder(&app)?;
    match id {
        Some(id) => history::remove(&folder, id),
        None => history::clear(&folder),
    }?;
    let _ = app.emit("changed", ());
    Ok(())
}

#[tauri::command]
async fn history_edits(app: AppHandle, id: u64) -> Result<Option<String>, String> {
    Ok(history::edits(&history_folder(&app)?, id))
}

/// Guarda lo anotado sobre una captura; sin `edits`, lo quita.
#[tauri::command]
async fn history_edits_save(app: AppHandle, id: u64, edits: Option<String>) -> Result<(), String> {
    history::save_edits(&history_folder(&app)?, id, edits.as_deref())?;
    let _ = app.emit("changed", ());
    Ok(())
}

/// Al cerrar una captura en el editor: lo tapado se graba en la imagen.
#[tauri::command]
async fn history_seal(app: AppHandle, id: u64) -> Result<(), String> {
    if history::seal(&history_folder(&app)?, id)? {
        let _ = app.emit("changed", ());
    }
    Ok(())
}

#[tauri::command]
async fn history_image(app: AppHandle, id: u64) -> Result<tauri::ipc::Response, String> {
    history::translation(&history_folder(&app)?, id)
        .map(tauri::ipc::Response::new)
        .ok_or_else(|| "Falta la imagen traducida".into())
}

#[tauri::command]
async fn history_image_save(
    app: AppHandle,
    request: tauri::ipc::Request<'_>,
) -> Result<(), String> {
    let id = request
        .headers()
        .get("id")
        .and_then(|value| value.to_str().ok()?.parse().ok())
        .ok_or("Falta el identificador")?;
    let tauri::ipc::InvokeBody::Raw(png) = request.body() else {
        return Err("La imagen no llegó como datos binarios".into());
    };
    history::save_translation(&history_folder(&app)?, id, png)
}

/// Copia o guarda la imagen anotada. Los píxeles llegan sin codificar.
#[tauri::command]
async fn export(
    app: AppHandle,
    request: tauri::ipc::Request<'_>,
) -> Result<Option<String>, String> {
    let header = |name: &str| {
        request
            .headers()
            .get(name)
            .and_then(|value| value.to_str().ok())
            .ok_or_else(|| format!("Falta el dato {name}"))
    };
    let number = |name: &str| header(name)?.parse::<i32>().map_err(|e| e.to_string());
    let (width, height) = (number("width")?, number("height")?);
    let tauri::ipc::InvokeBody::Raw(rgba) = request.body() else {
        return Err("La imagen no llegó como datos binarios".into());
    };
    let frame = Frame::from_rgba(width, height, rgba).ok_or("La imagen está incompleta")?;
    if header("pin").is_ok_and(|pin| pin == "true") {
        extras::pin(&app, frame, None).map(|()| None)
    } else if header("save")? == "true" {
        self::save(&frame, &app).map(Some)
    } else {
        copy(&frame).map(|()| None)
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct SettingsView {
    hotkey: String,
    save_dir: String,
    custom_dir: bool,
    history_limit: usize,
    autostart: bool,
    island: bool,
    after_capture: settings::After,
    speller: bool,
    correct_hotkey: String,
    quick_hotkey: String,
    dictionary: Vec<String>,
    updates: bool,
}

#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase")]
struct Change {
    hotkey: Option<String>,
    history_limit: Option<usize>,
    autostart: Option<bool>,
    island: Option<bool>,
    after_capture: Option<settings::After>,
    speller: Option<bool>,
    correct_hotkey: Option<String>,
    quick_hotkey: Option<String>,
    forget_word: Option<String>,
    updates: Option<bool>,
    #[serde(default)]
    default_dir: bool,
}

fn view(app: &AppHandle) -> Result<SettingsView, String> {
    let current = config(app);
    Ok(SettingsView {
        save_dir: save_folder(app)?.display().to_string(),
        custom_dir: current.save_dir.is_some(),
        hotkey: current.hotkey,
        history_limit: current.history_limit,
        autostart: platform::starts_with_system(HIDDEN),
        island: current.island,
        after_capture: current.after_capture,
        speller: current.speller,
        correct_hotkey: current.correct_hotkey,
        quick_hotkey: current.quick_hotkey,
        dictionary: current.dictionary,
        updates: current.updates,
    })
}

/// Cambia los ajustes y los escribe; si no se pueden escribir, no cambian.
fn update(app: &AppHandle, change: impl FnOnce(&mut settings::Settings)) -> Result<(), String> {
    let path = settings_file(app)?;
    let state = app.state::<Config>();
    let mut current = state.lock().unwrap_or_else(|p| p.into_inner());
    let mut next = current.clone();
    change(&mut next);
    settings::save(&path, &next)?;
    *current = next;
    Ok(())
}

fn settings_file(app: &AppHandle) -> Result<std::path::PathBuf, String> {
    let folder = app.path().app_config_dir().map_err(|e| e.to_string())?;
    Ok(folder.join("ajustes.json"))
}

/// Cambia un atajo; si Windows no lo concede, se queda el anterior.
fn change_hotkey(
    app: &AppHandle,
    text: &str,
    old: &str,
    set: impl FnOnce(&mut settings::Settings, String),
) -> Result<(), String> {
    let wanted = settings::check_hotkey(text)?;
    let old = settings::check_hotkey(old)?;
    let keys = app.global_shortcut();
    if wanted != old || !keys.is_registered(old) {
        keys.register(wanted)
            .map_err(|_| format!("{text} ya lo usa Windows u otro programa"))?;
        if let Err(error) = update(app, |s| set(s, text.to_owned())) {
            let _ = keys.unregister(wanted);
            return Err(error);
        }
        if wanted != old {
            let _ = keys.unregister(old);
        }
    }
    Ok(())
}

/// Activa o suelta los atajos del corrector según los ajustes.
fn apply_speller(app: &AppHandle) -> Result<(), String> {
    let current = config(app);
    let keys = app.global_shortcut();
    let mut taken = Vec::new();
    // Uno ocupado no deja sin registrar el otro.
    for text in [&current.correct_hotkey, &current.quick_hotkey] {
        let key = settings::check_hotkey(text)?;
        if current.speller && !keys.is_registered(key) {
            if keys.register(key).is_err() {
                taken.push(text.as_str());
            }
        } else if !current.speller && keys.is_registered(key) {
            let _ = keys.unregister(key);
        }
    }
    if taken.is_empty() {
        Ok(())
    } else {
        Err(format!(
            "{} ya lo usa Windows u otro programa",
            taken.join(" y ")
        ))
    }
}

#[tauri::command]
async fn settings_get(app: AppHandle) -> Result<SettingsView, String> {
    view(&app)
}

#[tauri::command]
async fn settings_set(app: AppHandle, change: Change) -> Result<SettingsView, String> {
    if let Some(hotkey) = &change.hotkey {
        let old = config(&app).hotkey;
        change_hotkey(&app, hotkey, &old, |s, text| s.hotkey = text)?;
        lock(&app).hotkey_error = None;
    }
    if let Some(wanted) = change.speller {
        update(&app, |s| s.speller = wanted)?;
        apply_speller(&app)?;
    }
    if let Some(hotkey) = &change.correct_hotkey {
        let current = config(&app);
        if current.speller {
            let old = current.correct_hotkey;
            change_hotkey(&app, hotkey, &old, |s, text| s.correct_hotkey = text)?;
        } else {
            settings::check_hotkey(hotkey)?;
            update(&app, |s| s.correct_hotkey = hotkey.clone())?;
        }
    }
    if let Some(hotkey) = &change.quick_hotkey {
        let current = config(&app);
        if current.speller {
            let old = current.quick_hotkey;
            change_hotkey(&app, hotkey, &old, |s, text| s.quick_hotkey = text)?;
        } else {
            settings::check_hotkey(hotkey)?;
            update(&app, |s| s.quick_hotkey = hotkey.clone())?;
        }
    }
    if let Some(word) = &change.forget_word {
        update(&app, |s| s.dictionary.retain(|known| known != word))?;
    }
    if let Some(limit) = change.history_limit {
        update(&app, |s| s.history_limit = limit)?;
    }
    if let Some(wanted) = change.island {
        update(&app, |s| s.island = wanted)?;
        island::set_enabled(&app, wanted);
    }
    if let Some(wanted) = change.updates {
        update(&app, |s| s.updates = wanted)?;
    }
    if let Some(after) = change.after_capture {
        update(&app, |s| s.after_capture = after)?;
    }
    if change.default_dir {
        update(&app, |s| s.save_dir = None)?;
    }
    if let Some(wanted) = change.autostart {
        platform::set_start_with_system(HIDDEN, wanted)?;
    }
    let _ = app.emit("changed", ());
    view(&app)
}

/// Abre el selector de carpetas de Windows.
#[tauri::command]
async fn settings_pick_folder(app: AppHandle) -> Result<SettingsView, String> {
    let mut dialog = app.dialog().file().set_title("Dónde guardar las capturas");
    if let Some(main) = app.get_webview_window("main") {
        dialog = dialog.set_parent(&main);
    }
    if let Some(chosen) = dialog.blocking_pick_folder() {
        let folder = chosen.into_path().map_err(|e| e.to_string())?;
        update(&app, |s| s.save_dir = Some(folder))?;
    }
    view(&app)
}

/// Pasa una petición (OCR o traducción) al motor de Python.
#[tauri::command]
async fn text_engine(
    app: AppHandle,
    webview: tauri::Webview,
    request: tauri::ipc::Request<'_>,
) -> Result<tauri::ipc::Response, String> {
    let json = request
        .headers()
        .get("request")
        .and_then(|value| value.to_str().ok())
        .ok_or("Falta la petición")?;
    let mut json: serde_json::Value = serde_json::from_str(json).map_err(|e| e.to_string())?;
    cloud::attach(&app, &mut json);
    // Con el cuerpo binario, el canal de los avances viaja en una cabecera.
    let progress: Option<tauri::ipc::Channel<tauri::ipc::Response>> = request
        .headers()
        .get("progress")
        .and_then(|value| value.to_str().ok()?.parse().ok())
        .map(|id: tauri::ipc::JavaScriptChannelId| id.channel_on(webview));
    json["progress"] = progress.is_some().into();
    let tauri::ipc::InvokeBody::Raw(data) = request.body() else {
        return Err("La imagen no llegó como datos binarios".into());
    };
    let data = data.clone();
    let order = json["cmd"].as_str().unwrap_or("?").to_owned();
    tauri::async_runtime::spawn_blocking(move || {
        let answer = app
            .state::<engine::Shared>()
            .ask(json, &data, &|message| {
                if let Some(channel) = &progress {
                    let _ = channel.send(tauri::ipc::Response::new(engine::pack(&message)));
                }
            })
            .inspect_err(|error| log::write(&format!("motor ({order}): {error}")))?;
        if answer.json["ok"] != true {
            let error = answer.json["error"]
                .as_str()
                .unwrap_or("Falló el motor de texto");
            if answer.json["stopped"] != true {
                log::write(&format!("motor ({order}): {error}"));
            }
            return Err(error.to_owned());
        }
        Ok(tauri::ipc::Response::new(engine::pack(&answer)))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Corta una petición a `text_engine`, por el `id` que llevaba.
#[tauri::command]
async fn text_cancel(app: AppHandle, id: String) {
    app.state::<engine::Shared>().cancel(&id);
}

/// `shot://<id>/<monitor>` es el fondo del overlay; `shot://full/<id>` y
/// `shot://mini/<id>`, el historial.
fn serve(app: &AppHandle, path: &str) -> Option<(&'static str, Vec<u8>)> {
    // convertFileSrc codifica la barra de la ruta.
    let path = path.trim_start_matches('/').replace("%2F", "/");
    let (first, second) = path.split_once('/')?;
    if first == "pin" {
        let bmp = extras::pinned_image(app, second.parse().ok()?)?;
        return Some(("image/bmp", bmp));
    }
    if first == "full" {
        let shared = lock(app);
        if let Some((entry, frame)) = &shared.unsaved {
            if second.parse() == Ok(*entry) {
                return Some(("image/bmp", frame.bmp()));
            }
        }
    }
    if matches!(first, "full" | "mini") {
        let folder = history_folder(app).ok()?;
        let png = history::read(&folder, second.parse().ok()?, first == "mini")?;
        return Some(("image/png", png));
    }
    let shared = lock(app);
    let session = &shared.session;
    if first.parse() != Ok(session.id) {
        return None;
    }
    let monitor = *session.monitors.get(second.parse::<usize>().ok()?)?;
    let bmp = session.frame.as_ref()?.crop(monitor)?.bmp();
    Some(("image/bmp", bmp))
}

/// El equipo, al principio de cada sesión: monitores, escalado y procesador.
fn describe(app: &AppHandle) {
    let screens: Vec<String> = app
        .available_monitors()
        .unwrap_or_default()
        .iter()
        .map(|m| {
            let (size, at) = (m.size(), m.position());
            let scale = (m.scale_factor() * 100.0).round();
            format!(
                "{}×{} en {},{} al {scale} %",
                size.width, size.height, at.x, at.y
            )
        })
        .collect();
    let processor = std::env::var("PROCESSOR_IDENTIFIER").unwrap_or_default();
    log::write(&format!(
        "--- QuickSnap {} · monitores: {} · procesador: {processor}",
        env!("CARGO_PKG_VERSION"),
        screens.join("; ")
    ));
}

#[tauri::command]
fn log_error(message: String) {
    log::write(&format!("interfaz: {message}"));
}

/// Abre la carpeta donde está el registro, para poder enviarlo.
#[tauri::command]
async fn open_log(app: AppHandle) -> Result<(), String> {
    let folder = app.path().app_local_data_dir().map_err(|e| e.to_string())?;
    extras::launch(&folder.display().to_string())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            show_main(app)
        }))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        let app = app.clone();
                        let current = config(&app);
                        let is = |text: &str| {
                            settings::check_hotkey(text).is_ok_and(|key| key == *shortcut)
                        };
                        let correct = is(&current.correct_hotkey);
                        let quick = is(&current.quick_hotkey);
                        // La ventana de delante, antes de que nada cambie.
                        let front = platform::foreground_window();
                        if correct || quick {
                            // Ya mismo, con el atajo aún pulsado.
                            platform::mask_menu_key();
                        }
                        std::thread::spawn(move || {
                            if quick {
                                speller::quick(&app, front);
                            } else if correct {
                                speller::open(&app, Some(front));
                            } else if let Err(error) = start_capture(&app) {
                                fail(&app, &error);
                            }
                        });
                    }
                })
                .build(),
        )
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Store::default())
        .manage(engine::Shared::default())
        .manage(extras::Shared::default())
        .manage(speller::Shared::default())
        .manage(island::Shared::default())
        .manage(updates::Shared::default())
        .register_uri_scheme_protocol("shot", |context, request| {
            let response = tauri::http::Response::builder().header("Cache-Control", "no-store");
            match serve(context.app_handle(), request.uri().path()) {
                Some((mime, body)) => response.header("Content-Type", mime).body(body),
                None => response.status(404).body(Vec::new()),
            }
            .expect("respuesta válida")
        })
        .invoke_handler(tauri::generate_handler![
            capture,
            ready,
            painted,
            pointer,
            zoom,
            pan,
            choose,
            arrow,
            pick_color,
            accept,
            accept_drawn,
            region_image,
            cancel,
            state,
            last_image,
            history_list,
            history_delete,
            settings_get,
            settings_set,
            settings_pick_folder,
            history_edits,
            history_edits_save,
            history_seal,
            history_image,
            history_image_save,
            export,
            text_engine,
            text_cancel,
            cloud::cloud_get,
            cloud::cloud_set,
            cloud::cloud_reset_usage,
            log_error,
            open_log,
            extras::pin_ready,
            extras::pin_drag,
            extras::pin_zoom,
            extras::pin_copy,
            extras::pin_close,
            extras::capture_later,
            extras::countdown_left,
            extras::countdown_cancel,
            speller::speller_selection,
            speller::speller_check,
            speller::speller_replace,
            speller::speller_copy,
            speller::speller_close,
            speller::speller_learn,
            extras::open_link,
            extras::lens,
            updates::update_status,
            updates::update_check,
            updates::update_install
        ])
        .setup(|app| {
            let handle = app.handle();
            if let Ok(folder) = handle.path().app_local_data_dir() {
                log::init(&folder);
            }
            describe(handle);
            let loaded = settings::load(&settings_file(handle)?);
            let hotkey = loaded.hotkey.clone();
            let with_island = loaded.island;
            app.manage(Config::new(loaded));
            let registered = settings::check_hotkey(&hotkey).and_then(|key| {
                handle
                    .global_shortcut()
                    .register(key)
                    .map_err(|e| e.to_string())
            });
            if let Err(error) = registered {
                log::write(&format!("El atajo {hotkey} no se registró: {error}"));
                lock(handle).hotkey_error = Some(format!(
                    "El atajo {hotkey} está ocupado; cámbialo en Ajustes. ({error})"
                ));
            }
            if let Err(error) = apply_speller(handle) {
                log::write(&format!("corrector: {error}"));
            }
            extras::clean_lens(handle);
            if let Ok(folder) = history_folder(handle) {
                history::seal_all(&folder);
            }
            island::listen(handle.clone());
            island::set_enabled(handle, with_island);
            // Instalada en otra carpeta, el arranque con Windows apuntaría a la de antes.
            if updates::installed() && platform::starts_with_system(HIDDEN) {
                if let Err(error) = platform::set_start_with_system(HIDDEN, true) {
                    log::write(&error);
                }
            }
            // Recién actualizada se enseña: se pidió desde su ventana.
            let updated = updates::note_version(handle);
            if updated || !std::env::args().any(|arg| arg == HIDDEN) {
                show_main(handle);
            }
            let open = MenuItem::with_id(app, "open", "Abrir", true, None::<&str>)?;
            let later = MenuItem::with_id(app, "later", "Capturar en 5 s", true, None::<&str>)?;
            let fix = MenuItem::with_id(app, "fix", "Corregir texto", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Salir", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&open, &later, &fix, &quit])?;
            let mut tray = TrayIconBuilder::new()
                .tooltip("QuickSnap")
                .menu(&menu)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "open" | "update" => show_main(app),
                    "later" => extras::start_timer(app),
                    "fix" => {
                        let app = app.clone();
                        std::thread::spawn(move || speller::open(&app, None));
                    }
                    "quit" => app.exit(0),
                    _ => {}
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(app)?;
            app.manage(updates::Tray(menu));
            updates::watch(handle.clone());
            // Los overlays se crean ya, ocultos: abrirlos luego es inmediato.
            prepare(handle, &monitors(handle)?)?;
            let app = handle.clone();
            std::thread::spawn(move || {
                let limit = engine::idle_limit();
                loop {
                    std::thread::sleep(std::time::Duration::from_secs(5));
                    app.state::<engine::Shared>().close_if_idle(limit);
                    app.state::<speller::Shared>().close_if_idle(limit);
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            // Cerrar la ventana principal la deja en la bandeja.
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label().starts_with("pin-") {
                    extras::unpin(window.app_handle(), window.label());
                    return;
                }
                api.prevent_close();
                let _ = window.hide();
                if window.label() == speller::LABEL {
                    return;
                }
                if window.label() != "main" {
                    close(window.app_handle());
                } else {
                    // Se cierra también la captura que estuviera en el editor.
                    let _ = window.app_handle().emit("main-hidden", ());
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("no se pudo iniciar QuickSnap");
}
