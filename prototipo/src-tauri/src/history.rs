//! Las últimas capturas en disco: `<id>.png` y su miniatura `<id>.mini.png`.
//! El `id` son los milisegundos en que se guardó, así que ordena y fecha.

use std::fs;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::Serialize;

use crate::frame::Frame;

/// A partir de aquí se borran las más antiguas.
pub const LIMIT: usize = 100;
const THUMB: i32 = 360;

#[derive(Debug, PartialEq, Serialize)]
pub struct Entry {
    pub id: u64,
    pub width: i32,
    pub height: i32,
}

fn file(folder: &Path, id: u64, thumb: bool) -> std::path::PathBuf {
    folder.join(format!("{id}{}.png", if thumb { ".mini" } else { "" }))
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
            let (width, height) = size(&file(folder, id, false))?;
            Some(Entry { id, width, height })
        })
        .collect()
}

pub fn add(folder: &Path, frame: &Frame) -> Result<u64, String> {
    fs::create_dir_all(folder).map_err(|e| e.to_string())?;
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_millis() as u64;
    // Nunca se repite ni retrocede, aunque el reloj lo haga.
    let id = ids(folder).first().map_or(now, |last| now.max(last + 1));
    fs::write(file(folder, id, true), frame.thumbnail(THUMB).png()?).map_err(|e| e.to_string())?;
    fs::write(file(folder, id, false), frame.png()?).map_err(|e| e.to_string())?;
    for old in ids(folder).into_iter().skip(LIMIT) {
        remove(folder, old)?;
    }
    Ok(id)
}

pub fn read(folder: &Path, id: u64, thumb: bool) -> Option<Vec<u8>> {
    fs::read(file(folder, id, thumb)).ok()
}

pub fn remove(folder: &Path, id: u64) -> Result<(), String> {
    for thumb in [false, true] {
        match fs::remove_file(file(folder, id, thumb)) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(e.to_string()),
            _ => {}
        }
    }
    Ok(())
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
        let first = add(&folder.0, &frame(8, 4)).unwrap();
        let second = add(&folder.0, &frame(500, 250)).unwrap();
        assert!(second > first);
        let entries = list(&folder.0);
        assert_eq!(
            entries,
            [
                Entry {
                    id: second,
                    width: 500,
                    height: 250
                },
                Entry {
                    id: first,
                    width: 8,
                    height: 4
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
    fn drops_the_oldest_past_the_limit() {
        let folder = Folder::new("limite");
        let small = frame(2, 2);
        let first = add(&folder.0, &small).unwrap();
        for _ in 0..LIMIT {
            add(&folder.0, &small).unwrap();
        }
        let entries = list(&folder.0);
        assert_eq!(entries.len(), LIMIT);
        assert!(entries.iter().all(|e| e.id != first));
    }
}
