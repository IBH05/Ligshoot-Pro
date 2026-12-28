//! El corrector: toma lo seleccionado en cualquier programa, lo revisa sin
//! internet con el motor de `corrector/` y lo devuelve a su sitio.
//!
//! El motor es un proceso de Java: una petición JSON por línea y otra de vuelta.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::sync::Mutex;
use std::thread::sleep;
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager, WebviewUrl, WebviewWindowBuilder};

use crate::{log, platform};

pub const LABEL: &str = "corrector";
/// El primer arranque carga Java y los diccionarios.
const TIMEOUT: Duration = Duration::from_secs(60);
/// Lo que se espera a que el programa de delante copie o pegue.
const COPY_WAIT: Duration = Duration::from_millis(800);
const PASTE_WAIT: Duration = Duration::from_millis(600);

struct Engine {
    child: Child,
    input: ChildStdin,
    answers: Receiver<String>,
}

impl Drop for Engine {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// `corrector\` junto a la app; en desarrollo, lo compilado en el repositorio.
fn folder() -> Result<PathBuf, String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let packed = exe.with_file_name("corrector");
    if packed.join("lib").is_dir() {
        return Ok(packed);
    }
    let built = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../corrector/dist/corrector");
    if cfg!(debug_assertions) && built.join("lib").is_dir() {
        return Ok(built);
    }
    Err("Falta el corrector: la carpeta «corrector» debe estar junto al programa".into())
}

impl Engine {
    fn start() -> Result<Engine, String> {
        let folder = folder()?;
        let java = if cfg!(windows) { "java.exe" } else { "java" };
        let mut command = Command::new(folder.join("runtime").join("bin").join(java));
        command
            // Relativo: así no importa lo que lleve la ruta de instalación.
            .current_dir(&folder)
            .args(["-Xms32m", "-Xmx300m", "-XX:+UseSerialGC", "-cp", "lib/*"])
            .arg("Corrector")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000); // sin ventana de consola
        }
        let mut child = command
            .spawn()
            .map_err(|e| format!("No se pudo abrir el corrector: {e}"))?;
        let input = child.stdin.take().ok_or("Sin entrada")?;
        let output = BufReader::new(child.stdout.take().ok_or("Sin salida")?);
        let (sender, answers) = mpsc::channel();
        std::thread::spawn(move || {
            for line in output.lines().map_while(Result::ok) {
                if sender.send(line).is_err() {
                    break;
                }
            }
        });
        Ok(Engine {
            child,
            input,
            answers,
        })
    }

    fn ask(&mut self, request: &Value) -> Result<Value, String> {
        writeln!(self.input, "{request}")
            .and_then(|()| self.input.flush())
            .map_err(|e| format!("El corrector se cerró: {e}"))?;
        let line = self
            .answers
            .recv_timeout(TIMEOUT)
            .map_err(|_| "El corrector no responde".to_owned())?;
        serde_json::from_str(&line).map_err(|e| e.to_string())
    }
}

/// Lo último que se tomó para corregir.
#[derive(Clone, Default, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Selection {
    /// Cambia con cada toma: la ventana sabe que es otra.
    serial: u64,
    text: String,
    /// Hay una ventana a la que devolver el texto.
    can_replace: bool,
    #[serde(skip)]
    target: isize,
}

#[derive(Default)]
pub struct Shared {
    engine: Mutex<Option<(Engine, Instant)>>,
    selection: Mutex<Selection>,
}

impl Shared {
    fn check(&self, request: &Value) -> Result<Value, String> {
        let mut slot = self.engine.lock().unwrap_or_else(|p| p.into_inner());
        let mut engine = match slot.take() {
            Some((engine, _)) => engine,
            None => Engine::start()?,
        };
        // Si falla no se guarda: la próxima petición abre uno nuevo.
        let answer = engine.ask(request)?;
        *slot = Some((engine, Instant::now()));
        Ok(answer)
    }

    pub fn close_if_idle(&self, limit: Duration) {
        if let Ok(mut slot) = self.engine.try_lock() {
            if matches!(&*slot, Some((_, used)) if used.elapsed() >= limit) {
                *slot = None;
            }
        }
    }

    fn selection(&self) -> Selection {
        self.selection
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .clone()
    }
}

/// Lo que había en el portapapeles, para dejarlo como estaba (texto o imagen).
enum Saved {
    Text(String),
    Image(arboard::ImageData<'static>),
    Nothing,
}

fn take(clipboard: &mut arboard::Clipboard) -> Saved {
    if let Ok(text) = clipboard.get_text() {
        Saved::Text(text)
    } else if let Ok(image) = clipboard.get_image() {
        Saved::Image(image)
    } else {
        Saved::Nothing
    }
}

fn restore(clipboard: &mut arboard::Clipboard, saved: Saved) {
    let done = match saved {
        Saved::Text(text) => clipboard.set_text(text),
        Saved::Image(image) => clipboard.set_image(image),
        Saved::Nothing => clipboard.clear(),
    };
    if let Err(error) = done {
        log::write(&format!(
            "corrector: no se restauró el portapapeles: {error}"
        ));
    }
}

/// Copia lo seleccionado en `target` sin perder lo que hubiera copiado.
fn grab(target: isize) -> Result<String, String> {
    platform::wait_keys_released();
    platform::focus(target);
    sleep(Duration::from_millis(60));
    let mut clipboard = arboard::Clipboard::new().map_err(|e| e.to_string())?;
    let saved = take(&mut clipboard);
    let _ = clipboard.clear();
    platform::press_with_ctrl(b'C')?;
    let start = Instant::now();
    let mut text = String::new();
    while text.is_empty() && start.elapsed() < COPY_WAIT {
        sleep(Duration::from_millis(30));
        text = clipboard.get_text().unwrap_or_default();
    }
    restore(&mut clipboard, saved);
    Ok(text)
}

fn show(app: &AppHandle) -> tauri::Result<()> {
    let window = match app.get_webview_window(LABEL) {
        Some(window) => window,
        None => {
            let mut builder = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::default());
            // WebView2 exige los mismos argumentos en todas las ventanas.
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
                .title("Corregir texto")
                .inner_size(640.0, 560.0)
                .min_inner_size(460.0, 400.0)
                .always_on_top(true)
                .center()
                .build()?
        }
    };
    window.show()?;
    window.unminimize()?;
    window.set_focus()
}

/// Abre el corrector con lo seleccionado en `target`; sin ventana, en blanco.
pub fn open(app: &AppHandle, target: Option<isize>) {
    let target = target.unwrap_or(0);
    // En una consola, Ctrl+C sin selección corta el programa que corre.
    let usable = target != 0 && !platform::is_console(target);
    let text = if usable {
        grab(target).unwrap_or_else(|error| {
            log::write(&format!("corrector: {error}"));
            String::new()
        })
    } else {
        String::new()
    };
    // Nunca el texto: solo cuánto llegó y de qué clase de ventana.
    log::write(&format!(
        "corrector: {} caracteres de «{}»",
        text.chars().count(),
        platform::class_name(target)
    ));
    {
        let state = app.state::<Shared>();
        let mut selection = state.selection.lock().unwrap_or_else(|p| p.into_inner());
        *selection = Selection {
            serial: selection.serial + 1,
            text,
            can_replace: usable,
            target,
        };
    }
    if let Err(error) = show(app) {
        log::write(&format!("corrector: no se abrió la ventana: {error}"));
    }
    let _ = app.emit_to(LABEL, "speller-open", ());
}

/// Quita las faltas de ortografía de las palabras que se han dado por buenas.
fn forgive(answer: &mut Value, text: &str, known: &[String]) {
    let units: Vec<u16> = text.encode_utf16().collect();
    let Some(matches) = answer["matches"].as_array_mut() else {
        return;
    };
    matches.retain(|found| {
        let at = |name: &str| found[name].as_u64().unwrap_or(0) as usize;
        let Some(word) = units.get(at("from")..at("to")) else {
            return false;
        };
        let word = String::from_utf16_lossy(word).to_lowercase();
        found["spelling"] != true || !known.iter().any(|k| k.to_lowercase() == word)
    });
}

#[tauri::command]
pub async fn speller_selection(app: AppHandle) -> Selection {
    app.state::<Shared>().selection()
}

#[tauri::command]
pub async fn speller_check(app: AppHandle, text: String, lang: String) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut answer = app
            .state::<Shared>()
            .check(&json!({"text": text, "lang": lang}))
            .inspect_err(|error| log::write(&format!("corrector: {error}")))?;
        if answer["ok"] != true {
            let error = answer["error"].as_str().unwrap_or("Falló el corrector");
            return Err(error.to_owned());
        }
        forgive(&mut answer, &text, &crate::config(&app).dictionary);
        Ok(answer)
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Pega el texto corregido donde estaba la selección.
#[tauri::command]
pub async fn speller_replace(app: AppHandle, text: String) -> Result<(), String> {
    let target = app.state::<Shared>().selection().target;
    let window = app.get_webview_window(LABEL);
    tauri::async_runtime::spawn_blocking(move || {
        let mut clipboard = arboard::Clipboard::new().map_err(|e| e.to_string())?;
        let saved = take(&mut clipboard);
        clipboard.set_text(text).map_err(|e| e.to_string())?;
        if let Some(window) = &window {
            let _ = window.hide();
        }
        platform::focus(target);
        sleep(Duration::from_millis(150));
        if platform::foreground_window() != target {
            if let Some(window) = &window {
                let _ = window.show();
                let _ = window.set_focus();
            }
            return Err("No se pudo volver al programa: el texto queda copiado".into());
        }
        platform::press_with_ctrl(b'V')?;
        sleep(PASTE_WAIT);
        restore(&mut clipboard, saved);
        Ok(())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn speller_copy(text: String) -> Result<(), String> {
    arboard::Clipboard::new()
        .and_then(|mut c| c.set_text(text))
        .map_err(|e| format!("No se pudo copiar: {e}"))
}

/// Añade una palabra al diccionario propio.
#[tauri::command]
pub async fn speller_learn(app: AppHandle, word: String) -> Result<(), String> {
    let word = word.trim().to_owned();
    if word.is_empty() {
        return Ok(());
    }
    crate::update(&app, |s| {
        if !s.dictionary.contains(&word) {
            s.dictionary.push(word);
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn known_words_are_not_misspellings() {
        // El emoji ocupa dos unidades: las posiciones son como las de la interfaz.
        let text = "😀 Ligshoot va bien";
        let mut answer = json!({"matches": [
            {"from": 3, "to": 11, "spelling": true},
            {"from": 3, "to": 11, "spelling": false},
            {"from": 12, "to": 14, "spelling": true},
            {"from": 90, "to": 99, "spelling": true},
        ]});
        forgive(&mut answer, text, &["ligshoot".to_owned()]);
        let left = answer["matches"].as_array().unwrap();
        assert_eq!(left.len(), 2);
        assert_eq!(left[0]["spelling"], false);
        assert_eq!(left[1]["from"], 12);
    }
}
