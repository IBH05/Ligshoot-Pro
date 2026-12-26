//! Cada sistema implementa `run`, `preview` y `fatal`.

#[cfg(windows)]
mod windows;
#[cfg(windows)]
pub use self::windows::{fatal, preview, run};

#[cfg(not(windows))]
mod unsupported {
    pub fn run(_host: Option<crate::host::Host>) -> Result<(), String> {
        Err("De momento Isla solo tiene ventana para Windows.".into())
    }

    pub fn preview(_folder: &str) -> Result<(), String> {
        run(None)
    }

    pub fn fatal(message: &str) {
        eprintln!("{message}");
    }
}
#[cfg(not(windows))]
pub use unsupported::{fatal, preview, run};
