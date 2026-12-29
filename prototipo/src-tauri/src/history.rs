//! Las últimas capturas en disco: `<id>.png` y su miniatura `<id>.mini.png`.
//! Lo anotado va aparte: `<id>.json` y `<id>.trad.png`. Solo lo tapado con un
//! bloque acaba grabado en la imagen (ver `seal`).
//! El `id` son los milisegundos en que se guardó, así que ordena y fecha.

use std::fs;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use serde::Serialize;
use serde_json::Value;

use crate::frame::Frame;
use crate::selection::Rect;

const THUMB: i32 = 360;

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Entry {
    pub id: u64,
    pub width: i32,
    pub height: i32,
    pub edited: bool,
    /// Solo en memoria (historial desactivado).
    pub temporary: bool,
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
                temporary: false,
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

/// La zona de un bloque, ampliada a píxeles enteros como al dibujarlo.
fn covered(item: &Value) -> Option<Rect> {
    let point = |i: usize, axis: usize| item["points"][i][axis].as_f64();
    let (ax, ay, bx, by) = (point(0, 0)?, point(0, 1)?, point(1, 0)?, point(1, 1)?);
    let x = ax.min(bx).floor() as i32;
    let y = ay.min(by).floor() as i32;
    Some(Rect {
        x,
        y,
        width: ax.max(bx).ceil() as i32 - x,
        height: ay.max(by).ceil() as i32 - y,
    })
}

fn black_out(png: &[u8], areas: &[Rect]) -> Result<Frame, String> {
    let mut frame = Frame::from_png(png).ok_or("La imagen guardada está dañada")?;
    for area in areas {
        frame.black_out(*area);
    }
    Ok(frame)
}

/// Graba en la imagen lo tapado con bloques y lo quita de las anotaciones: desde
/// entonces no se puede destapar. `false` si no había nada que grabar.
pub fn seal(folder: &Path, id: u64) -> Result<bool, String> {
    let Some(text) = edits(folder, id) else {
        return Ok(false);
    };
    let mut stored: Value = serde_json::from_str(&text).map_err(|e| e.to_string())?;
    // Lo anotado antes de que existiera esto no lleva la marca: no se toca.
    if stored["seal"] != true {
        return Ok(false);
    }
    let Some(items) = stored["doc"]["items"].as_array_mut() else {
        return Ok(false);
    };
    let areas: Vec<Rect> = items
        .iter()
        .filter(|item| item["kind"] == "redact")
        .filter_map(covered)
        .collect();
    if areas.is_empty() {
        return Ok(false);
    }
    items.retain(|item| item["kind"] != "redact");
    let empty = items.is_empty();

    let png = read(folder, id, false).ok_or("Falta la imagen")?;
    let frame = black_out(&png, &areas)?;
    replace(folder, id, THUMBNAIL, &frame.thumbnail(THUMB).png()?)?;
    replace(folder, id, IMAGE, &frame.png()?)?;

    // La traducción solo se conserva si se hizo con lo mismo ya tapado: si no,
    // enseñaría el dato. También se borra la que quedó sin estar a la vista.
    match translation(folder, id) {
        Some(png) if stored["translation"]["clean"] == true => {
            replace(folder, id, TRANSLATION, &black_out(&png, &areas)?.png()?)?;
            stored["translation"]["censors"] = stored["translation"]["after"].clone();
        }
        _ => {
            delete(file(folder, id, TRANSLATION))?;
            stored["translation"] = Value::Null;
            stored["doc"]["translation"] = Value::Null;
        }
    }
    let nothing = empty && stored["doc"]["crop"].is_null() && stored["translation"].is_null();
    save_edits(
        folder,
        id,
        (!nothing).then(|| stored.to_string()).as_deref(),
    )?;
    Ok(true)
}

/// Por si la app se cerró con una captura abierta en el editor.
pub fn seal_all(folder: &Path) {
    for id in ids(folder) {
        if let Err(error) = seal(folder, id) {
            crate::log::write(&format!("No se pudo grabar lo tapado de {id}: {error}"));
        }
    }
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
                    edited: false,
                    temporary: false
                },
                Entry {
                    id: first,
                    width: 8,
                    height: 4,
                    edited: false,
                    temporary: false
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
    fn graba_lo_tapado_y_no_deja_copias_sin_tapar() {
        let folder = Folder::new("tapado");
        let id = add(&folder.0, &frame(8, 4), 100).unwrap();
        let pixel = |png: Vec<u8>, x: i32| Frame::from_png(&png).unwrap().color_at((x, 1)).unwrap();
        let notes = |marked: bool, translation: &str, more: &str| {
            format!(
                r#"{{"seal":{marked},"translation":{translation},"doc":{{"crop":null,"translation":null,
                "items":[{{"kind":"redact","points":[[2.4,0],[4,2]]}}{more}]}}}}"#
            )
        };

        // Sin la marca (anotado antes) no se toca.
        save_edits(&folder.0, id, Some(&notes(false, "null", ""))).unwrap();
        assert!(!seal(&folder.0, id).unwrap());

        // Con una traducción hecha antes de tapar, esta se descarta.
        save_edits(&folder.0, id, Some(&notes(true, r#"{"clean":false}"#, ""))).unwrap();
        save_translation(&folder.0, id, &frame(8, 4).png().unwrap()).unwrap();
        assert!(seal(&folder.0, id).unwrap());
        let image = read(&folder.0, id, false).unwrap();
        assert_eq!(pixel(image.clone(), 2), "#111111");
        assert_eq!(pixel(image, 5), "#c8c8c8");
        assert_eq!(pixel(read(&folder.0, id, true).unwrap(), 3), "#111111");
        assert!(translation(&folder.0, id).is_none() && edits(&folder.0, id).is_none());

        // Hecha ya tapada, se conserva (tapada) junto con las demás anotaciones.
        let clean = r#"{"clean":true,"censors":"a","after":"b"}"#;
        save_edits(
            &folder.0,
            id,
            Some(&notes(true, clean, r#",{"kind":"arrow"}"#)),
        )
        .unwrap();
        save_translation(&folder.0, id, &frame(8, 4).png().unwrap()).unwrap();
        seal_all(&folder.0);
        assert_eq!(pixel(translation(&folder.0, id).unwrap(), 3), "#111111");
        let left: Value = serde_json::from_str(&edits(&folder.0, id).unwrap()).unwrap();
        assert_eq!(left["translation"]["censors"], "b");
        assert_eq!(left["doc"]["items"].as_array().unwrap().len(), 1);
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
