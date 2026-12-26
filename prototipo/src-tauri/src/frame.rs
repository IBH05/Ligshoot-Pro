//! La imagen capturada: BGRA de arriba abajo, recorte y formatos de salida.

use crate::selection::Rect;

pub struct Frame {
    /// Posición en el escritorio virtual y tamaño.
    pub rect: Rect,
    pub bgra: Vec<u8>,
}

impl Frame {
    /// `None` si los datos no miden exactamente `width` × `height` píxeles.
    pub fn from_rgba(width: i32, height: i32, rgba: &[u8]) -> Option<Frame> {
        let length = usize::try_from(width)
            .ok()?
            .checked_mul(usize::try_from(height).ok()?)?
            .checked_mul(4)?;
        if length == 0 || rgba.len() != length {
            return None;
        }
        let mut bgra = rgba.to_vec();
        for pixel in bgra.as_chunks_mut::<4>().0 {
            pixel.swap(0, 2);
        }
        let rect = Rect {
            x: 0,
            y: 0,
            width,
            height,
        };
        Some(Frame { rect, bgra })
    }

    /// Copia la parte de `area` que cae dentro de la imagen.
    pub fn crop(&self, area: Rect) -> Option<Frame> {
        let rect = self.rect.intersect(area)?;
        let stride = self.rect.width as usize * 4;
        let start = (rect.x - self.rect.x) as usize * 4;
        let length = rect.width as usize * 4;
        let mut bgra = Vec::with_capacity(length * rect.height as usize);
        for row in (rect.y - self.rect.y) as usize..(rect.y - self.rect.y + rect.height) as usize {
            let from = row * stride + start;
            bgra.extend_from_slice(&self.bgra[from..from + length]);
        }
        Some(Frame { rect, bgra })
    }

    /// BMP sin comprimir: el navegador lo lee y no cuesta codificarlo.
    pub fn bmp(&self) -> Vec<u8> {
        const HEADER: usize = 54;
        let size = HEADER + self.bgra.len();
        let mut out = Vec::with_capacity(size);
        out.extend_from_slice(b"BM");
        out.extend_from_slice(&(size as u32).to_le_bytes());
        out.extend_from_slice(&[0; 4]);
        out.extend_from_slice(&(HEADER as u32).to_le_bytes());
        out.extend_from_slice(&40u32.to_le_bytes());
        out.extend_from_slice(&self.rect.width.to_le_bytes());
        out.extend_from_slice(&(-self.rect.height).to_le_bytes()); // de arriba abajo
        out.extend_from_slice(&1u16.to_le_bytes());
        out.extend_from_slice(&32u16.to_le_bytes());
        out.extend_from_slice(&[0; 24]); // sin compresión y campos opcionales
        out.extend_from_slice(&self.bgra);
        out
    }

    pub fn rgba(&self) -> Vec<u8> {
        let mut out = self.bgra.clone();
        for pixel in out.as_chunks_mut::<4>().0 {
            pixel.swap(0, 2);
            pixel[3] = 255; // GDI deja el canal alfa a cero
        }
        out
    }

    pub fn png(&self) -> Result<Vec<u8>, String> {
        let mut out = Vec::new();
        let mut encoder =
            png::Encoder::new(&mut out, self.rect.width as u32, self.rect.height as u32);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        let mut writer = encoder.write_header().map_err(|e| e.to_string())?;
        writer
            .write_image_data(&self.rgba())
            .map_err(|e| e.to_string())?;
        writer.finish().map_err(|e| e.to_string())?;
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 3×2 píxeles en (-1, 0); el primer byte de cada uno es su índice.
    fn sample() -> Frame {
        Frame {
            rect: Rect {
                x: -1,
                y: 0,
                width: 3,
                height: 2,
            },
            bgra: (0..6).flat_map(|i| [i, 0, 9, 0]).collect(),
        }
    }

    #[test]
    fn reads_back_rgba_only_with_the_right_size() {
        let rgba = [1, 2, 3, 255, 4, 5, 6, 255];
        assert_eq!(Frame::from_rgba(2, 1, &rgba).unwrap().rgba(), rgba);
        assert!(Frame::from_rgba(2, 2, &rgba).is_none());
        assert!(Frame::from_rgba(-2, -1, &rgba).is_none());
    }

    #[test]
    fn crops_by_desktop_coordinates() {
        let part = sample()
            .crop(Rect {
                x: 0,
                y: 1,
                width: 10,
                height: 10,
            })
            .unwrap();
        assert_eq!((part.rect.width, part.rect.height), (2, 1));
        assert_eq!(part.bgra, [4, 0, 9, 0, 5, 0, 9, 0]);
    }

    #[test]
    fn outside_the_image_is_nothing() {
        let area = Rect {
            x: 50,
            y: 50,
            width: 5,
            height: 5,
        };
        assert!(sample().crop(area).is_none());
    }

    #[test]
    fn bmp_and_rgba_keep_every_pixel() {
        let frame = sample();
        let bmp = frame.bmp();
        assert_eq!(bmp.len(), 54 + 24);
        assert_eq!(&bmp[54..], &frame.bgra[..]);
        assert_eq!(&frame.rgba()[..4], [9, 0, 0, 255]);
    }
}
