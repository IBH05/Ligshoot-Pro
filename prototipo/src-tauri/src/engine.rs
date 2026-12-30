//! El motor de texto en Python: un proceso que se arranca al usarlo por primera vez.
//!
//! Cada mensaje es una línea JSON con `bytes`, seguida de esos bytes.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde_json::Value;

/// La primera lectura carga los modelos; más que esto es que se ha colgado.
const TIMEOUT: Duration = Duration::from_secs(120);
const MAX_BYTES: u64 = 512 * 1024 * 1024;
/// Sin uso durante este tiempo se cierra: con los modelos cargados ocupa cientos de MB.
const IDLE: Duration = Duration::from_secs(5 * 60);

pub struct Message {
    pub json: Value,
    pub data: Vec<u8>,
}

fn write_message(mut out: impl Write, mut json: Value, data: &[u8]) -> std::io::Result<()> {
    json["bytes"] = data.len().into();
    writeln!(out, "{json}")?;
    out.write_all(data)?;
    out.flush()
}

/// `None` cuando el canal se cierra entre mensajes.
fn read_message(source: &mut impl BufRead) -> Result<Option<Message>, String> {
    let mut line = String::new();
    if source.read_line(&mut line).map_err(|e| e.to_string())? == 0 {
        return Ok(None);
    }
    let json: Value = serde_json::from_str(&line).map_err(|e| e.to_string())?;
    let size = json["bytes"].as_u64().unwrap_or(0);
    if size > MAX_BYTES {
        return Err("Respuesta demasiado grande".into());
    }
    let mut data = vec![0; size as usize];
    source.read_exact(&mut data).map_err(|e| e.to_string())?;
    Ok(Some(Message { json, data }))
}

/// `motor\motor.exe` junto a la app; en desarrollo, el script con Python.
fn command() -> Result<Command, String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let packed = exe.with_file_name("motor").join("motor.exe");
    if packed.is_file() {
        return Ok(Command::new(packed));
    }
    let script = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../motor/motor.py");
    if cfg!(debug_assertions) && script.is_file() {
        let mut command = Command::new("python");
        command.arg(script);
        return Ok(command);
    }
    Err("Falta el motor de texto: la carpeta «motor» debe estar junto al programa".into())
}

pub struct Engine {
    child: Child,
    input: ChildStdin,
    answers: Receiver<Result<Message, String>>,
}

impl Engine {
    pub fn start() -> Result<Engine, String> {
        let mut command = command()?;
        command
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
            .map_err(|e| format!("No se pudo abrir el motor de texto: {e}"))?;
        let input = child.stdin.take().ok_or("Sin entrada")?;
        let mut output = BufReader::new(child.stdout.take().ok_or("Sin salida")?);
        let (sender, answers) = mpsc::channel();
        std::thread::spawn(move || loop {
            let answer = match read_message(&mut output) {
                Ok(Some(message)) => Ok(message),
                Ok(None) => break,
                Err(error) => Err(error),
            };
            let broken = answer.is_err();
            if sender.send(answer).is_err() || broken {
                break;
            }
        });
        Ok(Engine {
            child,
            input,
            answers,
        })
    }

    /// Un error aquí deja el canal inservible: hay que descartar el motor.
    /// Los avances (`partial`) pasan por `advance` hasta que llega la respuesta.
    pub fn ask(
        &mut self,
        json: Value,
        data: &[u8],
        advance: &dyn Fn(Message),
    ) -> Result<Message, String> {
        write_message(&mut self.input, json, data)
            .map_err(|e| format!("El motor de texto se cerró: {e}"))?;
        last_answer(&self.answers, advance)
    }
}

fn last_answer(
    answers: &Receiver<Result<Message, String>>,
    advance: &dyn Fn(Message),
) -> Result<Message, String> {
    loop {
        let message = answers
            .recv_timeout(TIMEOUT)
            .map_err(|_| "El motor de texto no responde".to_owned())??;
        if message.json["partial"] != true {
            return Ok(message);
        }
        advance(message);
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// El motor abierto, si lo hay, y cuándo se usó por última vez.
#[derive(Default)]
pub struct Shared(Mutex<Option<(Engine, Instant)>>);

impl Shared {
    /// Lo arranca si hace falta. Las peticiones van de una en una.
    pub fn ask(
        &self,
        json: Value,
        data: &[u8],
        advance: &dyn Fn(Message),
    ) -> Result<Message, String> {
        let mut slot = self.0.lock().unwrap_or_else(|p| p.into_inner());
        let mut engine = match slot.take() {
            Some((engine, _)) => engine,
            None => Engine::start()?,
        };
        // Si falla no se guarda: la próxima petición abre uno nuevo.
        let answer = engine.ask(json, data, advance)?;
        *slot = Some((engine, Instant::now()));
        Ok(answer)
    }

    /// Lo cierra si lleva `limit` sin peticiones y no está descargando nada.
    pub fn close_if_idle(&self, limit: Duration) {
        // Ocupado significa en uso: se mirará en la siguiente vuelta.
        let Ok(mut slot) = self.0.try_lock() else {
            return;
        };
        if !matches!(&*slot, Some((_, used)) if used.elapsed() >= limit) {
            return;
        }
        let Some((mut engine, _)) = slot.take() else {
            return;
        };
        match engine.ask(serde_json::json!({"cmd": "status"}), &[], &|_| ()) {
            Ok(answer) if answer.json["target"].is_string() => {
                *slot = Some((engine, Instant::now()));
            }
            _ => {} // al soltarlo se cierra el proceso
        }
    }
}

/// Cinco minutos; las pruebas lo acortan con `QUICKSNAP_ENGINE_IDLE_SECS`.
pub fn idle_limit() -> Duration {
    std::env::var("QUICKSNAP_ENGINE_IDLE_SECS")
        .ok()
        .and_then(|value| value.parse().ok())
        .map_or(IDLE, Duration::from_secs)
}

/// Una sola respuesta binaria para la interfaz: longitud, JSON y datos.
pub fn pack(message: &Message) -> Vec<u8> {
    let json = message.json.to_string();
    let mut out = Vec::with_capacity(4 + json.len() + message.data.len());
    out.extend_from_slice(&(json.len() as u32).to_le_bytes());
    out.extend_from_slice(json.as_bytes());
    out.extend_from_slice(&message.data);
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn messages_survive_the_channel_with_binary_data() {
        let mut wire = Vec::new();
        write_message(&mut wire, json!({"cmd": "ocr"}), &[10, 0, 255]).unwrap();
        write_message(&mut wire, json!({"cmd": "ping"}), &[]).unwrap();
        let mut source = BufReader::new(&wire[..]);
        let first = read_message(&mut source).unwrap().unwrap();
        assert_eq!(first.json["cmd"], "ocr");
        assert_eq!(first.data, [10, 0, 255]);
        assert_eq!(
            read_message(&mut source).unwrap().unwrap().json["cmd"],
            "ping"
        );
        assert!(read_message(&mut source).unwrap().is_none());
    }

    #[test]
    fn progress_arrives_before_the_answer() {
        let (sender, answers) = mpsc::channel();
        for json in [
            json!({"partial": true, "done": 1}),
            json!({"partial": true, "done": 2}),
            json!({"ok": true}),
        ] {
            sender.send(Ok(Message { json, data: vec![] })).unwrap();
        }
        let seen = std::cell::RefCell::new(Vec::new());
        let answer = last_answer(&answers, &|m| {
            seen.borrow_mut().push(m.json["done"].clone())
        });
        assert_eq!(answer.unwrap().json["ok"], true);
        assert_eq!(*seen.borrow(), [json!(1), json!(2)]);
    }

    #[test]
    fn a_cut_message_is_an_error() {
        let mut source = BufReader::new(&b"{\"bytes\": 9}\nabc"[..]);
        assert!(read_message(&mut source).is_err());
    }

    #[test]
    fn packs_json_before_data() {
        let packed = pack(&Message {
            json: json!({"ok": true}),
            data: vec![7],
        });
        let length = u32::from_le_bytes(packed[..4].try_into().unwrap()) as usize;
        assert_eq!(&packed[4..4 + length], br#"{"ok":true}"#);
        assert_eq!(&packed[4 + length..], [7]);
    }
}
