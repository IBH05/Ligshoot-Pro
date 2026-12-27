//! Las últimas capturas en disco: `<id>.png` y su miniatura `<id>.mini.png`.
//! Lo anotado va aparte, sin tocar la original: `<id>.json` y `<id>.trad.png`.
//! El `id` son los milisegundos en que se guardó, así que ordena y fecha.

use std::fs;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::Serialize;

use crate::frame::Frame;

const THUMB: i32 = 360;

#[derive(Debug, PartialEq, Serialize)]
pub struct Entry {
    pub id: u64,
    pub width: i32,
    pub height: i32,
    pub edited: bool,
}

const IMAGE: &str = "png";
const THUMBNAIL: &str = "mini.png";
const EDITS: &str = "json";
const TRANSLATION: &str = "trad.png";

fn file(folder: &Path, id: u64, kind: &str) -> std::path::PathBuf {
    folder.join(format!("{id}.{kind}"))
}

/// Los identificadores guardados, del más reciente al más antiguo.
fn ids(folder: &Path) -> Vec<u64> {
    let Ok(found) = fs::read_dir(folder) else {
        return Vec::new();
    };
    let mut ids: Vec<u64> = found
        .flatten()
        .filter_map(|e| e.file_name().to_str()?.strip_suffix(".png")?.parse().ok())
        .collect();
    ids.sort_unstable_by(|a, b| b.cmp(a));
    ids
}

/// El tamaño está al principio del PNG: no hace falta descomprimir nada.
fn size(path: &Path) -> Option<(i32, i32)> {
    use std::io::Read;
    let mut header = [0; 24];
    fs::File::open(path).ok()?.read_exact(&mut header).ok()?;
    let number = |at: usize| i32::from_be_bytes(header[at..at + 4].try_into().unwrap());
    header
        .starts_with(b"\x89PNG")
        .then(|| (number(16), number(20)))
}

pub fn list(folder: &Path) -> Vec<Entry> {
    ids(folder)
        .into_iter()
        .filter_map(|id| {
            let (width, height) = size(&file(folder, id, IMAGE))?;
            Some(Entry {
                id,
                width,
                height,
                edited: file(folder, id, EDITS).is_file(),
            })
        })
        .collect()
}

/// Los milisegundos de ahora, que sirven de identificador.
pub fn now() -> Result<u64, String> {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|time| time.as_millis() as u64)
        .map_err(|e| e.to_string())
}

/// Guarda la captura y deja como mucho `limit` (al menos esta).
pub fn add(folder: &Path, frame: &Frame, limit: usize) -> Result<u64, String> {
    fs::create_dir_all(folder).map_err(|e| e.to_string())?;
    let now = now()?;
    // Nunca se repite ni retrocede, aunque el reloj lo haga.
    let id = ids(folder).first().map_or(now, |last| now.max(last + 1));
    fs::write(file(folder, id, THUMBNAIL), frame.thumbnail(THUMB).png()?)
        .map_err(|e| e.to_string())?;
    fs::write(file(folder, id, IMAGE), frame.png()?).map_err(|e| e.to_string())?;
    for old in ids(folder).into_iter().skip(limit.max(1)) {
        remove(folder, old)?;
    }
    Ok(id)
}

pub fn read(folder: &Path, id: u64, thumb: bool) -> Option<Vec<u8>> {
    fs::read(file(folder, id, if thumb { THUMBNAIL } else { IMAGE })).ok()
}

/// Escribe en un archivo aparte y lo renombra: nunca queda a medias.
fn replace(folder: &Path, id: u64, kind: &str, data: &[u8]) -> Result<(), String> {
    if !file(folder, id, IMAGE).is_file() {
        return Err("Esa captura ya no está en el historial".into());
    }
    let part = file(folder, id, &format!("{kind}.tmp"));
    fs::write(&part, data)
        .and_then(|()| fs::rename(&part, file(folder, id, kind)))
        .map_err(|e| e.to_string())
}

fn delete(path: std::path::PathBuf) -> Result<(), String> {
    match fs::remove_file(path) {
        Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(e.to_string()),
        _ => Ok(()),
    }
}

pub fn edits(folder: &Path, id: u64) -> Option<String> {
    fs::read_to_string(file(folder, id, EDITS)).ok()
}

/// Sin `json` la captura vuelve a quedar sin anotaciones.
pub fn save_edits(folder: &Path, id: u64, json: Option<&str>) -> Result<(), String> {
    match json {
        Some(json) => replace(folder, id, EDITS, json.as_bytes()),
        None => [EDITS, TRANSLATION]
            .into_iter()
            .try_for_each(|kind| delete(file(folder, id, kind))),
    }
}

pub fn translation(folder: &Path, id: u64) -> Option<Vec<u8>> {
    fs::read(file(folder, id, TRANSLATION)).ok()
}

pub fn save_translation(folder: &Path, id: u64, png: &[u8]) -> Result<(), String> {
    replace(folder, id, TRANSLATION, png)
}

pub fn remove(folder: &Path, id: u64) -> Result<(), String> {
    // La imagen al final: si algo falla, la captura sigue a la vista.
    [EDITS, TRANSLATION, THUMBNAIL, IMAGE]
        .into_iter()
        .try_for_each(|kind| delete(file(folder, id, kind)))
}

pub fn clear(folder: &Path) -> Result<(), String> {
    ids(folder)
        .into_iter()
        .try_for_each(|id| remove(folder, id))
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Folder(std::path::PathBuf);

    impl Folder {
        fn new(name: &str) -> Folder {
            let path = std::env::temp_dir().join(format!("qs-{name}-{}", std::process::id()));
            let _ = fs::remove_dir_all(&path);
            Folder(path)
        }
    }

    impl Drop for Folder {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn frame(width: i32, height: i32) -> Frame {
        Frame::from_rgba(width, height, &vec![200; (width * height * 4) as usize]).unwrap()
    }

    #[test]
    fn keeps_captures_newest_first_and_deletes_them() {
        let folder = Folder::new("lista");
        assert!(list(&folder.0).is_empty());
        let first = add(&folder.0, &frame(8, 4), 100).unwrap();
        let second = add(&folder.0, &frame(500, 250), 100).unwrap();
        assert!(second > first);
        let entries = list(&folder.0);
        assert_eq!(
            entries,
            [
                Entry {
                    id: second,
                    width: 500,
                    height: 250,
                    edited: false
                },
                Entry {
                    id: first,
                    width: 8,
                    height: 4,
                    edited: false
                }
            ]
        );
        let thumb = read(&folder.0, second, true).unwrap();
        assert_eq!(&thumb[16..24], [0, 0, 1, 104, 0, 0, 0, 180]); // 360×180
        remove(&folder.0, second).unwrap();
        assert_eq!(list(&folder.0).len(), 1);
        assert!(read(&folder.0, second, true).is_none());
        clear(&folder.0).unwrap();
        assert!(list(&folder.0).is_empty());
    }

    #[test]
    fn edits_live_beside_the_capture_and_go_with_it() {
        let folder = Folder::new("notas");
        assert!(save_edits(&folder.0, 1, Some("{}")).is_err()); // no existe
        let id = add(&folder.0, &frame(8, 4), 100).unwrap();
        assert_eq!(edits(&folder.0, id), None);
        save_edits(&folder.0, id, Some("uno")).unwrap();
        save_edits(&folder.0, id, Some("año")).unwrap();
        save_translation(&folder.0, id, b"png").unwrap();
        assert_eq!(edits(&folder.0, id).as_deref(), Some("año"));
        assert_eq!(translation(&folder.0, id).unwrap(), b"png");
        assert!(list(&folder.0)[0].edited);
        assert_eq!(list(&folder.0).len(), 1); // los añadidos no son capturas
        save_edits(&folder.0, id, None).unwrap();
        assert!(!list(&folder.0)[0].edited && translation(&folder.0, id).is_none());
        save_edits(&folder.0, id, Some("dos")).unwrap();
        remove(&folder.0, id).unwrap();
        assert_eq!(fs::read_dir(&folder.0).unwrap().count(), 0);
    }

    #[test]
    fn drops_the_oldest_past_the_limit() {
        let folder = Folder::new("limite");
        let small = frame(2, 2);
        let first = add(&folder.0, &small, 3).unwrap();
        for _ in 0..3 {
            add(&folder.0, &small, 3).unwrap();
        }
        let entries = list(&folder.0);
        assert_eq!(entries.len(), 3);
        assert!(entries.iter().all(|e| e.id != first));
    }
}
