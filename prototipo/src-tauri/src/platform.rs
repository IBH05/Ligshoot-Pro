//! Lo que depende de Windows: capturar, leer el cursor y medir la memoria.

use crate::frame::Frame;
use crate::selection::Rect;

#[cfg(windows)]
mod system {
    use super::*;
    use windows::Win32::Foundation::{CloseHandle, POINT};
    use windows::Win32::Graphics::Gdi::*;
    use windows::Win32::System::Diagnostics::ToolHelp::*;
    use windows::Win32::System::ProcessStatus::*;
    use windows::Win32::System::Threading::*;
    use windows::Win32::UI::WindowsAndMessaging::GetCursorPos;

    pub fn cursor() -> (i32, i32) {
        let mut point = POINT::default();
        unsafe {
            let _ = GetCursorPos(&mut point);
        }
        (point.x, point.y)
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

    pub fn grab(_area: Rect) -> Result<Frame, String> {
        Err("La captura solo está disponible en Windows".into())
    }

    pub fn memory_mb() -> Option<u64> {
        None
    }
}

pub use system::{cursor, grab, memory_mb};
