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

// Teclas virtuales de Windows.
const CTRL: u16 = 0x11;
const SHIFT: u16 = 0x10;
const HOME: u16 = 0x24;
const UP: u16 = 0x26;
/// Renglones que se suben, como mucho, buscando el principio del párrafo.
const WRAPPED_ROWS: usize = 40;
const RIGHT: u16 = 0x27;
const C: u16 = b'C' as u16;
const V: u16 = b'V' as u16;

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
    /// Una corrección rápida a la vez.
    quick: Mutex<()>,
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

/// Deja el portapapeles como estaba antes de usarlo para copiar y pegar.
fn restore(saved: &platform::Clipboard) {
    if let Err(error) = platform::restore_clipboard(saved) {
        log::write(&format!(
            "corrector: no se restauró el portapapeles: {error}"
        ));
    }
}

/// Ctrl+C y lo que deje en el portapapeles; vacío si no había nada elegido.
fn copy_selection(clipboard: &mut arboard::Clipboard) -> Result<String, String> {
    let _ = clipboard.clear();
    platform::press(&[CTRL, C])?;
    let start = Instant::now();
    let mut text = String::new();
    while text.is_empty() && start.elapsed() < COPY_WAIT {
        sleep(Duration::from_millis(30));
        text = clipboard.get_text().unwrap_or_default();
    }
    Ok(text)
}

/// Copia lo seleccionado en `target` sin perder lo que hubiera copiado.
fn grab(target: isize) -> Result<String, String> {
    platform::wait_keys_released();
    platform::focus(target);
    sleep(Duration::from_millis(60));
    // Sin poder guardar lo que había, no se toca.
    let saved = platform::save_clipboard()?;
    let mut clipboard = arboard::Clipboard::new().map_err(|e| e.to_string())?;
    let text = copy_selection(&mut clipboard);
    restore(&saved);
    text
}

/// Sin selección, editores como VS Code copian la línea entera con su salto.
fn is_line_copy(text: &str) -> bool {
    text.ends_with('\n') && text.matches('\n').count() == 1
}

/// De lo seleccionado al subir renglones: cuánto pertenece a párrafos de arriba
/// (en pulsaciones de flecha) y cuánto al párrafo del cursor.
fn split_paragraph(text: &str) -> (usize, &str) {
    match text.rfind('\n') {
        Some(end) => {
            let (above, own) = text.split_at(end + 1);
            (above.chars().filter(|&c| c != '\r').count(), own)
        }
        None => (0, text),
    }
}

/// Con el renglón ya seleccionado, sube mientras sea el mismo párrafo: `Inicio`
/// solo llega al principio del renglón que se ve.
fn extend_to_paragraph(
    clipboard: &mut arboard::Clipboard,
    mut text: String,
) -> Result<String, String> {
    // Con tabulaciones o saltos no es un texto corrido (celdas de una hoja).
    if text.is_empty() || text.contains(['\n', '\t']) {
        return Ok(text);
    }
    for _ in 0..WRAPPED_ROWS {
        platform::press(&[SHIFT, UP])?;
        platform::press(&[SHIFT, HOME])?;
        sleep(Duration::from_millis(50));
        let longer = copy_selection(clipboard)?;
        if longer.chars().count() <= text.chars().count() || !longer.ends_with(&text) {
            break;
        }
        let (above, own) = split_paragraph(&longer);
        if above > 0 {
            platform::press_times(SHIFT, RIGHT, above)?;
            return Ok(own.to_owned());
        }
        text = longer;
    }
    Ok(text)
}

/// Selecciona desde el cursor hasta el principio del párrafo y lo copia.
fn select_line(clipboard: &mut arboard::Clipboard) -> Result<String, String> {
    platform::press(&[SHIFT, HOME])?;
    sleep(Duration::from_millis(50));
    let text = copy_selection(clipboard)?;
    if is_line_copy(&text) {
        return Ok(String::new());
    }
    extend_to_paragraph(clipboard, text)
}

/// Deshace lo seleccionado con `select_line` y deja el cursor donde estaba.
/// Flecha derecha no vale: en las cajas clásicas de Windows lo deja al principio.
fn unselect(text: &str) -> Result<(), String> {
    platform::press_times(SHIFT, RIGHT, text.chars().count())
}

/// El texto con la primera sugerencia de cada falta, de atrás adelante.
fn apply_first(text: &str, matches: &Value) -> String {
    let mut units: Vec<u16> = text.encode_utf16().collect();
    let mut found: Vec<(usize, usize, &str)> = matches
        .as_array()
        .into_iter()
        .flatten()
        // Lo dudoso (un nombre, código) solo se cambia eligiéndolo en la ventana.
        .filter(|m| m["sure"] != false)
        .filter_map(|m| {
            let at = |name: &str| Some(m[name].as_u64()? as usize);
            let replacement = m["replacements"].get(0)?.as_str()?;
            Some((at("from")?, at("to")?, replacement))
        })
        .collect();
    found.sort_by_key(|&(from, _, _)| std::cmp::Reverse(from));
    let mut limit = units.len();
    for (from, to, replacement) in found {
        // Las que se pisan con una ya cambiada se dejan.
        if from <= to && to <= limit {
            units.splice(from..to, replacement.encode_utf16());
            limit = from;
        }
    }
    String::from_utf16_lossy(&units)
}

fn review(app: &AppHandle, text: &str, lang: &str) -> Result<Value, String> {
    let mut answer = app
        .state::<Shared>()
        .check(&json!({"text": text, "lang": lang}))?;
    if answer["ok"] != true {
        let error = answer["error"].as_str().unwrap_or("Falló el corrector");
        return Err(error.to_owned());
    }
    forgive(&mut answer, text, &crate::config(app).dictionary);
    Ok(answer)
}

fn fix_in_place(
    app: &AppHandle,
    clipboard: &mut arboard::Clipboard,
    target: isize,
) -> Result<(), String> {
    let chosen = copy_selection(clipboard)?;
    let line = chosen.is_empty() || is_line_copy(&chosen);
    // Nunca el texto: solo cuánto se leyó.
    log::write(&format!(
        "corrección rápida: {} caracteres elegidos en «{}»",
        chosen.chars().count(),
        platform::class_name(target)
    ));
    let original = if line {
        let text = select_line(clipboard)?;
        log::write(&format!(
            "corrección rápida: la línea tiene {} caracteres",
            text.chars().count()
        ));
        if text.is_empty() {
            return Ok(());
        }
        // La revisión puede tardar: sin selección, lo que se siga escribiendo no la pisa.
        unselect(&text)?;
        text
    } else {
        chosen
    };
    let fixed = apply_first(&original, &review(app, &original, "auto")?["matches"]);
    if fixed == original {
        return Ok(());
    }
    // Solo se pega si sigue habiendo exactamente lo que se revisó.
    if platform::foreground_window() != target {
        return Err("se cambió de ventana antes de corregir".into());
    }
    let now = if line {
        select_line(clipboard)?
    } else {
        copy_selection(clipboard)?
    };
    if now != original {
        if line && !now.is_empty() {
            unselect(&now)?;
        }
        return Err("el texto cambió mientras se revisaba".into());
    }
    clipboard.set_text(fixed).map_err(|e| e.to_string())?;
    platform::press(&[CTRL, V])?;
    sleep(PASTE_WAIT);
    Ok(())
}

/// Corrige sin ventana la selección o, sin ella, el párrafo hasta el cursor.
/// Se deshace con el Ctrl+Z del propio programa.
pub fn quick(app: &AppHandle, target: isize) {
    if target == 0 || platform::is_console(target) {
        return;
    }
    let state = app.state::<Shared>();
    let Ok(_busy) = state.quick.try_lock() else {
        return;
    };
    platform::wait_keys_released();
    let done = platform::save_clipboard().and_then(|saved| {
        let done = arboard::Clipboard::new()
            .map_err(|e| e.to_string())
            .and_then(|mut clipboard| fix_in_place(app, &mut clipboard, target));
        restore(&saved);
        done
    });
    if let Err(error) = done {
        // Sin ventana, el sonido es la forma de saber que no se corrigió.
        platform::beep();
        log::write(&format!("corrección rápida: {error}"));
    }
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
        review(&app, &text, &lang).inspect_err(|error| log::write(&format!("corrector: {error}")))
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
        let saved = platform::save_clipboard()?;
        let mut clipboard = arboard::Clipboard::new().map_err(|e| e.to_string())?;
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
        platform::press(&[CTRL, V])?;
        sleep(PASTE_WAIT);
        restore(&saved);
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

#[tauri::command]
pub async fn speller_close(app: AppHandle) {
    if let Some(window) = app.get_webview_window(LABEL) {
        let _ = window.hide();
    }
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
    fn quick_fix_takes_the_first_suggestion_of_each() {
        // El emoji ocupa dos unidades, como en el motor.
        let matches = json!([
            {"from": 3, "to": 7, "replacements": ["al", "el"]},
            {"from": 8, "to": 14, "replacements": []},
            {"from": 15, "to": 21, "replacements": ["mañana"]},
            {"from": 5, "to": 7, "replacements": ["él"]},
            {"from": 0, "to": 2, "replacements": ["x"], "sure": false},
        ]);
        assert_eq!(
            apply_first("😀 a el cine!! manana", &matches),
            "😀 a él cine!! mañana"
        );
        assert!(is_line_copy("toda la línea\r\n"));
        assert!(!is_line_copy("dos\nlíneas\n"));
        assert!(!is_line_copy("algo"));
    }

    #[test]
    fn only_the_paragraph_of_the_cursor_is_taken() {
        assert_eq!(
            split_paragraph("un renglón y otro"),
            (0, "un renglón y otro")
        );
        // El salto de Windows es una sola pulsación.
        assert_eq!(split_paragraph("antes\r\neste"), (6, "este"));
        assert_eq!(split_paragraph("a\nb\nc"), (4, "c"));
    }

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
