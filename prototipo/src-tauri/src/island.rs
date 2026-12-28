//! La isla dinámica (island/, el mismo programa que usa la app actual): se
//! arranca con la app y habla por un canal con nombre.

use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;

use tauri::{AppHandle, Emitter, Manager};

/// El proceso de la isla, si está abierta.
#[derive(Default)]
pub struct Shared(Mutex<Option<Child>>);

/// Propio de este proceso: no se cruza con el de la app actual.
fn pipe_name() -> String {
    format!("QuickSnapPrototipo-{}", std::process::id())
}

/// `isla.exe` va junto al programa; sin ella se sigue igual.
fn executable() -> Option<PathBuf> {
    let path = std::env::current_exe().ok()?.with_file_name("isla.exe");
    path.is_file().then_some(path)
}

/// La abre o la cierra según el ajuste.
pub fn set_enabled(app: &AppHandle, enabled: bool) {
    let state = app.state::<Shared>();
    let mut child = state.0.lock().unwrap_or_else(|p| p.into_inner());
    let running = child
        .as_mut()
        .is_some_and(|c| matches!(c.try_wait(), Ok(None)));
    if !enabled {
        if let Some(mut child) = child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    } else if !running {
        let Some(exe) = executable() else { return };
        let host = std::process::id().to_string();
        match Command::new(exe)
            .args(["--host", &host, "--pipe", &pipe_name()])
            .spawn()
        {
            Ok(started) => *child = Some(started),
            Err(error) => crate::log::write(&format!("No se pudo abrir la isla: {error}")),
        }
    }
}

/// Lo que la isla pide desde su botón y su menú.
fn handle(app: &AppHandle, message: &str) {
    // «--correct 1234»: la ventana que tenía el texto al abrir el menú.
    if let Some(front) = message.trim().strip_prefix("--correct ") {
        crate::speller::open(app, front.parse().ok());
        return;
    }
    match message.trim() {
        "--capture" => {
            if let Err(error) = crate::start_capture(app) {
                crate::fail(app, &error);
            }
        }
        "--show" => crate::show_main(app),
        "--settings" => {
            crate::show_main(app);
            let _ = app.emit("open-settings", ());
        }
        "--island-off" => {
            // Elegido en el menú de la isla: queda apagada hasta volver a marcarla.
            if let Err(error) = crate::update(app, |s| s.island = false) {
                crate::log::write(&format!("No se guardó el ajuste: {error}"));
            }
            set_enabled(app, false);
            let _ = app.emit("changed", ());
        }
        _ => {}
    }
}

/// Atiende el canal en su propio hilo mientras la app viva.
#[cfg(windows)]
pub fn listen(app: AppHandle) {
    use windows::core::HSTRING;
    use windows::Win32::Foundation::{CloseHandle, ERROR_PIPE_CONNECTED};
    use windows::Win32::Storage::FileSystem::{ReadFile, PIPE_ACCESS_INBOUND};
    use windows::Win32::System::Pipes::{
        ConnectNamedPipe, CreateNamedPipeW, PIPE_READMODE_BYTE, PIPE_REJECT_REMOTE_CLIENTS,
        PIPE_TYPE_BYTE, PIPE_UNLIMITED_INSTANCES, PIPE_WAIT,
    };

    std::thread::spawn(move || {
        let path = HSTRING::from(format!(r"\\.\pipe\{}", pipe_name()));
        loop {
            // SAFETY: `path` vive todo el bucle y el canal se cierra al final.
            let pipe = unsafe {
                CreateNamedPipeW(
                    &path,
                    PIPE_ACCESS_INBOUND,
                    PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
                    PIPE_UNLIMITED_INSTANCES,
                    0,
                    256,
                    0,
                    None,
                )
            };
            if pipe.is_invalid() {
                crate::log::write("Sin canal para la isla");
                return;
            }
            // SAFETY: `pipe` es válido y los búferes son locales.
            let message = unsafe {
                let connected = match ConnectNamedPipe(pipe, None) {
                    Ok(()) => true,
                    Err(error) => error.code() == ERROR_PIPE_CONNECTED.to_hresult(),
                };
                let mut buffer = [0u8; 256];
                let mut read = 0;
                let ok =
                    connected && ReadFile(pipe, Some(&mut buffer), Some(&mut read), None).is_ok();
                let message =
                    ok.then(|| String::from_utf8_lossy(&buffer[..read as usize]).into_owned());
                let _ = CloseHandle(pipe);
                message
            };
            if let Some(message) = message {
                // Aparte, para volver enseguida a escuchar.
                let app = app.clone();
                std::thread::spawn(move || handle(&app, &message));
            }
        }
    });
}

#[cfg(not(windows))]
pub fn listen(_app: AppHandle) {
    let _ = handle;
}
