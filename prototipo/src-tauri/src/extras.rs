//! Lo que rodea a una captura: fijarla encima, el temporizador, Google Lens y
//! abrir los enlaces leídos en ella.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, SystemTime};

use base64::Engine;
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewWindow};

use crate::frame::Frame;

/// Segundos de espera del temporizador, como en la app actual.
const DELAY: u32 = 5;
const TIMER_SIZE: u32 = 120;

#[derive(Default)]
pub struct Extras {
    pins: HashMap<u32, Pin>,
    last_pin: u32,
    /// Segundos que faltan; `None` sin cuenta atrás.
    left: Option<u32>,
    /// Cambia al empezar o cancelar: la cuenta anterior se abandona.
    round: u32,
}

struct Pin {
    frame: Frame,
    scale: f64,
}

pub type Shared = Mutex<Extras>;

fn lock(app: &AppHandle) -> MutexGuard<'_, Extras> {
    app.state::<Shared>()
        .inner()
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

// -- captura fijada ----------------------------------------------------------

fn pin_label(id: u32) -> String {
    format!("pin-{id}")
}

fn pin_id(window: &WebviewWindow) -> Option<u32> {
    window.label().strip_prefix("pin-")?.parse().ok()
}

fn size(frame: &Frame, scale: f64) -> PhysicalSize<u32> {
    let side = |pixels: i32| (f64::from(pixels) * scale).round().max(24.0) as u32;
    PhysicalSize::new(side(frame.rect.width), side(frame.rect.height))
}

/// Deja la imagen flotando sobre las demás ventanas, en `at` o centrada.
pub fn pin(app: &AppHandle, frame: Frame, at: Option<(i32, i32)>) -> Result<(), String> {
    let text = |e: tauri::Error| e.to_string();
    let screen = app
        .primary_monitor()
        .map_err(text)?
        .ok_or("No hay monitor")?;
    // Una captura enorme no puede taparlo todo.
    let scale = (f64::from(screen.size().width) * 0.6 / f64::from(frame.rect.width))
        .min(f64::from(screen.size().height) * 0.6 / f64::from(frame.rect.height))
        .min(1.0);
    let scale = if at.is_some() { 1.0 } else { scale };
    let wanted = size(&frame, scale);
    let (x, y) = at.unwrap_or_else(|| {
        (
            screen.position().x + (screen.size().width as i32 - wanted.width as i32) / 2,
            screen.position().y + (screen.size().height as i32 - wanted.height as i32) / 2,
        )
    });
    let id = {
        let mut extras = lock(app);
        extras.last_pin += 1;
        let id = extras.last_pin;
        extras.pins.insert(id, Pin { frame, scale });
        id
    };
    let window = crate::window(app, &pin_label(id), "Captura fijada").map_err(text)?;
    let position = PhysicalPosition::new(x, y);
    window.set_position(position).map_err(text)?;
    window.set_size(wanted).map_err(text)?;
    window.set_position(position).map_err(text)
}

pub fn pinned_image(app: &AppHandle, id: u32) -> Option<Vec<u8>> {
    lock(app).pins.get(&id).map(|pin| pin.frame.bmp())
}

pub fn unpin(app: &AppHandle, label: &str) {
    if let Some(id) = label.strip_prefix("pin-").and_then(|id| id.parse().ok()) {
        lock(app).pins.remove(&id);
    }
}

/// La ventana sigue oculta hasta que la imagen está lista.
#[tauri::command]
pub async fn pin_ready(window: WebviewWindow) {
    let _ = window.show();
    let _ = window.set_focus();
}

#[tauri::command]
pub async fn pin_drag(window: WebviewWindow) {
    let _ = window.start_dragging();
}

#[tauri::command]
pub async fn pin_zoom(app: AppHandle, window: WebviewWindow, up: bool) {
    let Some(id) = pin_id(&window) else { return };
    let wanted = lock(&app).pins.get_mut(&id).map(|pin| {
        pin.scale = (pin.scale * if up { 1.1 } else { 1.0 / 1.1 }).clamp(0.1, 4.0);
        size(&pin.frame, pin.scale)
    });
    if let Some(wanted) = wanted {
        let _ = window.set_size(wanted);
    }
}

#[tauri::command]
pub async fn pin_copy(app: AppHandle, window: WebviewWindow) -> Result<(), String> {
    let id = pin_id(&window).ok_or("No es una captura fijada")?;
    let extras = lock(&app);
    let pin = extras.pins.get(&id).ok_or("La captura ya no está")?;
    crate::copy(&pin.frame)
}

#[tauri::command]
pub async fn pin_close(app: AppHandle, window: WebviewWindow) {
    unpin(&app, window.label());
    let _ = window.destroy();
}

// -- temporizador ------------------------------------------------------------

/// Cancela la cuenta atrás; `true` si había una.
pub fn cancel_timer(app: &AppHandle) -> bool {
    let was = {
        let mut extras = lock(app);
        extras.round += 1;
        extras.left.take().is_some()
    };
    if was {
        hide_timer(app);
    }
    was
}

fn hide_timer(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("timer") {
        let _ = window.hide();
    }
}

fn show_timer(app: &AppHandle) -> tauri::Result<()> {
    let window = crate::window(app, "timer", "Temporizador")?;
    if let Some(screen) = app.primary_monitor()? {
        let x = screen.position().x + (screen.size().width as i32 - TIMER_SIZE as i32) / 2;
        let position = PhysicalPosition::new(x, screen.position().y + 40);
        window.set_position(position)?;
        window.set_size(PhysicalSize::new(TIMER_SIZE, TIMER_SIZE))?;
    }
    window.show()
}

/// Captura dentro de unos segundos, para abrir antes un menú o similar.
pub fn start_timer(app: &AppHandle) {
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.hide();
    }
    let round = {
        let mut extras = lock(app);
        extras.round += 1;
        extras.left = Some(DELAY);
        extras.round
    };
    let app = app.clone();
    std::thread::spawn(move || {
        if let Err(error) = show_timer(&app) {
            crate::log::write(&format!("Sin cuenta atrás a la vista: {error}"));
        }
        for left in (1..=DELAY).rev() {
            {
                let mut extras = lock(&app);
                if extras.round != round {
                    return;
                }
                extras.left = Some(left);
            }
            let _ = app.emit("countdown", left);
            std::thread::sleep(Duration::from_secs(1));
        }
        {
            let mut extras = lock(&app);
            if extras.round != round {
                return;
            }
            extras.left = None;
        }
        hide_timer(&app);
        std::thread::sleep(Duration::from_millis(200)); // que no salga en la captura
        if let Err(error) = crate::start_capture(&app) {
            crate::fail(&app, &error);
        }
    });
}

#[tauri::command]
pub async fn capture_later(app: AppHandle) {
    start_timer(&app);
}

#[tauri::command]
pub fn countdown_left(app: AppHandle) -> Option<u32> {
    lock(&app).left
}

#[tauri::command]
pub async fn countdown_cancel(app: AppHandle) {
    cancel_timer(&app);
}

// -- navegador ---------------------------------------------------------------

/// Abre con el programa predeterminado. La prueba de extremo a extremo apunta
/// en un archivo lo que se habría abierto.
pub fn launch(target: &str) -> Result<(), String> {
    if let Some(log) = std::env::var_os("QUICKSNAP_OPEN_LOG") {
        use std::io::Write;
        return std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(log)
            .and_then(|mut file| writeln!(file, "{target}"))
            .map_err(|e| e.to_string());
    }
    open::that_detached(target).map_err(|e| format!("No se pudo abrir el navegador: {e}"))
}

/// El texto viene de una captura, así que puede decir cualquier cosa: solo se
/// abren páginas web y correos.
fn check_link(url: &str) -> Result<&str, String> {
    let known = ["https://", "http://", "mailto:"]
        .iter()
        .any(|scheme| url.starts_with(scheme) && url.len() > scheme.len());
    if known && !url.chars().any(|c| c.is_whitespace() || c.is_control()) {
        Ok(url)
    } else {
        Err("Solo se abren páginas web y correos".into())
    }
}

#[tauri::command]
pub async fn open_link(url: String) -> Result<(), String> {
    launch(check_link(&url)?)
}

/// Página local que sube la imagen a Lens desde el navegador del usuario: no hay
/// API oficial y los navegadores automatizados reciben un captcha.
fn lens_page(png: &[u8], stamp: u128) -> String {
    let data = base64::engine::general_purpose::STANDARD.encode(png);
    format!(
        r#"<!doctype html><meta charset="utf-8"><title>Abriendo Google Lens…</title>
<p>Enviando la captura a Google Lens…</p>
<form id="f" method="POST" enctype="multipart/form-data" action="https://lens.google.com/v3/upload?ep=ccm&st={stamp}">
<input type="file" name="encoded_image" id="i" hidden></form>
<script>
const b = atob("{data}"), a = new Uint8Array(b.length);
for (let k = 0; k < b.length; k++) a[k] = b.charCodeAt(k);
const t = new DataTransfer();
t.items.add(new File([a], "captura.png", {{type: "image/png"}}));
document.getElementById("i").files = t.files;
document.getElementById("f").submit();
</script>
"#
    )
}

fn lens_folder(app: &AppHandle) -> Result<PathBuf, String> {
    let data = app.path().app_local_data_dir().map_err(|e| e.to_string())?;
    Ok(data.join("lens"))
}

/// Borra las páginas temporales: cada una contiene una captura.
fn clean(folder: &Path, older_than: Duration) {
    let Ok(entries) = std::fs::read_dir(folder) else {
        return;
    };
    for entry in entries.flatten() {
        let age = entry
            .metadata()
            .and_then(|m| m.modified())
            .ok()
            .and_then(|time| time.elapsed().ok());
        // Sin plazo se borran todas, aunque el reloj vea alguna «en el futuro».
        if older_than.is_zero() || age.is_some_and(|age| age >= older_than) {
            let _ = std::fs::remove_file(entry.path());
        }
    }
}

pub fn clean_lens(app: &AppHandle) {
    if let Ok(folder) = lens_folder(app) {
        clean(&folder, Duration::ZERO);
    }
}

#[tauri::command]
pub async fn lens(app: AppHandle, request: tauri::ipc::Request<'_>) -> Result<(), String> {
    let tauri::ipc::InvokeBody::Raw(png) = request.body() else {
        return Err("La imagen no llegó como datos binarios".into());
    };
    let folder = lens_folder(&app)?;
    std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    clean(&folder, Duration::from_secs(60));
    let stamp = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_millis();
    let path = folder.join(format!("lens_{stamp}.html"));
    std::fs::write(&path, lens_page(png, stamp)).map_err(|e| e.to_string())?;
    launch(&path.display().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn solo_abre_paginas_y_correos() {
        for url in ["https://ejemplo.com/a?b=1&c=2", "mailto:ana@ejemplo.com"] {
            assert!(check_link(url).is_ok(), "{url}");
        }
        for url in [
            "file:///C:/Windows/system32/calc.exe",
            "C:\\a.exe",
            "https://",
            "https://a.com/ x",
            "javascript:alert(1)",
        ] {
            assert!(check_link(url).is_err(), "{url}");
        }
    }

    #[test]
    fn la_pagina_de_lens_lleva_la_imagen_y_se_borra() {
        let page = lens_page(b"png", 7);
        assert!(page.contains("atob(\"cG5n\")") && page.contains("st=7"));

        let folder = std::env::temp_dir().join(format!("quicksnap-lens-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        std::fs::write(folder.join("lens_1.html"), page).unwrap();
        clean(&folder, Duration::from_secs(60));
        assert!(folder.join("lens_1.html").exists());
        clean(&folder, Duration::ZERO);
        assert!(!folder.join("lens_1.html").exists());
        let _ = std::fs::remove_dir(folder);
    }
}
