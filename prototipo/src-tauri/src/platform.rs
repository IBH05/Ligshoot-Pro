//! Lo que depende de Windows: capturar, leer el cursor y medir la memoria.

use crate::frame::Frame;
use crate::selection::Rect;

#[cfg(windows)]
mod system {
    use super::*;
    use windows::core::BOOL;
    use windows::Win32::Foundation::{CloseHandle, HWND, LPARAM, POINT, RECT};
    use windows::Win32::Foundation::{GlobalFree, HANDLE, HGLOBAL};
    use windows::Win32::Graphics::Dwm::*;
    use windows::Win32::Graphics::Gdi::*;
    use windows::Win32::System::DataExchange::*;
    use windows::Win32::System::Diagnostics::Debug::MessageBeep;
    use windows::Win32::System::Diagnostics::ToolHelp::*;
    use windows::Win32::System::Memory::*;
    use windows::Win32::System::ProcessStatus::*;
    use windows::Win32::System::Threading::*;
    use windows::Win32::UI::Input::KeyboardAndMouse::*;
    use windows::Win32::UI::WindowsAndMessaging::*;

    pub fn cursor() -> (i32, i32) {
        let mut point = POINT::default();
        unsafe {
            let _ = GetCursorPos(&mut point);
        }
        (point.x, point.y)
    }

    pub fn foreground_window() -> isize {
        // SAFETY: no toma punteros.
        unsafe { GetForegroundWindow() }.0 as isize
    }

    pub fn focus(window: isize) {
        // SAFETY: con un identificador que ya no vale, Windows no hace nada.
        unsafe {
            let _ = SetForegroundWindow(HWND(window as *mut _));
        }
    }

    pub fn class_name(window: isize) -> String {
        let mut class = [0u16; 64];
        // SAFETY: el búfer es local y la llamada respeta su tamaño.
        let length = unsafe { GetClassNameW(HWND(window as *mut _), &mut class) }.max(0) as usize;
        String::from_utf16_lossy(&class[..length])
    }

    /// La consola clásica o Windows Terminal.
    pub fn is_console(window: isize) -> bool {
        matches!(
            class_name(window).as_str(),
            "ConsoleWindowClass" | "CASCADIA_HOSTING_WINDOW_CLASS"
        )
    }

    /// Espera a que se suelte el atajo, para no mezclarlo con lo que se envía.
    pub fn wait_keys_released() {
        let held = |key: VIRTUAL_KEY| {
            // SAFETY: solo consulta el estado de una tecla.
            unsafe { GetAsyncKeyState(i32::from(key.0)) < 0 }
        };
        let start = std::time::Instant::now();
        while [VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN]
            .into_iter()
            .any(held)
            && start.elapsed().as_millis() < 1500
        {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
    }

    /// Envía pulsaciones y sueltas (código de tecla virtual, suelta) a la ventana de delante.
    fn send(strokes: &[(u16, bool)]) -> Result<(), String> {
        let keys: Vec<INPUT> = strokes
            .iter()
            .map(|&(code, up)| {
                let mut flags = KEYBD_EVENT_FLAGS::default();
                if up {
                    flags |= KEYEVENTF_KEYUP;
                }
                // Las de desplazamiento (RePág a Abajo) son «extendidas»: sin esto,
                // con Bloq Num, Mayús+Inicio no selecciona.
                if (VK_PRIOR.0..=VK_DOWN.0).contains(&code) {
                    flags |= KEYEVENTF_EXTENDEDKEY;
                }
                INPUT {
                    r#type: INPUT_KEYBOARD,
                    Anonymous: INPUT_0 {
                        ki: KEYBDINPUT {
                            wVk: VIRTUAL_KEY(code),
                            dwFlags: flags,
                            ..Default::default()
                        },
                    },
                }
            })
            .collect();
        // SAFETY: el vector vive durante la llamada y el tamaño es el de INPUT.
        let sent = unsafe { SendInput(&keys, size_of::<INPUT>() as i32) };
        if sent as usize == keys.len() {
            Ok(())
        } else {
            Err("Windows no dejó enviar las teclas a ese programa".into())
        }
    }

    /// Pulsa una combinación.
    pub fn press(chord: &[u16]) -> Result<(), String> {
        let down = chord.iter().map(|&code| (code, false));
        let up = chord.iter().rev().map(|&code| (code, true));
        send(&down.chain(up).collect::<Vec<_>>())
    }

    /// Soltar Alt sin nada en medio abre el menú del programa de delante (en el
    /// Bloc de notas se traga el Ctrl+C que viene después). Una tecla sin
    /// asignar, pulsada mientras sigue abajo, lo evita.
    pub fn mask_menu_key() {
        let _ = press(&[0xE8]);
    }

    /// Pulsa `key` varias veces con `held` mantenida.
    pub fn press_times(held: u16, key: u16, times: usize) -> Result<(), String> {
        let mut strokes = vec![(held, false)];
        for _ in 0..times {
            strokes.extend([(key, false), (key, true)]);
        }
        strokes.push((held, true));
        send(&strokes)
    }

    /// Todo lo que había en el portapapeles (texto con formato, archivos, imágenes…).
    pub struct Clipboard(Vec<(u32, Vec<u8>)>);

    /// Más que esto no se guarda: no vale la pena duplicarlo en memoria.
    const CLIPBOARD_LIMIT: usize = 256 * 1024 * 1024;

    /// Abre el portapapeles, que otro programa puede tener ocupado un momento.
    fn open_clipboard(owner: Option<HWND>) -> Result<(), String> {
        for _ in 0..20 {
            // SAFETY: sin punteros; quien llama lo cierra.
            if unsafe { OpenClipboard(owner) }.is_ok() {
                return Ok(());
            }
            std::thread::sleep(std::time::Duration::from_millis(15));
        }
        Err("El portapapeles está ocupado".into())
    }

    /// Los formatos que no son un bloque de memoria no se pueden copiar así;
    /// Windows los rehace a partir de los demás (CF_BITMAP sale de CF_DIB).
    fn copyable(format: u32) -> bool {
        !matches!(
            format,
            2 | 3 | 9 | 14 | 0x80 | 0x82 | 0x83 | 0x8E | 0x300..=0x3FF
        )
    }

    pub fn save_clipboard() -> Result<Clipboard, String> {
        open_clipboard(None)?;
        let mut saved = Vec::new();
        let mut total = 0;
        // SAFETY: con el portapapeles abierto, cada bloque vale hasta cerrarlo y
        // se copia sin pasar de su tamaño.
        unsafe {
            let mut format = EnumClipboardFormats(0);
            while format != 0 {
                if copyable(format) {
                    if let Ok(handle) = GetClipboardData(format) {
                        let block = HGLOBAL(handle.0);
                        let size = GlobalSize(block);
                        if size > 0 && total + size <= CLIPBOARD_LIMIT {
                            let data = GlobalLock(block);
                            if !data.is_null() {
                                let bytes = std::slice::from_raw_parts(data.cast::<u8>(), size);
                                saved.push((format, bytes.to_vec()));
                                total += size;
                                let _ = GlobalUnlock(block);
                            }
                        }
                    }
                }
                format = EnumClipboardFormats(format);
            }
            let _ = CloseClipboard();
        }
        Ok(Clipboard(saved))
    }

    unsafe fn put(format: u32, bytes: &[u8]) -> windows::core::Result<()> {
        let block = GlobalAlloc(GMEM_MOVEABLE, bytes.len())?;
        let data = GlobalLock(block);
        if data.is_null() {
            let _ = GlobalFree(Some(block));
            return Err(windows::core::Error::from_win32());
        }
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), data.cast::<u8>(), bytes.len());
        let _ = GlobalUnlock(block);
        // Si lo acepta, el bloque pasa a ser de Windows.
        if let Err(error) = SetClipboardData(format, Some(HANDLE(block.0))) {
            let _ = GlobalFree(Some(block));
            return Err(error);
        }
        Ok(())
    }

    /// Lo deja como estaba, sin añadirlo otra vez al historial de Windows.
    pub fn restore_clipboard(saved: &Clipboard) -> Result<(), String> {
        // Con una ventana dueña: sin ella, Windows puede rechazar los datos.
        // SAFETY: ventana invisible de una clase del sistema, que se destruye abajo.
        let owner = unsafe {
            CreateWindowExW(
                WINDOW_EX_STYLE::default(),
                windows::core::w!("STATIC"),
                None,
                WINDOW_STYLE::default(),
                0,
                0,
                0,
                0,
                Some(HWND_MESSAGE),
                None,
                None,
                None,
            )
        }
        .map_err(|e| e.to_string())?;
        let done = open_clipboard(Some(owner)).and_then(|()| {
            // SAFETY: portapapeles abierto por `owner`.
            unsafe {
                let done = EmptyClipboard().and_then(|()| {
                    for (format, bytes) in &saved.0 {
                        put(*format, bytes)?;
                    }
                    if !saved.0.is_empty() {
                        let skip = RegisterClipboardFormatW(windows::core::w!(
                            "ExcludeClipboardContentFromMonitorProcessing"
                        ));
                        put(skip, &[0])?;
                    }
                    Ok(())
                });
                let _ = CloseClipboard();
                done.map_err(|e| e.to_string())
            }
        });
        // SAFETY: la ventana es de este hilo.
        unsafe {
            let _ = DestroyWindow(owner);
        }
        done
    }

    /// El sonido de aviso de Windows.
    pub fn beep() {
        // SAFETY: sin punteros.
        unsafe {
            let _ = MessageBeep(MB_ICONWARNING);
        }
    }

    pub fn set_cursor((x, y): (i32, i32)) {
        unsafe {
            let _ = SetCursorPos(x, y);
        }
    }

    /// Las ventanas a la vista, de arriba abajo.
    pub fn windows() -> Vec<Rect> {
        unsafe extern "system" fn collect(window: HWND, found: LPARAM) -> BOOL {
            // SAFETY: `found` es el vector de abajo, vivo mientras dura la llamada.
            let found = unsafe { &mut *(found.0 as *mut Vec<Rect>) };
            if let Some(rect) = unsafe { visible_rect(window) } {
                found.push(rect);
            }
            true.into()
        }

        let mut found: Vec<Rect> = Vec::new();
        let target = LPARAM(&mut found as *mut _ as isize);
        unsafe {
            let _ = EnumWindows(Some(collect), target);
        }
        found
    }

    unsafe fn visible_rect(window: HWND) -> Option<Rect> {
        if !IsWindowVisible(window).as_bool() || IsIconic(window).as_bool() {
            return None;
        }
        // Las de otros escritorios virtuales y las apps suspendidas.
        let mut cloaked = 0u32;
        let _ = DwmGetWindowAttribute(
            window,
            DWMWA_CLOAKED,
            (&mut cloaked as *mut u32).cast(),
            size_of::<u32>() as u32,
        );
        // Las que dejan pasar el ratón (superposiciones) no se pueden pinchar.
        let style = GetWindowLongW(window, GWL_EXSTYLE) as u32;
        if cloaked != 0 || style & WS_EX_TRANSPARENT.0 != 0 {
            return None;
        }
        let mut class = [0u16; 64];
        let length = GetClassNameW(window, &mut class).max(0) as usize;
        let class = String::from_utf16_lossy(&class[..length]);
        if class == "Progman" || class == "WorkerW" {
            return None; // el escritorio: ahí se elige el monitor
        }
        // Sin la sombra invisible de Windows 10/11.
        let mut frame = RECT::default();
        let framed = DwmGetWindowAttribute(
            window,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            (&mut frame as *mut RECT).cast(),
            size_of::<RECT>() as u32,
        );
        if framed.is_err() {
            GetWindowRect(window, &mut frame).ok()?;
        }
        let rect = Rect {
            x: frame.left,
            y: frame.top,
            width: frame.right - frame.left,
            height: frame.bottom - frame.top,
        };
        (rect.width > 24 && rect.height > 24).then_some(rect)
    }

    /// Copia del escritorio con GDI, igual que hace hoy `mss` en la app actual.
    pub fn grab(area: Rect) -> Result<Frame, String> {
        let info = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: area.width,
                biHeight: -area.height,
                biPlanes: 1,
                biBitCount: 32,
                ..Default::default()
            },
            ..Default::default()
        };
        let mut bgra = vec![0u8; area.width as usize * area.height as usize * 4];
        // SAFETY: cada recurso GDI se libera antes de salir y el búfer mide
        // exactamente ancho × alto × 4, lo que pide la cabecera.
        unsafe {
            let screen = GetDC(None);
            let memory = CreateCompatibleDC(Some(screen));
            let bitmap = CreateCompatibleBitmap(screen, area.width, area.height);
            let previous = SelectObject(memory, bitmap.into());
            let copied = BitBlt(
                memory,
                0,
                0,
                area.width,
                area.height,
                Some(screen),
                area.x,
                area.y,
                SRCCOPY | CAPTUREBLT,
            );
            SelectObject(memory, previous);
            let lines = GetDIBits(
                memory,
                bitmap,
                0,
                area.height as u32,
                Some(bgra.as_mut_ptr().cast()),
                &mut info.clone(),
                DIB_RGB_COLORS,
            );
            let _ = DeleteObject(bitmap.into());
            let _ = DeleteDC(memory);
            ReleaseDC(None, screen);
            copied.map_err(|e| format!("No se pudo copiar la pantalla: {e}"))?;
            if lines != area.height {
                return Err("No se pudo leer la copia de la pantalla".into());
            }
        }
        Ok(Frame { rect: area, bgra })
    }

    /// Solo para este usuario, aunque la app corra como administrador (la
    /// librería, por sí sola, lo apuntaría entonces para todo el equipo).
    fn launcher(arg: &str) -> Result<auto_launch::AutoLaunch, String> {
        let exe = std::env::current_exe().map_err(|e| e.to_string())?;
        Ok(auto_launch::AutoLaunch::new(
            "QuickSnap Prototipo",
            &exe.display().to_string(),
            auto_launch::WindowsEnableMode::CurrentUser,
            &[arg],
        ))
    }

    pub fn starts_with_system(arg: &str) -> bool {
        launcher(arg).is_ok_and(|l| l.is_enabled().unwrap_or(false))
    }

    pub fn set_start_with_system(arg: &str, wanted: bool) -> Result<(), String> {
        let launcher = launcher(arg)?;
        let result = if wanted {
            launcher.enable()
        } else {
            launcher.disable()
        };
        result.map_err(|e| format!("No se pudo cambiar el arranque con Windows: {e}"))
    }

    /// Memoria privada de este proceso y sus hijos (WebView2), en MB.
    pub fn memory_mb() -> Option<u64> {
        unsafe {
            let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0).ok()?;
            let mut entry = PROCESSENTRY32W {
                dwSize: std::mem::size_of::<PROCESSENTRY32W>() as u32,
                ..Default::default()
            };
            let mut processes = Vec::new();
            let mut more = Process32FirstW(snapshot, &mut entry).is_ok();
            while more {
                processes.push((entry.th32ProcessID, entry.th32ParentProcessID));
                more = Process32NextW(snapshot, &mut entry).is_ok();
            }
            let _ = CloseHandle(snapshot);

            let mut family = vec![std::process::id()];
            let mut next = 0;
            while next < family.len() {
                let parent = family[next];
                for &(pid, of) in &processes {
                    if of == parent && !family.contains(&pid) {
                        family.push(pid);
                    }
                }
                next += 1;
            }

            let mut total = 0u64;
            for pid in family {
                let Ok(process) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) else {
                    continue;
                };
                let mut counters = PROCESS_MEMORY_COUNTERS_EX::default();
                let size = std::mem::size_of::<PROCESS_MEMORY_COUNTERS_EX>() as u32;
                let pointer = std::ptr::from_mut(&mut counters).cast();
                if GetProcessMemoryInfo(process, pointer, size).is_ok() {
                    total += counters.PrivateUsage as u64;
                }
                let _ = CloseHandle(process);
            }
            Some(total / (1024 * 1024))
        }
    }
}

/// Fuera de Windows solo hace falta que compile y pasen las pruebas.
#[cfg(not(windows))]
mod system {
    use super::*;

    pub fn cursor() -> (i32, i32) {
        (0, 0)
    }

    pub struct Clipboard;

    pub fn save_clipboard() -> Result<Clipboard, String> {
        Err("Solo en Windows".into())
    }

    pub fn restore_clipboard(_saved: &Clipboard) -> Result<(), String> {
        Ok(())
    }

    pub fn beep() {}

    pub fn set_cursor(_point: (i32, i32)) {}

    pub fn foreground_window() -> isize {
        0
    }

    pub fn focus(_window: isize) {}

    pub fn class_name(_window: isize) -> String {
        String::new()
    }

    pub fn is_console(_window: isize) -> bool {
        false
    }

    pub fn wait_keys_released() {}

    pub fn press_times(_held: u16, _key: u16, _times: usize) -> Result<(), String> {
        Err("Solo en Windows".into())
    }

    pub fn press(_chord: &[u16]) -> Result<(), String> {
        Err("Solo en Windows".into())
    }

    pub fn windows() -> Vec<Rect> {
        Vec::new()
    }

    pub fn grab(_area: Rect) -> Result<Frame, String> {
        Err("La captura solo está disponible en Windows".into())
    }

    pub fn memory_mb() -> Option<u64> {
        None
    }

    pub fn mask_menu_key() {}

    pub fn starts_with_system(_arg: &str) -> bool {
        false
    }

    pub fn set_start_with_system(_arg: &str, _wanted: bool) -> Result<(), String> {
        Err("Solo disponible en Windows".into())
    }
}

pub use system::{
    beep, class_name, cursor, focus, foreground_window, grab, is_console, mask_menu_key, memory_mb,
    press, press_times, restore_clipboard, save_clipboard, set_cursor, set_start_with_system,
    starts_with_system, wait_keys_released, windows, Clipboard,
};

/// Cifra o descifra con la cuenta de Windows (DPAPI): el archivo copiado a otro
/// usuario u otro equipo no sirve.
#[cfg(windows)]
pub fn protect(data: &[u8], seal: bool) -> Result<Vec<u8>, String> {
    use windows::Win32::Foundation::{LocalFree, HLOCAL};
    use windows::Win32::Security::Cryptography::{
        CryptProtectData, CryptUnprotectData, CRYPTPROTECT_UI_FORBIDDEN, CRYPT_INTEGER_BLOB,
    };
    let input = CRYPT_INTEGER_BLOB {
        cbData: data.len() as u32,
        pbData: data.as_ptr() as *mut u8,
    };
    let mut output = CRYPT_INTEGER_BLOB::default();
    // Seguro: `input` vive durante la llamada, que no lo modifica; lo que
    // devuelve en `output` se copia y se libera con LocalFree.
    unsafe {
        let flags = CRYPTPROTECT_UI_FORBIDDEN;
        if seal {
            CryptProtectData(&input, None, None, None, None, flags, &mut output)
        } else {
            CryptUnprotectData(&input, None, None, None, None, flags, &mut output)
        }
        .map_err(|e| format!("Windows no pudo proteger la clave: {e}"))?;
        let copy = std::slice::from_raw_parts(output.pbData, output.cbData as usize).to_vec();
        let _ = LocalFree(Some(HLOCAL(output.pbData.cast())));
        Ok(copy)
    }
}
