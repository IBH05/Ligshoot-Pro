//! Batería, CPU, memoria, lo que suena, y las acciones sobre el sistema.

use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use windows::core::{w, HSTRING, PCWSTR};
use windows::Media::Control::{
    GlobalSystemMediaTransportControlsSession as Session,
    GlobalSystemMediaTransportControlsSessionManager as Manager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
};
use windows::Win32::Foundation::{FILETIME, HWND, SYSTEMTIME};
use windows::Win32::System::Power::{GetSystemPowerStatus, SYSTEM_POWER_STATUS};
use windows::Win32::System::Registry::{
    RegDeleteKeyValueW, RegGetValueW, RegSetKeyValueW, HKEY_CURRENT_USER, REG_SZ, RRF_RT_REG_SZ,
};
use windows::Win32::System::SystemInformation::{
    GetLocalTime, GlobalMemoryStatusEx, MEMORYSTATUSEX,
};
use windows::Win32::System::Threading::GetSystemTimes;
use windows::Win32::System::WinRT::{RoInitialize, RO_INIT_MULTITHREADED};
use windows::Win32::UI::Input::KeyboardAndMouse::{
    keybd_event, KEYEVENTF_KEYUP, VIRTUAL_KEY, VK_MEDIA_NEXT_TRACK, VK_MEDIA_PLAY_PAUSE,
    VK_MEDIA_PREV_TRACK,
};
use windows::Win32::UI::Shell::ShellExecuteW;
use windows::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

use crate::core::island::{Action, Media, Snapshot};

const RUN_KEY: PCWSTR = w!("Software\\Microsoft\\Windows\\CurrentVersion\\Run");
const DAYS: [&str; 7] = [
    "domingo",
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
];
const MONTHS: [&str; 12] = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
];
/// Lo que se puede cambiar en config.txt sin reiniciar.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Options {
    /// Tamaño fijo; None = el de Windows.
    pub scale: Option<f32>,
    pub in_captures: bool,
}

pub fn options() -> Options {
    parse_options(&config_text())
}

fn parse_options(text: &str) -> Options {
    Options {
        scale: setting(text, "escala")
            .and_then(|v| v.replace(',', ".").parse::<f32>().ok())
            .filter(|v| (0.5..=3.0).contains(v)),
        in_captures: setting(text, "salir_en_capturas").is_some_and(|v| v == "si"),
    }
}

fn config_text() -> String {
    config_path()
        .and_then(|path| std::fs::read_to_string(path).ok())
        .unwrap_or_default()
}

const DEFAULT_CONFIG: &str = "# Configuración de Isla. Los cambios se aplican solos.\n\
# Programa que abre el botón «Capturar» y sus argumentos.\n\
capturar = ms-screenclip:\n\
argumentos =\n\
# Tamaño de la isla (0.5 a 3). Vacío = el de Windows.\n\
escala =\n\
# si = aparece en capturas y pantalla compartida.\n\
salir_en_capturas = no\n";

pub struct System {
    media: Arc<Mutex<Option<Media>>>,
    read_at: Option<Instant>,
    previous: (u64, u64),
}

/// Lo que suena se consulta en otro hilo: Windows puede tardar en contestar.
fn watch_media(shared: Arc<Mutex<Option<Media>>>) {
    std::thread::spawn(move || {
        unsafe {
            let _ = RoInitialize(RO_INIT_MULTITHREADED);
        }
        // Recién arrancado Windows puede no contestar: se insiste.
        let manager = loop {
            match Manager::RequestAsync().and_then(|request| request.get()) {
                Ok(manager) => break manager,
                Err(_) => std::thread::sleep(Duration::from_secs(5)),
            }
        };
        loop {
            let media = manager
                .GetCurrentSession()
                .ok()
                .and_then(|s| read_media(&s).ok());
            if let Ok(mut slot) = shared.lock() {
                *slot = media;
            }
            std::thread::sleep(Duration::from_millis(900));
        }
    });
}

fn read_media(session: &Session) -> windows::core::Result<Media> {
    let properties = session.TryGetMediaPropertiesAsync()?.get()?;
    Ok(Media {
        title: properties.Title()?.to_string(),
        artist: properties.Artist()?.to_string(),
        playing: session.GetPlaybackInfo()?.PlaybackStatus()? == Status::Playing,
    })
}

fn ticks(time: FILETIME) -> u64 {
    (u64::from(time.dwHighDateTime) << 32) | u64::from(time.dwLowDateTime)
}

impl System {
    pub fn start() -> Self {
        let media = Arc::new(Mutex::new(None));
        watch_media(media.clone());
        System {
            media,
            read_at: None,
            previous: (0, 0),
        }
    }

    /// Una lectura cada segundo como mucho.
    pub fn snapshot(&mut self) -> Option<Snapshot> {
        if self
            .read_at
            .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
        {
            return None;
        }
        self.read_at = Some(Instant::now());
        unsafe {
            let time: SYSTEMTIME = GetLocalTime();
            let mut power = SYSTEM_POWER_STATUS::default();
            // 255 = desconocido; el bit 128 indica que no hay batería.
            let battery = (GetSystemPowerStatus(&mut power).is_ok()
                && power.BatteryFlag & 128 == 0
                && power.BatteryLifePercent <= 100)
                .then_some(power.BatteryLifePercent);
            let mut memory = MEMORYSTATUSEX {
                dwLength: std::mem::size_of::<MEMORYSTATUSEX>() as u32,
                ..Default::default()
            };
            let _ = GlobalMemoryStatusEx(&mut memory);
            Some(Snapshot {
                hour: time.wHour.into(),
                minute: time.wMinute.into(),
                date: format!(
                    "{}, {} de {}",
                    DAYS[usize::from(time.wDayOfWeek) % 7],
                    time.wDay,
                    MONTHS[usize::from(time.wMonth.max(1) - 1) % 12],
                ),
                battery,
                charging: power.ACLineStatus == 1,
                cpu: self.cpu(),
                ram: memory.dwMemoryLoad as u8,
                media: self.media.lock().ok().and_then(|m| m.clone()),
            })
        }
    }

    unsafe fn cpu(&mut self) -> u8 {
        let (mut idle, mut kernel, mut user) = Default::default();
        if GetSystemTimes(Some(&mut idle), Some(&mut kernel), Some(&mut user)).is_err() {
            return 0;
        }
        let now = (ticks(idle), ticks(kernel) + ticks(user)); // kernel incluye idle
        let (idle_delta, total_delta) = (now.0 - self.previous.0, now.1 - self.previous.1);
        let first = self.previous.1 == 0;
        self.previous = now;
        if first || total_delta == 0 {
            return 0;
        }
        (100 * total_delta.saturating_sub(idle_delta) / total_delta) as u8
    }

    pub fn perform(&mut self, action: Action) {
        match action {
            Action::Previous => media_key(VK_MEDIA_PREV_TRACK),
            Action::PlayPause => media_key(VK_MEDIA_PLAY_PAUSE),
            Action::Next => media_key(VK_MEDIA_NEXT_TRACK),
            Action::Capture => capture(),
            Action::Timer(_) | Action::StopTimer => return,
        }
        self.read_at = None; // releer pronto
    }
}

fn media_key(key: VIRTUAL_KEY) {
    unsafe {
        keybd_event(key.0 as u8, 0, Default::default(), 0);
        keybd_event(key.0 as u8, 0, KEYEVENTF_KEYUP, 0);
    }
}

/// %APPDATA%\Isla\config.txt, creado la primera vez.
fn config_path() -> Option<PathBuf> {
    let folder = PathBuf::from(std::env::var_os("APPDATA")?).join("Isla");
    let path = folder.join("config.txt");
    if !path.exists() {
        std::fs::create_dir_all(&folder).ok()?;
        std::fs::write(&path, DEFAULT_CONFIG).ok()?;
    }
    Some(path)
}

fn setting(text: &str, name: &str) -> Option<String> {
    text.lines()
        .filter(|line| !line.trim_start().starts_with('#'))
        .filter_map(|line| line.split_once('='))
        .find(|(key, _)| key.trim() == name)
        .map(|(_, value)| value.trim().to_owned())
}

fn open(target: &str, arguments: &str) {
    let (target, arguments) = (HSTRING::from(target), HSTRING::from(arguments));
    unsafe {
        ShellExecuteW(
            HWND::default(),
            w!("open"),
            &target,
            &arguments,
            PCWSTR::null(),
            SW_SHOWNORMAL,
        );
    }
}

fn capture() {
    let text = config_text();
    let target = setting(&text, "capturar").filter(|v| !v.is_empty());
    open(
        target.as_deref().unwrap_or("ms-screenclip:"),
        &setting(&text, "argumentos").unwrap_or_default(),
    );
}

pub fn open_config() {
    if let Some(path) = config_path() {
        open("notepad.exe", &format!("\"{}\"", path.display()));
    }
}

pub fn starts_with_windows() -> bool {
    unsafe {
        RegGetValueW(
            HKEY_CURRENT_USER,
            RUN_KEY,
            w!("Isla"),
            RRF_RT_REG_SZ,
            None,
            None,
            None,
        )
        .is_ok()
    }
}

pub fn set_startup(enabled: bool) {
    unsafe {
        if !enabled {
            let _ = RegDeleteKeyValueW(HKEY_CURRENT_USER, RUN_KEY, w!("Isla"));
            return;
        }
        let Ok(exe) = std::env::current_exe() else {
            return;
        };
        let value: Vec<u16> = format!("\"{}\"", exe.display())
            .encode_utf16()
            .chain([0])
            .collect();
        let _ = RegSetKeyValueW(
            HKEY_CURRENT_USER,
            RUN_KEY,
            w!("Isla"),
            REG_SZ.0,
            Some(value.as_ptr().cast()),
            (value.len() * 2) as u32,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::{parse_options, setting};

    #[test]
    fn reads_values_and_ignores_comments() {
        let text = "# capturar = no\ncapturar = C:\\a b\\x.exe\nargumentos = --capture\n";
        assert_eq!(setting(text, "capturar").as_deref(), Some("C:\\a b\\x.exe"));
        assert_eq!(setting(text, "argumentos").as_deref(), Some("--capture"));
        assert_eq!(setting(text, "nada"), None);
    }

    #[test]
    fn options_reject_nonsense() {
        let options = parse_options("escala = 1,5\nsalir_en_capturas = si\n");
        assert_eq!(options.scale, Some(1.5));
        assert!(options.in_captures);
        for text in ["", "escala = 40", "escala = grande", "escala ="] {
            assert_eq!(parse_options(text).scale, None);
            assert!(!parse_options(text).in_captures);
        }
    }
}
