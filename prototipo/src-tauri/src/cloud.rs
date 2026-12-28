//! Azure opcional: las claves (cifradas con la cuenta de Windows), los topes
//! del mes y lo que se le pasa al motor. La interfaz nunca vuelve a ver una clave.

use std::fs;
use std::path::{Path, PathBuf};

use base64::{engine::general_purpose::STANDARD, Engine as _};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tauri::{AppHandle, Manager};

/// Lo gratuito de la capa F0: ningún tope puede pasar de aquí.
pub const FREE_CHARS: u64 = 2_000_000;
pub const FREE_IMAGES: u64 = 5_000;
const HOST: &str = ".cognitiveservices.azure.com";

#[derive(Clone, Debug, Default, Serialize, Deserialize, PartialEq)]
#[serde(default, rename_all = "camelCase")]
pub struct Service {
    pub on: bool,
    /// Clave cifrada, en base64; vacía si no hay.
    pub key: String,
    /// Región del recurso de traducción.
    pub region: String,
    /// Dirección del recurso de lectura.
    pub endpoint: String,
    pub limit: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Cloud {
    pub translate: Service,
    pub read: Service,
}

impl Default for Cloud {
    fn default() -> Self {
        // Un 5 % por debajo de lo gratuito.
        let with = |limit| Service {
            limit,
            ..Service::default()
        };
        Cloud {
            translate: with(FREE_CHARS / 20 * 19),
            read: with(FREE_IMAGES / 20 * 19),
        }
    }
}

#[derive(Deserialize)]
pub struct Change {
    service: String,
    on: Option<bool>,
    /// Vacía borra la guardada.
    key: Option<String>,
    region: Option<String>,
    endpoint: Option<String>,
    limit: Option<u64>,
}

fn apply(cloud: &mut Cloud, change: Change) -> Result<(), String> {
    let (service, free) = match change.service.as_str() {
        "translate" => (&mut cloud.translate, FREE_CHARS),
        "read" => (&mut cloud.read, FREE_IMAGES),
        _ => return Err("Servicio desconocido".into()),
    };
    if let Some(key) = change.key {
        let key = key.trim();
        if key.is_empty() {
            service.key.clear();
            service.on = false;
        } else if key.len() > 200 || !key.chars().all(|c| c.is_ascii_graphic()) {
            return Err("Eso no parece una clave de Azure".into());
        } else {
            service.key = STANDARD.encode(seal(key.as_bytes())?);
        }
    }
    if let Some(region) = change.region {
        let region = region.trim().to_lowercase();
        if !region.chars().all(|c| c.is_ascii_alphanumeric()) {
            return Err("La región es una palabra, como westeurope".into());
        }
        service.region = region;
    }
    if let Some(endpoint) = change.endpoint {
        service.endpoint = endpoint_of(&endpoint)?;
    }
    if let Some(limit) = change.limit {
        service.limit = limit.min(free);
    }
    if let Some(on) = change.on {
        if on && service.key.is_empty() {
            return Err("Primero guarda la clave".into());
        }
        if on && change.service == "read" && service.endpoint.is_empty() {
            return Err("Primero guarda la dirección del recurso".into());
        }
        service.on = on;
    }
    Ok(())
}

/// Solo direcciones de Azure: la clave no puede acabar en otro sitio.
fn endpoint_of(text: &str) -> Result<String, String> {
    let text = text.trim().trim_end_matches('/').to_lowercase();
    if text.is_empty() {
        return Ok(text);
    }
    text.strip_prefix("https://")
        .and_then(|host| host.strip_suffix(HOST))
        .filter(|name| !name.is_empty())
        .filter(|name| name.chars().all(|c| c.is_ascii_alphanumeric() || c == '-'))
        .map(|_| text.clone())
        .ok_or_else(|| format!("La dirección debe ser https://tu-recurso{HOST}"))
}

fn load(path: &Path) -> Cloud {
    fs::read(path)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default()
}

/// Lo que necesita el motor para una petición; `None` si no hay nada encendido.
fn for_engine(cloud: &Cloud, usage: &Path, order: &str) -> Option<Value> {
    // Probar usa la clave aunque el servicio esté apagado.
    let test = order == "azure_test";
    let entry = |service: &Service| -> Option<Value> {
        if !(service.on || test) || service.key.is_empty() {
            return None;
        }
        let key = open(&STANDARD.decode(&service.key).ok()?).ok()?;
        Some(json!({
            "key": String::from_utf8(key).ok()?,
            "region": service.region,
            "endpoint": service.endpoint,
            "limit": service.limit,
            "usage": usage,
        }))
    };
    let mut wanted = serde_json::Map::new();
    if matches!(order, "translate" | "azure_test") {
        wanted.extend(entry(&cloud.translate).map(|v| ("translate".into(), v)));
    }
    // Censurar no está: lo sensible se busca siempre en el equipo.
    if matches!(order, "ocr" | "translate" | "azure_test") {
        wanted.extend(entry(&cloud.read).map(|v| ("read".into(), v)));
    }
    (!wanted.is_empty()).then_some(Value::Object(wanted))
}

#[cfg(windows)]
fn seal(data: &[u8]) -> Result<Vec<u8>, String> {
    crate::platform::protect(data, true)
}

#[cfg(windows)]
fn open(data: &[u8]) -> Result<Vec<u8>, String> {
    crate::platform::protect(data, false)
}

/// Fuera de Windows solo se prueba: no hay cifrado de cuenta.
#[cfg(not(windows))]
fn seal(data: &[u8]) -> Result<Vec<u8>, String> {
    Ok(data.to_vec())
}

#[cfg(not(windows))]
fn open(data: &[u8]) -> Result<Vec<u8>, String> {
    Ok(data.to_vec())
}

fn paths(app: &AppHandle) -> Result<(PathBuf, PathBuf), String> {
    let folder = app.path().app_config_dir().map_err(|e| e.to_string())?;
    Ok((folder.join("nube.json"), folder.join("uso_azure.json")))
}

/// Añade las claves a una petición; lo que mande la interfaz ahí se descarta.
pub fn attach(app: &AppHandle, request: &mut Value) {
    let Some(object) = request.as_object_mut() else {
        return;
    };
    object.remove("azure");
    let order = object.get("cmd").and_then(Value::as_str).unwrap_or("");
    if let Ok((settings, usage)) = paths(app) {
        if let Some(azure) = for_engine(&load(&settings), &usage, order) {
            object.insert("azure".into(), azure);
        }
    }
}

fn view(app: &AppHandle) -> Result<Value, String> {
    let (settings, usage) = paths(app)?;
    let cloud = load(&settings);
    let show = |service: &Service, free: u64| {
        json!({
            "on": service.on,
            "hasKey": !service.key.is_empty(),
            "region": service.region,
            "endpoint": service.endpoint,
            "limit": service.limit,
            "free": free,
        })
    };
    let used = match fs::read(&usage) {
        Ok(bytes) => serde_json::from_slice::<Value>(&bytes).ok(),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Some(json!({})),
        Err(_) => None,
    };
    Ok(json!({
        "translate": show(&cloud.translate, FREE_CHARS),
        "read": show(&cloud.read, FREE_IMAGES),
        // `null`: el contador está ilegible y no se envía nada.
        "usage": used,
    }))
}

#[tauri::command]
pub async fn cloud_get(app: AppHandle) -> Result<Value, String> {
    view(&app)
}

#[tauri::command]
pub async fn cloud_set(app: AppHandle, change: Change) -> Result<Value, String> {
    let (path, _) = paths(&app)?;
    let mut cloud = load(&path);
    apply(&mut cloud, change)?;
    if let Some(folder) = path.parent() {
        fs::create_dir_all(folder).map_err(|e| e.to_string())?;
    }
    let text = serde_json::to_vec_pretty(&cloud).map_err(|e| e.to_string())?;
    fs::write(&path, text).map_err(|e| format!("No se guardó: {e}"))?;
    view(&app)
}

/// Pone el contador a cero (si quedó ilegible, o al cambiar de recurso).
#[tauri::command]
pub async fn cloud_reset_usage(app: AppHandle) -> Result<Value, String> {
    let (_, usage) = paths(&app)?;
    match fs::remove_file(&usage) {
        Err(error) if error.kind() != std::io::ErrorKind::NotFound => return Err(error.to_string()),
        _ => {}
    }
    view(&app)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn change(value: Value) -> Change {
        serde_json::from_value(value).unwrap()
    }

    #[test]
    fn la_clave_solo_va_a_azure_y_el_tope_no_pasa_de_lo_gratuito() {
        let mut cloud = Cloud::default();
        assert!(apply(&mut cloud, change(json!({"service": "read", "on": true}))).is_err());
        for bad in [
            "http://a.cognitiveservices.azure.com",
            "https://evil.example/a.cognitiveservices.azure.com",
            "https://.cognitiveservices.azure.com",
            "https://a.cognitiveservices.azure.com.evil.example",
        ] {
            assert!(endpoint_of(bad).is_err(), "{bad}");
        }
        apply(
            &mut cloud,
            change(json!({"service": "read", "limit": 999_999,
                "endpoint": "https://Mi-Ocr.cognitiveservices.azure.com/"})),
        )
        .unwrap();
        assert_eq!(cloud.read.limit, FREE_IMAGES);
        assert_eq!(
            cloud.read.endpoint,
            "https://mi-ocr.cognitiveservices.azure.com"
        );
    }

    #[test]
    fn al_motor_solo_llega_lo_encendido_y_nunca_al_censurar() {
        let mut cloud = Cloud::default();
        let usage = Path::new("uso.json");
        apply(
            &mut cloud,
            change(json!({"service": "translate", "key": " abc123 ", "region": "WestEurope"})),
        )
        .unwrap();
        assert!(for_engine(&cloud, usage, "translate").is_none());
        assert!(for_engine(&cloud, usage, "azure_test").is_some());
        apply(
            &mut cloud,
            change(json!({"service": "translate", "on": true})),
        )
        .unwrap();
        let sent = for_engine(&cloud, usage, "translate").unwrap();
        assert_eq!(sent["translate"]["key"], "abc123");
        assert_eq!(sent["translate"]["region"], "westeurope");
        assert!(for_engine(&cloud, usage, "censor").is_none());
        assert!(for_engine(&cloud, usage, "ocr").is_none());
        // Borrar la clave apaga el servicio.
        apply(
            &mut cloud,
            change(json!({"service": "translate", "key": ""})),
        )
        .unwrap();
        assert!(!cloud.translate.on);
    }
}
