//! La imagen capturada: BGRA de arriba abajo, recorte y formatos de salida.

use crate::selection::Rect;

#[derive(Clone)]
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

    /// Tapa `area` (en las coordenadas de `rect`) para siempre, con el color
    /// del bloque de censura.
    pub fn black_out(&mut self, area: Rect) {
        let Some(area) = self.rect.intersect(area) else {
            return;
        };
        let width = self.rect.width as usize;
        for y in area.y..area.y + area.height {
            let from = ((y - self.rect.y) as usize * width + (area.x - self.rect.x) as usize) * 4;
            for pixel in self.bgra[from..from + area.width as usize * 4]
                .as_chunks_mut::<4>()
                .0
            {
                *pixel = [0x11, 0x11, 0x11, 0xff];
            }
        }
    }

    /// El color `#rrggbb` de un punto del escritorio.
    pub fn color_at(&self, (x, y): (i32, i32)) -> Option<String> {
        if !self.rect.contains((x, y)) {
            return None;
        }
        let at = ((y - self.rect.y) as usize * self.rect.width as usize
            + (x - self.rect.x) as usize)
            * 4;
        let pixel = &self.bgra[at..at + 3];
        Some(format!("#{:02x}{:02x}{:02x}", pixel[2], pixel[1], pixel[0]))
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

    /// Lee un PNG RGBA de 8 bits, que es como se guardan aquí.
    pub fn from_png(data: &[u8]) -> Option<Frame> {
        let mut reader = png::Decoder::new(data).read_info().ok()?;
        let mut rgba = vec![0; reader.output_buffer_size()];
        let info = reader.next_frame(&mut rgba).ok()?;
        if info.color_type != png::ColorType::Rgba || info.bit_depth != png::BitDepth::Eight {
            return None;
        }
        rgba.truncate(info.buffer_size());
        Frame::from_rgba(info.width as i32, info.height as i32, &rgba)
    }

    /// Copia reducida (promediando) para que no pase de `limit` de lado.
    pub fn thumbnail(&self, limit: i32) -> Frame {
        let (width, height) = (self.rect.width, self.rect.height);
        let long = width.max(height).max(limit);
        let small = |side: i32| (side * limit / long).max(1);
        let rect = Rect {
            x: 0,
            y: 0,
            width: small(width),
            height: small(height),
        };
        let span = |i: i32, from: i32, to: i32| {
            let start = (i as i64 * from as i64 / to as i64) as usize;
            let end = ((i + 1) as i64 * from as i64 / to as i64) as usize;
            start..end.max(start + 1)
        };
        let mut bgra = Vec::with_capacity((rect.width * rect.height * 4) as usize);
        for y in 0..rect.height {
            for x in 0..rect.width {
                let (columns, rows) = (span(x, width, rect.width), span(y, height, rect.height));
                let count = (columns.len() * rows.len()) as u32;
                let mut sum = [0u32; 4];
                for row in rows {
                    let line = row * width as usize;
                    for column in columns.clone() {
                        let at = (line + column) * 4;
                        for (total, value) in sum.iter_mut().zip(&self.bgra[at..at + 4]) {
                            *total += u32::from(*value);
                        }
                    }
                }
                bgra.extend(sum.map(|total| (total / count) as u8));
            }
        }
        Frame { rect, bgra }
    }

    pub fn png(&self) -> Result<Vec<u8>, String> {
        let mut out = Vec::new();
        let mut encoder =
            png::Encoder::new(&mut out, self.rect.width as u32, self.rect.height as u32);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        encoder.set_compression(png::Compression::Fast);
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

    #[test]
    fn tapa_solo_la_zona_y_sin_salirse() {
        let mut frame = sample();
        let before = frame.bgra.clone();
        frame.black_out(Rect {
            x: 1,
            y: 1,
            width: 50,
            height: 50,
        });
        assert_eq!(frame.color_at((1, 1)).as_deref(), Some("#111111"));
        assert_eq!(frame.bgra[..20], before[..20]);
    }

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
    fn a_png_comes_back_and_thumbnails_average() {
        let rgba = [0, 0, 0, 255, 100, 200, 50, 255];
        let frame = Frame::from_rgba(2, 1, &rgba).unwrap();
        assert_eq!(Frame::from_png(&frame.png().unwrap()).unwrap().rgba(), rgba);
        assert!(Frame::from_png(b"nada").is_none());
        assert_eq!(frame.thumbnail(1).rgba(), [50, 100, 25, 255]);
        assert_eq!(frame.thumbnail(10).rgba(), rgba); // no amplía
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
    fn reads_the_colour_under_a_point() {
        assert_eq!(sample().color_at((0, 1)).unwrap(), "#090004");
        assert!(sample().color_at((2, 0)).is_none());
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
