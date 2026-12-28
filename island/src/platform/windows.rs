//! Ventana por capas (transparencia por píxel) y datos del sistema.

mod system;

use std::cell::{Cell, RefCell};
use std::time::{Duration, Instant};

use ab_glyph::FontVec;
use tiny_skia::Pixmap;
use windows::core::{w, PCWSTR};
use windows::Win32::Foundation::{
    GetLastError, COLORREF, ERROR_ALREADY_EXISTS, HWND, LPARAM, LRESULT, POINT, RECT, SIZE, WPARAM,
};
use windows::Win32::Foundation::{HANDLE, WAIT_OBJECT_0};
use windows::Win32::Graphics::Gdi::{
    CreateBitmap, CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC,
    SelectObject, AC_SRC_ALPHA, AC_SRC_OVER, BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION,
    DIB_RGB_COLORS, HBITMAP, HDC,
};
use windows::Win32::System::Diagnostics::Debug::MessageBeep;
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::Threading::{
    CreateMutexW, OpenProcess, WaitForSingleObject, PROCESS_SYNCHRONIZE,
};
use windows::Win32::UI::HiDpi::{
    GetDpiForSystem, GetDpiForWindow, SetProcessDpiAwarenessContext,
    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
};
use windows::Win32::UI::Shell::{
    SHQueryUserNotificationState, Shell_NotifyIconW, NIF_ICON, NIF_MESSAGE, NIF_TIP, NIM_ADD,
    NIM_DELETE, NOTIFYICONDATAW, QUNS_BUSY, QUNS_PRESENTATION_MODE, QUNS_RUNNING_D3D_FULL_SCREEN,
};
use windows::Win32::UI::WindowsAndMessaging::*;

use crate::core::island::{Action, Island, CANVAS};
use crate::core::paint::{self, Fonts};
use crate::host::Host;

const TIMER_ID: usize = 1;
const TRAY_MESSAGE: u32 = WM_APP + 1;
const MENU_QUIT: usize = 1;
const MENU_STARTUP: usize = 2;
const MENU_CONFIG: usize = 3;
const MENU_OPEN_APP: usize = 4;
const MENU_CORRECT: usize = 7;
const MENU_SETTINGS: usize = 5;
const MENU_HIDE: usize = 6;

/// Mapa de bits de Windows sobre el que se copia lo dibujado.
struct Surface {
    dc: HDC,
    bitmap: HBITMAP,
    bits: *mut u8,
}

struct App {
    island: Island,
    fonts: Fonts,
    scale: f32,
    map: Pixmap,
    surface: Surface,
    system: system::System,
    origin: POINT,
    interval: u32,
    hidden: bool,
    last_frame: Vec<u8>,
    options: system::Options,
    checked_at: Instant,
    hidden_until: Instant,
    taskbar_created: u32,
    host: Option<(Host, HANDLE)>,
}

thread_local! {
    static MENU_OPEN: Cell<bool> = const { Cell::new(false) };
    static APP: RefCell<Option<App>> = const { RefCell::new(None) };
}

fn fail<E: std::fmt::Display>(context: &str) -> impl FnOnce(E) -> String + '_ {
    move |error| format!("{context}: {error}")
}

pub fn fatal(message: &str) {
    let text: Vec<u16> = message.encode_utf16().chain([0]).collect();
    unsafe {
        MessageBoxW(
            HWND::default(),
            PCWSTR(text.as_ptr()),
            w!("Isla"),
            MB_ICONERROR,
        );
    }
}

fn load_fonts() -> Result<Fonts, String> {
    let folder = std::env::var("WINDIR").unwrap_or_else(|_| "C:\\Windows".into()) + "\\Fonts\\";
    let read = |name: &str| std::fs::read(folder.clone() + name).map_err(fail(name));
    let regular = read("segoeui.ttf")?;
    let bold = read("seguisb.ttf").or_else(|_| read("segoeuib.ttf"))?;
    Fonts::new(regular, bold, reserve_font)
}

/// Para títulos en chino, japonés o coreano y símbolos raros.
fn reserve_font() -> Option<FontVec> {
    let folder = std::env::var("WINDIR").unwrap_or_else(|_| "C:\\Windows".into()) + "\\Fonts\\";
    ["msyh.ttc", "YuGothR.ttc", "malgun.ttf", "seguisym.ttf"]
        .iter()
        .find_map(|name| {
            let data = std::fs::read(folder.clone() + name).ok()?;
            FontVec::try_from_vec_and_index(data, 0).ok()
        })
}

unsafe fn surface(width: i32, height: i32) -> Result<Surface, String> {
    let screen = GetDC(HWND::default());
    let dc = CreateCompatibleDC(screen);
    ReleaseDC(HWND::default(), screen);
    let info = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: width,
            biHeight: -height, // de arriba abajo
            biPlanes: 1,
            biBitCount: 32,
            ..Default::default()
        },
        ..Default::default()
    };
    let mut bits = std::ptr::null_mut();
    let bitmap = CreateDIBSection(dc, &info, DIB_RGB_COLORS, &mut bits, None, 0)
        .map_err(fail("No se pudo crear el lienzo"))?;
    SelectObject(dc, bitmap);
    Ok(Surface {
        dc,
        bitmap,
        bits: bits.cast(),
    })
}

impl App {
    /// Dibuja y, solo si algo cambió, lo manda a la pantalla.
    unsafe fn render(&mut self, window: HWND) {
        paint::draw(&self.island, &self.fonts, self.scale, &mut self.map);
        if self.map.data() == self.last_frame.as_slice() {
            return;
        }
        let target = std::slice::from_raw_parts_mut(self.surface.bits, self.map.data().len());
        let source = self.map.data().as_chunks::<4>().0;
        for (out, pixel) in target.as_chunks_mut::<4>().0.iter_mut().zip(source) {
            *out = [pixel[2], pixel[1], pixel[0], pixel[3]]; // BGRA
        }
        let size = SIZE {
            cx: self.map.width() as i32,
            cy: self.map.height() as i32,
        };
        let blend = BLENDFUNCTION {
            BlendOp: AC_SRC_OVER as u8,
            BlendFlags: 0,
            SourceConstantAlpha: 255,
            AlphaFormat: AC_SRC_ALPHA as u8,
        };
        let shown = UpdateLayeredWindow(
            window,
            HDC::default(),
            Some(&self.origin),
            Some(&size),
            self.surface.dc,
            Some(&POINT::default()),
            COLORREF(0),
            Some(&blend),
            ULW_ALPHA,
        );
        // Si falló (pantalla bloqueada...), se vuelve a intentar.
        self.last_frame.clear();
        if shown.is_ok() {
            self.last_frame.extend_from_slice(self.map.data());
        }
    }

    /// Ajusta tamaño y sitio a la escala y la pantalla actuales.
    unsafe fn fit(&mut self, window: HWND) {
        let system = GetDpiForWindow(window) as f32 / 96.0;
        let scale = self.options.scale.unwrap_or(system);
        let (width, height) = canvas_size(scale);
        if scale != self.scale {
            let (Some(map), Ok(next)) = (
                Pixmap::new(width as u32, height as u32),
                surface(width, height),
            ) else {
                return;
            };
            release(&self.surface);
            (self.map, self.surface, self.scale) = (map, next, scale);
            self.last_frame.clear();
        }
        let origin = top_center(width);
        if origin != self.origin {
            self.origin = origin;
            self.last_frame.clear();
        }
    }

    /// Una vez por segundo: configuración, pantalla y quedar por encima.
    unsafe fn maintain(&mut self, window: HWND) {
        if self.checked_at.elapsed() < Duration::from_secs(1) {
            return;
        }
        self.checked_at = Instant::now();
        let options = system::options();
        if options != self.options {
            self.options = options;
            apply_affinity(window, options);
        }
        self.fit(window);
        if !self.hidden && !MENU_OPEN.get() {
            let _ = SetWindowPos(
                window,
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            );
        }
    }

    unsafe fn set_hidden(&mut self, window: HWND, hidden: bool) {
        if hidden == self.hidden {
            return;
        }
        self.hidden = hidden;
        if hidden {
            self.island.close();
        }
        let _ = ShowWindow(window, if hidden { SW_HIDE } else { SW_SHOWNOACTIVATE });
    }

    unsafe fn pointer_inside(&self) -> bool {
        let mut cursor = POINT::default();
        if GetCursorPos(&mut cursor).is_err() {
            return false;
        }
        let x = (cursor.x - self.origin.x) as f32 / self.scale;
        let y = (cursor.y - self.origin.y) as f32 / self.scale;
        let mut shape = self.island.shape();
        // Margen para que no se cierre al rozar el borde; llega hasta arriba.
        shape.x -= 6.0;
        shape.w += 12.0;
        shape.h += shape.y + 6.0;
        shape.y = 0.0;
        shape.contains(x, y)
    }

    /// Un paso: datos, animación, dibujo y cuándo volver.
    unsafe fn step(&mut self, window: HWND) {
        // Si QuickSnap se cerró (o se colgó), la isla se va con él.
        if let Some((_, process)) = &self.host {
            if WaitForSingleObject(*process, 0) == WAIT_OBJECT_0 {
                let _ = PostMessageW(window, WM_CLOSE, WPARAM(0), LPARAM(0));
                return;
            }
        }
        // No estorbar a juegos, vídeos, presentaciones ni a la captura.
        let busy = SHQueryUserNotificationState().is_ok_and(|state| {
            [
                QUNS_BUSY,
                QUNS_RUNNING_D3D_FULL_SCREEN,
                QUNS_PRESENTATION_MODE,
            ]
            .contains(&state)
        });
        let hidden = busy || Instant::now() < self.hidden_until || covered_by_foreground(window);
        self.set_hidden(window, hidden);
        self.maintain(window);
        if let Some(snapshot) = self.system.snapshot() {
            self.island.update(snapshot);
        }
        if self.island.hovered() {
            let inside = self.pointer_inside();
            self.island.pointer(inside);
        }
        if self.island.tick(Instant::now()) {
            let _ = MessageBeep(MB_ICONASTERISK);
        }
        if !self.hidden {
            self.render(window);
        }
        // Sin nada que mover, despertar poco: casi no gasta CPU.
        let interval = if self.island.animating() {
            15
        } else if self.island.hovered() {
            60
        } else {
            500
        };
        if interval != self.interval {
            self.interval = interval;
            SetTimer(window, TIMER_ID, interval, None);
        }
    }
}

fn with_app<R>(action: impl FnOnce(&mut App) -> R) -> Option<R> {
    APP.with(|cell| cell.try_borrow_mut().ok()?.as_mut().map(action))
}

unsafe fn menu(window: HWND) {
    let Ok(menu) = CreatePopupMenu() else { return };
    // La isla no toma el foco: aquí sigue delante el programa del usuario.
    let front = GetForegroundWindow();
    let host = with_app(|app| app.host.as_ref().map(|(h, _)| h.clone())).flatten();
    let startup = if system::starts_with_windows() {
        MF_CHECKED
    } else {
        MF_UNCHECKED
    };
    if host.is_some() {
        let _ = AppendMenuW(
            menu,
            MF_STRING,
            MENU_CORRECT,
            w!("Corregir texto seleccionado"),
        );
        let _ = AppendMenuW(menu, MF_STRING, MENU_OPEN_APP, w!("Abrir QuickSnap"));
        let _ = AppendMenuW(menu, MF_STRING, MENU_SETTINGS, w!("Ajustes"));
        let _ = AppendMenuW(menu, MF_STRING, MENU_HIDE, w!("Ocultar la isla"));
    } else {
        let _ = AppendMenuW(
            menu,
            MF_STRING | startup,
            MENU_STARTUP,
            w!("Iniciar con Windows"),
        );
        let _ = AppendMenuW(menu, MF_STRING, MENU_CONFIG, w!("Abrir configuración"));
        let _ = AppendMenuW(menu, MF_SEPARATOR, 0, PCWSTR::null());
        let _ = AppendMenuW(menu, MF_STRING, MENU_QUIT, w!("Salir de Isla"));
    }
    let mut cursor = POINT::default();
    let _ = GetCursorPos(&mut cursor);
    let _ = SetForegroundWindow(window); // si no, el menú no se cierra al hacer clic fuera
    MENU_OPEN.set(true);
    let choice = TrackPopupMenu(
        menu,
        TPM_RETURNCMD | TPM_NONOTIFY,
        cursor.x,
        cursor.y,
        0,
        window,
        None,
    );
    MENU_OPEN.set(false);
    let _ = DestroyMenu(menu);
    let tell = |message: &str| {
        if let Some(host) = &host {
            let _ = AllowSetForegroundWindow(host.pid);
            host.send(message);
        }
    };
    match choice.0 as usize {
        MENU_CORRECT => tell(&format!("--correct {}", front.0 as isize)),
        MENU_OPEN_APP => tell("--show"),
        MENU_SETTINGS => tell("--settings"),
        MENU_HIDE => tell("--island-off"),
        MENU_STARTUP => system::set_startup(!system::starts_with_windows()),
        MENU_CONFIG => system::open_config(),
        MENU_QUIT => {
            let _ = DestroyWindow(window);
        }
        _ => {}
    }
}

unsafe fn tray(window: HWND, add: bool) {
    let mut data = NOTIFYICONDATAW {
        cbSize: std::mem::size_of::<NOTIFYICONDATAW>() as u32,
        hWnd: window,
        uID: 1,
        uFlags: NIF_ICON | NIF_MESSAGE | NIF_TIP,
        uCallbackMessage: TRAY_MESSAGE,
        hIcon: tray_icon(),
        ..Default::default()
    };
    for (slot, unit) in data.szTip.iter_mut().zip("Isla".encode_utf16()) {
        *slot = unit;
    }
    let _ = Shell_NotifyIconW(if add { NIM_ADD } else { NIM_DELETE }, &data);
    let _ = DestroyIcon(data.hIcon); // la bandeja guarda su propia copia
}

unsafe fn tray_icon() -> HICON {
    let size = GetSystemMetrics(SM_CXSMICON).max(16);
    let fallback = || LoadIconW(None, IDI_APPLICATION).unwrap_or_default();
    let Some(map) = paint::icon(size as u32) else {
        return fallback();
    };
    let mut pixels = map.data().to_vec();
    for pixel in pixels.as_chunks_mut::<4>().0 {
        pixel.swap(0, 2); // BGRA
    }
    let color = CreateBitmap(size, size, 1, 32, Some(pixels.as_ptr().cast()));
    let mask_bits = vec![0u8; (size * size) as usize];
    let mask = CreateBitmap(size, size, 1, 1, Some(mask_bits.as_ptr().cast()));
    let info = ICONINFO {
        fIcon: true.into(),
        hbmMask: mask,
        hbmColor: color,
        ..Default::default()
    };
    let icon = CreateIconIndirect(&info).unwrap_or_else(|_| fallback());
    let _ = DeleteObject(color);
    let _ = DeleteObject(mask);
    icon
}

unsafe fn release(surface: &Surface) {
    let _ = DeleteDC(surface.dc);
    let _ = DeleteObject(surface.bitmap);
}

fn canvas_size(scale: f32) -> (i32, i32) {
    ((CANVAS.0 * scale) as i32, (CANVAS.1 * scale) as i32)
}

/// Fuera de las capturas salvo que se pida: es un adorno del sistema.
unsafe fn apply_affinity(window: HWND, options: system::Options) {
    let affinity = if options.in_captures {
        WDA_NONE
    } else {
        WDA_EXCLUDEFROMCAPTURE
    };
    let _ = SetWindowDisplayAffinity(window, affinity);
}

/// ¿La ventana activa ocupa toda la pantalla donde está la isla?
unsafe fn covered_by_foreground(island: HWND) -> bool {
    let front = GetForegroundWindow();
    if front.is_invalid() || front == island || front == GetShellWindow() {
        return false;
    }
    let mut class = [0u16; 32];
    let length = GetClassNameW(front, &mut class).max(0) as usize;
    let class = String::from_utf16_lossy(&class[..length.min(32)]);
    // El escritorio también ocupa toda la pantalla.
    if matches!(class.as_str(), "Progman" | "WorkerW") {
        return false;
    }
    // Maximizada no es pantalla completa, aunque la barra se oculte sola.
    let style = GetWindowLongW(front, GWL_STYLE) as u32;
    if IsZoomed(front).as_bool() && style & WS_CAPTION.0 == WS_CAPTION.0 {
        return false;
    }
    let mut area = RECT::default();
    if GetWindowRect(front, &mut area).is_err() {
        return false;
    }
    let (width, height) = (GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN));
    area.left <= 0 && area.top <= 0 && area.right >= width && area.bottom >= height
}

unsafe extern "system" fn procedure(
    window: HWND,
    message: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    let point = |scale: f32| {
        let x = (lparam.0 & 0xffff) as i16 as f32 / scale;
        let y = ((lparam.0 >> 16) & 0xffff) as i16 as f32 / scale;
        (x, y)
    };
    match message {
        WM_TIMER => {
            with_app(|app| app.step(window));
        }
        WM_MOUSEMOVE => {
            with_app(|app| {
                if !app.island.hovered() {
                    app.island.pointer(true);
                    app.step(window);
                }
            });
        }
        WM_LBUTTONUP => {
            with_app(|app| {
                let (x, y) = point(app.scale);
                if let Some(action) = app.island.hit(x, y) {
                    app.island.press(action);
                    if action == Action::Capture {
                        app.hidden_until = Instant::now() + Duration::from_millis(1500);
                        app.set_hidden(window, true);
                    }
                    match (&app.host, action) {
                        (Some((host, _)), Action::Capture) => {
                            // El clic fue aquí: se cede el teclado a QuickSnap.
                            let _ = AllowSetForegroundWindow(host.pid);
                            host.send("--capture");
                        }
                        _ => app.system.perform(action),
                    }
                    app.step(window);
                }
            });
        }
        WM_RBUTTONUP => menu(window),
        TRAY_MESSAGE => {
            if matches!(lparam.0 as u32, WM_RBUTTONUP | WM_LBUTTONUP) {
                menu(window);
            }
        }
        WM_DISPLAYCHANGE | WM_DPICHANGED | WM_SETTINGCHANGE => {
            with_app(|app| {
                app.fit(window);
                if !app.hidden {
                    app.render(window);
                }
            });
        }
        // No robar el foco a la aplicación en la que se escribe.
        WM_MOUSEACTIVATE => return LRESULT(MA_NOACTIVATE as isize),
        WM_DESTROY => {
            tray(window, false);
            PostQuitMessage(0);
        }
        _ => {
            // El Explorador se reinició: hay que volver a poner el icono.
            if with_app(|app| app.host.is_none() && app.taskbar_created == message) == Some(true) {
                tray(window, true);
                return LRESULT(0);
            }
            return DefWindowProcW(window, message, wparam, lparam);
        }
    }
    LRESULT(0)
}

unsafe fn top_center(width: i32) -> POINT {
    POINT {
        x: (GetSystemMetrics(SM_CXSCREEN) - width) / 2,
        y: 0,
    }
}

pub fn run(host: Option<Host>) -> Result<(), String> {
    unsafe {
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let _mutex = CreateMutexW(None, false, w!("Local\\IslaUnica"))
            .map_err(fail("No se pudo iniciar"))?;
        if GetLastError() == ERROR_ALREADY_EXISTS {
            return Ok(()); // ya está abierta
        }
        let options = system::options();
        let scale = options.scale.unwrap_or(GetDpiForSystem() as f32 / 96.0);
        let (width, height) = canvas_size(scale);
        let instance = GetModuleHandleW(None).map_err(fail("Sin módulo"))?;
        let class = WNDCLASSW {
            lpfnWndProc: Some(procedure),
            hInstance: instance.into(),
            lpszClassName: w!("Isla"),
            hCursor: LoadCursorW(None, IDC_ARROW).map_err(fail("Sin cursor"))?,
            ..Default::default()
        };
        RegisterClassW(&class);
        let origin = top_center(width);
        let window = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            w!("Isla"),
            w!("Isla"),
            WS_POPUP,
            origin.x,
            origin.y,
            width,
            height,
            None,
            None,
            instance,
            None,
        )
        .map_err(fail("No se pudo crear la ventana"))?;

        // Sin poder vigilar a quien la lanzó, mejor no quedarse huérfana.
        let host = match host {
            Some(host) => {
                let process = OpenProcess(PROCESS_SYNCHRONIZE, false, host.pid)
                    .map_err(fail("QuickSnap no está abierto"))?;
                Some((host, process))
            }
            None => None,
        };
        let standalone = host.is_none();
        let app = App {
            host,
            island: Island::new(Instant::now()),
            fonts: load_fonts()?,
            scale,
            map: Pixmap::new(width as u32, height as u32).ok_or("Tamaño no válido")?,
            surface: surface(width, height)?,
            system: system::System::start(),
            origin,
            interval: 0,
            hidden: false,
            last_frame: Vec::new(),
            options,
            checked_at: Instant::now(),
            hidden_until: Instant::now(),
            taskbar_created: RegisterWindowMessageW(w!("TaskbarCreated")),
        };
        apply_affinity(window, options);
        APP.with(|cell| *cell.borrow_mut() = Some(app));
        if standalone {
            tray(window, true); // integrada, el icono es el de QuickSnap
        }
        let _ = ShowWindow(window, SW_SHOWNOACTIVATE);
        with_app(|app| app.step(window));

        let mut message = MSG::default();
        while GetMessageW(&mut message, None, 0, 0).0 > 0 {
            let _ = TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        if let Some(app) = APP.with(|cell| cell.borrow_mut().take()) {
            release(&app.surface);
        }
    }
    Ok(())
}

/// Guarda cada estado como PNG con datos de ejemplo.
pub fn preview(folder: &str) -> Result<(), String> {
    use crate::core::island::{Action, Media, Snapshot};
    use std::time::Duration;

    let fonts = load_fonts()?;
    let scale = 2.0;
    let sample = Snapshot {
        hour: 14,
        minute: 7,
        date: "sábado, 26 de diciembre".into(),
        battery: Some(76),
        charging: false,
        cpu: 12,
        ram: 58,
        media: Some(Media {
            title: "Una canción con un nombre bastante largo para probar el recorte".into(),
            artist: "Artista de ejemplo".into(),
            playing: true,
        }),
    };
    for name in ["compacta", "aviso", "abierta", "temporizador"] {
        let start = Instant::now();
        let mut island = Island::new(start);
        island.update(sample.clone());
        match name {
            "aviso" => island.announce("Cargando · 76 %"),
            "abierta" => island.pointer(true),
            "temporizador" => {
                island.press(Action::Timer(25));
                island.pointer(true);
            }
            _ => {}
        }
        for frame in 1..=90 {
            island.tick(start + Duration::from_millis(frame * 16));
        }
        let mut map = Pixmap::new((CANVAS.0 * scale) as u32, (CANVAS.1 * scale) as u32)
            .ok_or("Tamaño no válido")?;
        paint::draw(&island, &fonts, scale, &mut map);
        let path = std::path::Path::new(folder).join(format!("{name}.png"));
        map.save_png(&path).map_err(fail("No se pudo guardar"))?;
    }
    Ok(())
}
