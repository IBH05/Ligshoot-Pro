//! Los ajustes, en un JSON. El arranque con Windows no está aquí: lo dice el registro.

use std::fs;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use tauri_plugin_global_shortcut::{Code, Modifiers, Shortcut};

pub const DEFAULT_HOTKEY: &str = "Ctrl+Shift+X";
pub const DEFAULT_CORRECT_HOTKEY: &str = "Ctrl+Alt+C";
pub const DEFAULT_QUICK_HOTKEY: &str = "F8";
const MAX_HISTORY: usize = 500;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Settings {
    pub hotkey: String,
    /// `None`: la carpeta de siempre, en Imágenes.
    pub save_dir: Option<PathBuf>,
    /// Capturas que conserva el historial; 0 lo desactiva.
    pub history_limit: usize,
    /// La isla dinámica arriba en la pantalla.
    pub island: bool,
    pub after_capture: After,
    /// El atajo del corrector está activo.
    pub speller: bool,
    pub correct_hotkey: String,
    /// Corrige en el sitio, sin ventana.
    pub quick_hotkey: String,
    /// Palabras que el corrector da por buenas.
    pub dictionary: Vec<String>,
    /// Mirar de vez en cuando si hay una versión nueva.
    pub updates: bool,
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            hotkey: DEFAULT_HOTKEY.into(),
            save_dir: None,
            history_limit: 100,
            island: true,
            after_capture: After::default(),
            speller: true,
            correct_hotkey: DEFAULT_CORRECT_HOTKEY.into(),
            quick_hotkey: DEFAULT_QUICK_HOTKEY.into(),
            dictionary: Vec::new(),
            updates: true,
        }
    }
}

/// Qué pasa al copiar o guardar la región elegida (fijar no abre nada).
#[derive(Clone, Copy, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum After {
    /// La ventana principal, con la captura.
    #[default]
    Window,
    Editor,
    /// Nada: se sigue en lo que se estaba haciendo.
    Quiet,
    /// Además de copiar, un archivo en la carpeta; sin ventana.
    Save,
}

/// Un atajo global se queda con la combinación en todo Windows: se exige algo
/// que no sea una tecla de escribir.
pub fn check_hotkey(text: &str) -> Result<Shortcut, String> {
    let shortcut: Shortcut = text
        .parse()
        .map_err(|_| format!("No se entiende el atajo «{text}»"))?;
    let strong = Modifiers::CONTROL | Modifiers::ALT | Modifiers::SUPER;
    let alone = matches!(
        shortcut.key,
        Code::PrintScreen
            | Code::F1
            | Code::F2
            | Code::F3
            | Code::F4
            | Code::F5
            | Code::F6
            | Code::F7
            | Code::F8
            | Code::F9
            | Code::F10
            | Code::F11
            | Code::F12
    );
    if alone || shortcut.mods.intersects(strong) {
        Ok(shortcut)
    } else {
        Err("Usa Ctrl, Alt o Windows con otra tecla (o una tecla F, o Impr Pant)".into())
    }
}

/// Lo que falte o esté mal toma su valor de siempre.
pub fn load(path: &Path) -> Settings {
    let mut settings: Settings = fs::read_to_string(path)
        .ok()
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default();
    if check_hotkey(&settings.hotkey).is_err() {
        settings.hotkey = DEFAULT_HOTKEY.into();
    }
    if check_hotkey(&settings.correct_hotkey).is_err() {
        settings.correct_hotkey = DEFAULT_CORRECT_HOTKEY.into();
    }
    if check_hotkey(&settings.quick_hotkey).is_err() {
        settings.quick_hotkey = DEFAULT_QUICK_HOTKEY.into();
    }
    settings.history_limit = settings.history_limit.min(MAX_HISTORY);
    settings
}

pub fn save(path: &Path, settings: &Settings) -> Result<(), String> {
    if settings.history_limit > MAX_HISTORY {
        return Err(format!("El historial admite hasta {MAX_HISTORY} capturas"));
    }
    if let Some(folder) = path.parent() {
        fs::create_dir_all(folder).map_err(|e| e.to_string())?;
    }
    let json = serde_json::to_string_pretty(settings).map_err(|e| e.to_string())?;
    let part = path.with_extension("tmp");
    fs::write(&part, json)
        .and_then(|()| fs::rename(&part, path))
        .map_err(|e| format!("No se guardaron los ajustes: {e}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_combinations_that_do_not_steal_typing() {
        for good in [
            "Ctrl+Shift+X",
            "Alt+1",
            "Super+Shift+S",
            "F9",
            "PrintScreen",
        ] {
            assert!(check_hotkey(good).is_ok(), "{good}");
        }
        for bad in ["X", "Shift+X", "Space", "", "Ctrl+Nada"] {
            assert!(check_hotkey(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn survives_a_broken_or_partial_file() {
        let path = std::env::temp_dir().join(format!("qs-ajustes-{}.json", std::process::id()));
        let _ = fs::remove_file(&path);
        assert_eq!(load(&path), Settings::default());
        fs::write(&path, "{ roto").unwrap();
        assert_eq!(load(&path), Settings::default());
        fs::write(&path, r#"{"hotkey":"X","historyLimit":9999}"#).unwrap();
        let loaded = load(&path);
        assert_eq!(loaded.hotkey, DEFAULT_HOTKEY);
        assert_eq!(loaded.history_limit, MAX_HISTORY);
        let chosen = Settings {
            hotkey: "Ctrl+Alt+K".into(),
            save_dir: Some("C:/fotos año".into()),
            history_limit: 0,
            island: false,
            after_capture: After::Quiet,
            speller: false,
            correct_hotkey: "Alt+F8".into(),
            quick_hotkey: "F4".into(),
            dictionary: vec!["Ligshoot".into()],
            updates: false,
        };
        save(&path, &chosen).unwrap();
        assert_eq!(load(&path), chosen);
        fs::remove_file(&path).unwrap();
    }
}
