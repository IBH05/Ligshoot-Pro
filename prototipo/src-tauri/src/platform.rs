//! Lo que depende de Windows: capturar, leer el cursor y medir la memoria.

use crate::frame::Frame;
use crate::selection::Rect;

#[cfg(windows)]
mod system {
    use super::*;
    use windows::core::BOOL;
    use windows::Win32::Foundation::{CloseHandle, HWND, LPARAM, POINT, RECT};
    use windows::Win32::Graphics::Dwm::*;
    use windows::Win32::Graphics::Gdi::*;
    use windows::Win32::System::Diagnostics::ToolHelp::*;
    use windows::Win32::System::ProcessStatus::*;
    use windows::Win32::System::Threading::*;
    use windows::Win32::UI::WindowsAndMessaging::*;

    pub fn cursor() -> (i32, i32) {
        let mut point = POINT::default();
        unsafe {
            let _ = GetCursorPos(&mut point);
        }
        (point.x, point.y)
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

    pub fn set_cursor(_point: (i32, i32)) {}

    pub fn windows() -> Vec<Rect> {
        Vec::new()
    }

    pub fn grab(_area: Rect) -> Result<Frame, String> {
        Err("La captura solo está disponible en Windows".into())
    }

    pub fn memory_mb() -> Option<u64> {
        None
    }

    pub fn starts_with_system(_arg: &str) -> bool {
        false
    }

    pub fn set_start_with_system(_arg: &str, _wanted: bool) -> Result<(), String> {
        Err("Solo disponible en Windows".into())
    }
}

pub use system::{
    cursor, grab, memory_mb, set_cursor, set_start_with_system, starts_with_system, windows,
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
