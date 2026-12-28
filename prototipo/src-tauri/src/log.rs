//! Registro de lo que pasa, para saber por qué falló algo en otro equipo.
//! Nunca apunta lo que hay en una captura.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::time::{SystemTime, UNIX_EPOCH};

const NAME: &str = "registro.log";
/// Al pasar de esto se guarda como `.anterior` y se empieza otro.
const LIMIT: u64 = 512 * 1024;
const LINE: usize = 2000;

static FILE: OnceLock<PathBuf> = OnceLock::new();

/// Abre el registro en `folder` y apunta también los fallos graves (`panic`).
pub fn init(folder: &Path) {
    if fs::create_dir_all(folder).is_err() {
        return;
    }
    let path = folder.join(NAME);
    rotate(&path, LIMIT);
    let _ = FILE.set(path);
    let previous = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        write(&format!("fallo grave: {info}"));
        previous(info);
    }));
}

fn rotate(path: &Path, limit: u64) {
    if fs::metadata(path).is_ok_and(|m| m.len() > limit) {
        let _ = fs::rename(path, path.with_extension("log.anterior"));
    }
}

pub fn write(message: &str) {
    eprintln!("{message}");
    if let Some(path) = FILE.get() {
        append(path, message);
    }
}

fn append(path: &Path, message: &str) {
    let seconds = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |time| time.as_secs());
    // Un mensaje, una línea, y no interminable.
    let message: String = message
        .chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .take(LINE)
        .collect();
    let _ = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .and_then(|mut file| writeln!(file, "{} {message}", stamp(seconds)));
}

/// `AAAA-MM-DD hh:mm:ssZ` (UTC) sin traer una librería de fechas.
fn stamp(seconds: u64) -> String {
    let (days, rest) = (seconds / 86_400, seconds % 86_400);
    // Algoritmo «civil_from_days» de Howard Hinnant, para fechas desde 1970.
    let z = days + 719_468;
    let era = z / 146_097;
    let day_of_era = z % 146_097;
    let year_of_era =
        (day_of_era - day_of_era / 1460 + day_of_era / 36_524 - day_of_era / 146_096) / 365;
    let day_of_year = day_of_era - (365 * year_of_era + year_of_era / 4 - year_of_era / 100);
    let shifted = (5 * day_of_year + 2) / 153;
    let day = day_of_year - (153 * shifted + 2) / 5 + 1;
    let month = if shifted < 10 {
        shifted + 3
    } else {
        shifted - 9
    };
    let year = year_of_era + era * 400 + u64::from(month <= 2);
    format!(
        "{year:04}-{month:02}-{day:02} {:02}:{:02}:{:02}Z",
        rest / 3600,
        rest / 60 % 60,
        rest % 60
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fecha_legible() {
        assert_eq!(stamp(0), "1970-01-01 00:00:00Z");
        assert_eq!(stamp(951_827_696), "2000-02-29 12:34:56Z");
        assert_eq!(stamp(1_798_416_000), "2026-12-28 00:00:00Z");
    }

    #[test]
    fn una_linea_por_mensaje_y_no_crece_sin_fin() {
        let folder = std::env::temp_dir().join(format!("qs-log-{}", std::process::id()));
        fs::create_dir_all(&folder).unwrap();
        let path = folder.join(NAME);
        append(&path, "uno\ndos");
        assert!(fs::read_to_string(&path).unwrap().ends_with("uno dos\n"));
        rotate(&path, 1000);
        assert!(path.exists());
        rotate(&path, 1);
        assert!(!path.exists() && path.with_extension("log.anterior").exists());
        let _ = fs::remove_dir_all(folder);
    }
}
