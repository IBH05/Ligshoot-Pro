//! Versiones nuevas: se miran en las «Releases» de GitHub y solo se instalan si
//! se pide. Cada instalador va firmado: el que no case con la clave, se rechaza.

use std::sync::{Mutex, MutexGuard, PoisonError};
use std::time::Duration;

use serde::Serialize;
use tauri::menu::{Menu, MenuItem};
use tauri::{AppHandle, Emitter, Manager, Wry};
use tauri_plugin_updater::{Error, Update, UpdaterExt};

/// Al abrir hay cosas más urgentes.
const FIRST_CHECK: Duration = Duration::from_secs(30);
const EVERY: Duration = Duration::from_secs(6 * 3600);

#[derive(Default)]
struct Inner {
    found: Option<Update>,
    /// La entrada de la bandeja que la anuncia.
    item: Option<MenuItem<Wry>>,
    checked: bool,
    /// Descargado, de 0 a 100, mientras se actualiza.
    percent: Option<u8>,
    error: Option<String>,
    updated: bool,
}

#[derive(Default)]
pub struct Shared(Mutex<Inner>);

impl Shared {
    fn lock(&self) -> MutexGuard<'_, Inner> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// El menú de la bandeja, para añadirle la versión nueva.
pub struct Tray(pub Menu<Wry>);

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Status {
    current: String,
    /// Por qué esta copia no se actualiza sola.
    unavailable: Option<&'static str>,
    version: Option<String>,
    notes: Option<String>,
    checked: bool,
    percent: Option<u8>,
    error: Option<String>,
    /// Es la primera vez que se abre tras actualizarse.
    updated: bool,
}

/// La pone el instalador; una carpeta descomprimida no lo lleva.
pub fn installed() -> bool {
    std::env::current_exe().is_ok_and(|exe| exe.with_file_name("uninstall.exe").is_file())
}

fn unavailable(app: &AppHandle) -> Option<&'static str> {
    let key = app.config().plugins.0.get("updater");
    if !installed() {
        Some("Esta copia no está instalada: para recibir versiones nuevas, usa el instalador.")
    } else if key.is_none_or(|u| u["pubkey"].as_str().unwrap_or_default().is_empty()) {
        Some("Esta compilación es de prueba y no busca versiones nuevas.")
    } else {
        None
    }
}

fn status(app: &AppHandle) -> Status {
    let shared = app.state::<Shared>();
    let inner = shared.lock();
    Status {
        current: app.package_info().version.to_string(),
        unavailable: unavailable(app),
        version: inner.found.as_ref().map(|u| u.version.clone()),
        notes: inner.found.as_ref().and_then(|u| u.body.clone()),
        checked: inner.checked,
        percent: inner.percent,
        error: inner.error.clone(),
        updated: inner.updated,
    }
}

/// Cambia el estado y lo cuenta a las ventanas.
fn set(app: &AppHandle, change: impl FnOnce(&mut Inner)) {
    change(&mut app.state::<Shared>().lock());
    let _ = app.emit("update", status(app));
}

fn explain(error: &Error) -> String {
    match error {
        Error::ReleaseNotFound => "No se encontró ninguna versión publicada.".into(),
        Error::Reqwest(_) | Error::Network(_) => {
            "No se pudo conectar con GitHub. Revisa la conexión y prueba otra vez.".into()
        }
        Error::Minisign(_)
        | Error::Base64(_)
        | Error::SignatureUtf8(_)
        | Error::SignedVersionMismatch { .. }
        | Error::MissingSignedVersion => {
            "La descarga no lleva la firma de QuickSnap, así que no se instaló.".into()
        }
        other => format!("No se pudo actualizar: {other}"),
    }
}

async fn search(app: &AppHandle) -> Result<(), Error> {
    let found = app
        .updater_builder()
        // Ni el plazo total ni ninguno por defecto: la descarga es larga.
        .configure_client(|client| {
            client
                .connect_timeout(Duration::from_secs(15))
                .read_timeout(Duration::from_secs(30))
        })
        .build()?
        .check()
        .await?;
    announce(app, found.as_ref().map(|u| u.version.as_str()));
    set(app, |inner| {
        inner.found = found;
        inner.checked = true;
        inner.error = None;
    });
    Ok(())
}

/// La app vive en la bandeja: también se ve ahí.
fn announce(app: &AppHandle, version: Option<&str>) {
    let Some(tray) = app.try_state::<Tray>() else {
        return;
    };
    let shared = app.state::<Shared>();
    let known = shared.lock().item.take();
    let item = match (version, known) {
        (None, Some(item)) => {
            let _ = tray.0.remove(&item);
            None
        }
        (None, None) => None,
        (Some(version), known) => {
            let text = format!("Actualizar a la versión {version}…");
            match known {
                Some(item) => {
                    let _ = item.set_text(text);
                    Some(item)
                }
                None => MenuItem::with_id(app, "update", text, true, None::<&str>)
                    .inspect(|item| drop(tray.0.prepend(item)))
                    .ok(),
            }
        }
    };
    shared.lock().item = item;
}

#[tauri::command]
pub async fn update_status(app: AppHandle) -> Status {
    status(&app)
}

#[tauri::command]
pub async fn update_check(app: AppHandle) -> Status {
    let busy = app.state::<Shared>().lock().percent.is_some();
    if !busy && unavailable(&app).is_none() {
        if let Err(error) = search(&app).await {
            crate::log::write(&format!("buscar versiones: {error}"));
            set(&app, |inner| inner.error = Some(explain(&error)));
        }
    }
    status(&app)
}

/// Descarga, comprueba la firma e instala. Si va bien no vuelve: el instalador
/// cierra la app y abre la nueva.
#[tauri::command]
pub async fn update_install(app: AppHandle) -> Result<(), String> {
    let update = {
        let shared = app.state::<Shared>();
        let mut inner = shared.lock();
        if inner.percent.is_some() {
            return Ok(());
        }
        let update = inner.found.clone().ok_or("No hay ninguna versión nueva")?;
        inner.percent = Some(0);
        inner.error = None;
        update
    };
    let _ = app.emit("update", status(&app));
    crate::log::write(&format!("actualizar a {}", update.version));
    let (mut received, mut shown) = (0u64, 0u8);
    let result = update
        .download(
            |chunk, total| {
                received += chunk as u64;
                let percent = percent(received, total);
                if percent != shown {
                    shown = percent;
                    set(&app, |inner| inner.percent = Some(percent));
                }
            },
            || {},
        )
        .await
        .and_then(|bytes| update.install(bytes));
    if let Err(error) = result {
        crate::log::write(&format!("actualizar: {error}"));
        set(&app, |inner| {
            inner.percent = None;
            inner.error = Some(explain(&error));
        });
    }
    Ok(())
}

fn percent(received: u64, total: Option<u64>) -> u8 {
    match total {
        Some(total) if total > 0 => (received * 100 / total).min(100) as u8,
        _ => 0,
    }
}

/// Apunta la versión abierta; dice si la última vez era otra.
pub fn note_version(app: &AppHandle) -> bool {
    let Ok(folder) = app.path().app_local_data_dir() else {
        return false;
    };
    let file = folder.join("version.txt");
    let current = app.package_info().version.to_string();
    let last = std::fs::read_to_string(&file).unwrap_or_default();
    if last == current {
        return false;
    }
    let _ = std::fs::create_dir_all(&folder).and_then(|()| std::fs::write(&file, &current));
    let updated = !last.is_empty();
    app.state::<Shared>().lock().updated = updated;
    updated
}

/// Mira de vez en cuando, si no se ha apagado en los ajustes.
pub fn watch(app: AppHandle) {
    if unavailable(&app).is_some() {
        return;
    }
    std::thread::spawn(move || {
        std::thread::sleep(FIRST_CHECK);
        loop {
            let busy = app.state::<Shared>().lock().percent.is_some();
            if crate::config(&app).updates && !busy {
                // Sin aviso si falla: nadie lo ha pedido.
                if let Err(error) = tauri::async_runtime::block_on(search(&app)) {
                    crate::log::write(&format!("buscar versiones: {error}"));
                }
            }
            std::thread::sleep(EVERY);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_percentage_never_overflows() {
        assert_eq!(percent(0, Some(200)), 0);
        assert_eq!(percent(50, Some(200)), 25);
        assert_eq!(percent(300, Some(200)), 100);
        assert_eq!(percent(300, None), 0);
        assert_eq!(percent(300, Some(0)), 0);
    }

    #[test]
    fn failures_are_told_in_plain_words() {
        assert!(explain(&Error::Network("x".into())).contains("conexión"));
        assert!(explain(&Error::ReleaseNotFound).contains("publicada"));
        assert!(explain(&Error::MissingSignedVersion).contains("firma"));
    }
}
