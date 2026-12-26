//! Dibuja la isla en un mapa de píxeles (RGBA premultiplicado).

use std::cell::OnceCell;

use ab_glyph::{point, Font, FontVec, PxScale, ScaleFont};
use tiny_skia::{
    Color, FillRule, Paint, PathBuilder, Pixmap, PremultipliedColorU8, Stroke, Transform,
};

use super::island::{Action, Island, Mode, Rect};

const WHITE: (u8, u8, u8) = (245, 246, 250);
const MUTED: (u8, u8, u8) = (146, 152, 168);
const ACCENT: (u8, u8, u8) = (91, 140, 255);
const GREEN: (u8, u8, u8) = (74, 214, 126);
const AMBER: (u8, u8, u8) = (255, 176, 64);
const CHIP: (u8, u8, u8) = (38, 40, 48);

/// Las letras se leen de la fuente solo cuando se dibujan: poca memoria.
pub struct Fonts {
    regular: FontVec,
    bold: FontVec,
    /// Solo se carga si aparece un carácter que las otras no tienen.
    reserve: OnceCell<Option<FontVec>>,
    load_reserve: fn() -> Option<FontVec>,
}

impl Fonts {
    pub fn new(
        regular: Vec<u8>,
        bold: Vec<u8>,
        load_reserve: fn() -> Option<FontVec>,
    ) -> Result<Self, String> {
        let load = |data| FontVec::try_from_vec(data).map_err(|e| e.to_string());
        Ok(Fonts {
            regular: load(regular)?,
            bold: load(bold)?,
            reserve: OnceCell::new(),
            load_reserve,
        })
    }

    /// La fuente con la que se puede escribir `c`.
    fn get(&self, bold: bool, c: char) -> &FontVec {
        let main = if bold { &self.bold } else { &self.regular };
        if c.is_whitespace() || main.glyph_id(c).0 != 0 {
            return main;
        }
        self.reserve
            .get_or_init(self.load_reserve)
            .as_ref()
            .filter(|font| font.glyph_id(c).0 != 0)
            .unwrap_or(main)
    }
}

/// `size` es el alto del cuadratín, como en CSS; ab_glyph mide por línea.
fn px_scale(font: &FontVec, size: f32) -> PxScale {
    let em = font.units_per_em().unwrap_or(2048.0);
    PxScale::from(size * font.height_unscaled() / em)
}

/// Lienzo en unidades lógicas; `scale` es el factor de pantalla.
struct Brush<'a> {
    map: &'a mut Pixmap,
    fonts: &'a Fonts,
    scale: f32,
}

fn paint(color: (u8, u8, u8), alpha: u8) -> Paint<'static> {
    let mut paint = Paint::default();
    paint.set_color(Color::from_rgba8(color.0, color.1, color.2, alpha));
    paint.anti_alias = true;
    paint
}

fn rounded(r: Rect, radius: f32) -> Option<tiny_skia::Path> {
    let radius = radius.min(r.w / 2.0).min(r.h / 2.0);
    let k = radius * 0.447_715; // 1 - constante de Bézier de un cuarto de círculo
    let (l, t, right, b) = (r.x, r.y, r.x + r.w, r.y + r.h);
    let mut p = PathBuilder::new();
    p.move_to(l + radius, t);
    p.line_to(right - radius, t);
    p.cubic_to(right - k, t, right, t + k, right, t + radius);
    p.line_to(right, b - radius);
    p.cubic_to(right, b - k, right - k, b, right - radius, b);
    p.line_to(l + radius, b);
    p.cubic_to(l + k, b, l, b - k, l, b - radius);
    p.line_to(l, t + radius);
    p.cubic_to(l, t + k, l + k, t, l + radius, t);
    p.close();
    p.finish()
}

impl Brush<'_> {
    fn transform(&self) -> Transform {
        Transform::from_scale(self.scale, self.scale)
    }

    fn fill(&mut self, r: Rect, radius: f32, color: (u8, u8, u8), alpha: u8) {
        if let Some(path) = rounded(r, radius) {
            let t = self.transform();
            self.map
                .fill_path(&path, &paint(color, alpha), FillRule::Winding, t, None);
        }
    }

    fn polygon(&mut self, points: &[(f32, f32)], color: (u8, u8, u8)) {
        let mut p = PathBuilder::new();
        p.move_to(points[0].0, points[0].1);
        for &(x, y) in &points[1..] {
            p.line_to(x, y);
        }
        p.close();
        if let Some(path) = p.finish() {
            let t = self.transform();
            self.map
                .fill_path(&path, &paint(color, 255), FillRule::Winding, t, None);
        }
    }

    fn width(&self, text: &str, size: f32, bold: bool) -> f32 {
        text.chars()
            .filter(|&c| printable(c))
            .map(|c| {
                let font = self.fonts.get(bold, c);
                let scaled = font.as_scaled(px_scale(font, size * self.scale));
                scaled.h_advance(scaled.glyph_id(c))
            })
            .sum::<f32>()
            / self.scale
    }

    /// Recorta con puntos suspensivos para que quepa en `limit`.
    fn fitted(&self, text: &str, size: f32, bold: bool, limit: f32) -> String {
        if self.width(text, size, bold) <= limit {
            return text.to_owned();
        }
        let mut cut: String = text.to_owned();
        while cut.pop().is_some() {
            let candidate = format!("{}…", cut.trim_end());
            if self.width(&candidate, size, bold) <= limit {
                return candidate;
            }
        }
        String::new()
    }

    /// `x` es el borde izquierdo y `baseline` la línea base.
    fn text(
        &mut self,
        text: &str,
        x: f32,
        baseline: f32,
        size: f32,
        bold: bool,
        color: (u8, u8, u8),
    ) {
        let fonts = self.fonts;
        let mut pen = x * self.scale;
        let base = (baseline * self.scale).round();
        let (map_w, map_h) = (self.map.width() as i32, self.map.height() as i32);
        for c in text.chars().filter(|&c| printable(c)) {
            let font = fonts.get(bold, c);
            let scale = px_scale(font, size * self.scale);
            let scaled = font.as_scaled(scale);
            let id = scaled.glyph_id(c);
            let glyph = id.with_scale_and_position(scale, point(pen.round(), base));
            pen += scaled.h_advance(id);
            let Some(outline) = font.outline_glyph(glyph) else {
                continue; // los espacios no tienen trazo
            };
            let origin = outline.px_bounds().min;
            let map = &mut *self.map;
            outline.draw(|gx, gy, coverage| {
                let px_x = origin.x as i32 + gx as i32;
                let px_y = origin.y as i32 + gy as i32;
                if px_x < 0 || px_y < 0 || px_x >= map_w || px_y >= map_h {
                    return;
                }
                let index = (px_y * map_w + px_x) as usize;
                let under = map.pixels()[index];
                let a = (coverage.clamp(0.0, 1.0) * 255.0) as u32;
                let mix = |top: u8, bottom: u8| {
                    ((u32::from(top) * a + u32::from(bottom) * (255 - a)) / 255) as u8
                };
                let alpha = mix(255, under.alpha());
                if let Some(blended) = PremultipliedColorU8::from_rgba(
                    mix(color.0, under.red()).min(alpha),
                    mix(color.1, under.green()).min(alpha),
                    mix(color.2, under.blue()).min(alpha),
                    alpha,
                ) {
                    map.pixels_mut()[index] = blended;
                }
            });
        }
    }

    fn centered(&mut self, text: &str, r: Rect, size: f32, bold: bool, color: (u8, u8, u8)) {
        let x = r.x + (r.w - self.width(text, size, bold)) / 2.0;
        self.text(text, x, r.y + r.h / 2.0 + size * 0.36, size, bold, color);
    }
}

/// Los selectores de emoji y los saltos de línea saldrían como cuadros.
fn printable(c: char) -> bool {
    !c.is_control() && !matches!(c, '\u{200b}'..='\u{200f}' | '\u{fe00}'..='\u{fe0f}')
}

fn clock(seconds: u64) -> String {
    format!("{}:{:02}", seconds / 60, seconds % 60)
}

/// Dibuja la isla completa. El mapa debe medir `CANVAS * scale`.
pub fn draw(island: &Island, fonts: &Fonts, scale: f32, map: &mut Pixmap) {
    map.fill(Color::TRANSPARENT);
    let mut brush = Brush { map, fonts, scale };
    let shape = island.shape();
    let radius = (shape.h / 2.0).min(30.0);
    brush.fill(shape, radius, (10, 11, 14), 255);
    if let Some(path) = rounded(shape, radius) {
        let t = brush.transform();
        let stroke = Stroke {
            width: 1.0,
            ..Stroke::default()
        };
        brush
            .map
            .stroke_path(&path, &paint((255, 255, 255), 28), &stroke, t, None);
    }
    // El contenido aparece cuando la forma ya casi tiene su tamaño.
    if (island.width.target - island.width.value).abs() > 40.0
        || (island.height.target - island.height.value).abs() > 24.0
    {
        return;
    }
    match island.mode() {
        Mode::Compact => compact(&mut brush, island, shape),
        Mode::Activity => {
            let text = brush.fitted(island.notice().unwrap_or(""), 14.0, true, shape.w - 36.0);
            brush.centered(&text, shape, 14.0, true, WHITE);
        }
        Mode::Expanded => expanded(&mut brush, island, shape),
    }
}

fn compact(brush: &mut Brush, island: &Island, shape: Rect) {
    let data = &island.snapshot;
    let time = format!("{:02}:{:02}", data.hour, data.minute);
    let baseline = shape.y + shape.h / 2.0 + 5.0;
    brush.text(&time, shape.x + 18.0, baseline, 14.0, true, WHITE);
    let right = shape.x + shape.w - 18.0;
    if let Some(left) = island.remaining() {
        let text = clock(left);
        let w = brush.width(&text, 14.0, true);
        brush.text(&text, right - w, baseline, 14.0, true, AMBER);
    } else if data.media.as_ref().is_some_and(|m| m.playing) {
        for (i, h) in [8.0_f32, 14.0, 6.0, 11.0].iter().enumerate() {
            let x = right - 22.0 + i as f32 * 6.0;
            let r = Rect {
                x,
                y: shape.y + (shape.h - h) / 2.0,
                w: 3.0,
                h: *h,
            };
            brush.fill(r, 1.5, GREEN, 255);
        }
    } else if let Some(level) = data.battery {
        let text = format!("{level} %");
        let w = brush.width(&text, 12.5, false);
        let color = if data.charging {
            GREEN
        } else if level <= 20 {
            AMBER
        } else {
            MUTED
        };
        brush.text(&text, right - w, baseline, 12.5, false, color);
    }
}

fn expanded(brush: &mut Brush, island: &Island, shape: Rect) {
    let data = &island.snapshot;
    let (x, y) = (shape.x, shape.y);
    let time = format!("{:02}:{:02}", data.hour, data.minute);
    brush.text(&time, x + 20.0, y + 46.0, 34.0, true, WHITE);
    brush.text(&data.date, x + 21.0, y + 66.0, 12.5, false, MUTED);

    let mut right = x + shape.w - 20.0;
    let mut stat = |brush: &mut Brush, label: &str, value: String, color| {
        let w = brush
            .width(&value, 15.0, true)
            .max(brush.width(label, 10.5, false));
        right -= w;
        brush.text(&value, right, y + 36.0, 15.0, true, color);
        brush.text(label, right, y + 53.0, 10.5, false, MUTED);
        right -= 22.0;
    };
    if let Some(level) = data.battery {
        let label = if data.charging {
            "Cargando"
        } else {
            "Batería"
        };
        let color = if data.charging {
            GREEN
        } else if level <= 20 {
            AMBER
        } else {
            WHITE
        };
        stat(brush, label, format!("{level} %"), color);
    }
    stat(brush, "RAM", format!("{} %", data.ram), WHITE);
    stat(brush, "CPU", format!("{} %", data.cpu), WHITE);

    brush.fill(
        Rect {
            x: x + 16.0,
            y: y + 74.0,
            w: shape.w - 32.0,
            h: 1.0,
        },
        0.0,
        WHITE,
        24,
    );

    let (title, artist) = match &data.media {
        Some(m) if !m.title.is_empty() => (m.title.as_str(), m.artist.as_str()),
        _ => ("Nada sonando", "Reproduce música o un vídeo"),
    };
    let title = brush.fitted(title, 14.0, true, 276.0);
    let artist = brush.fitted(artist, 12.0, false, 276.0);
    brush.text(&title, x + 20.0, y + 98.0, 14.0, true, WHITE);
    brush.text(&artist, x + 20.0, y + 116.0, 12.0, false, MUTED);

    let playing = data.media.as_ref().is_some_and(|m| m.playing);
    for (r, action) in island.buttons() {
        let (cx, cy) = (r.x + r.w / 2.0, r.y + r.h / 2.0);
        match action {
            Action::Previous => {
                brush.fill(
                    Rect {
                        x: cx - 7.0,
                        y: cy - 6.0,
                        w: 2.5,
                        h: 12.0,
                    },
                    1.0,
                    WHITE,
                    255,
                );
                brush.polygon(
                    &[(cx + 7.0, cy - 6.0), (cx - 3.0, cy), (cx + 7.0, cy + 6.0)],
                    WHITE,
                );
            }
            Action::Next => {
                brush.fill(
                    Rect {
                        x: cx + 4.5,
                        y: cy - 6.0,
                        w: 2.5,
                        h: 12.0,
                    },
                    1.0,
                    WHITE,
                    255,
                );
                brush.polygon(
                    &[(cx - 7.0, cy - 6.0), (cx + 3.0, cy), (cx - 7.0, cy + 6.0)],
                    WHITE,
                );
            }
            Action::PlayPause => {
                brush.fill(r, 17.0, WHITE, 255);
                let dark = (10, 11, 14);
                if playing {
                    for dx in [-5.0, 1.5] {
                        brush.fill(
                            Rect {
                                x: cx + dx,
                                y: cy - 6.0,
                                w: 3.5,
                                h: 12.0,
                            },
                            1.0,
                            dark,
                            255,
                        );
                    }
                } else {
                    brush.polygon(
                        &[(cx - 4.0, cy - 7.0), (cx + 7.0, cy), (cx - 4.0, cy + 7.0)],
                        dark,
                    );
                }
            }
            Action::Timer(minutes) => {
                brush.fill(r, 17.0, CHIP, 255);
                brush.centered(&format!("{minutes} min"), r, 13.0, true, WHITE);
            }
            Action::StopTimer => {
                brush.fill(r, 17.0, AMBER, 40);
                let text = format!("{}  ·  Detener", clock(island.remaining().unwrap_or(0)));
                brush.centered(&text, r, 13.0, true, AMBER);
            }
            Action::Capture => {
                brush.fill(r, 17.0, ACCENT, 255);
                brush.centered("Capturar", r, 13.0, true, WHITE);
            }
        }
    }
}

/// Icono de la bandeja: una píldora con un punto de color (RGBA premultiplicado).
pub fn icon(size: u32) -> Option<Pixmap> {
    let mut map = Pixmap::new(size, size)?;
    let s = size as f32;
    let body = Rect {
        x: 0.0,
        y: s * 0.24,
        w: s,
        h: s * 0.52,
    };
    let dot = Rect {
        x: s * 0.62,
        y: s * 0.38,
        w: s * 0.24,
        h: s * 0.24,
    };
    for (area, color) in [(body, (16, 18, 24)), (dot, ACCENT)] {
        let path = rounded(area, area.h / 2.0)?;
        map.fill_path(
            &path,
            &paint(color, 255),
            FillRule::Winding,
            Transform::identity(),
            None,
        );
    }
    // Un borde claro para que se vea en barras oscuras.
    let edge = rounded(body, body.h / 2.0)?;
    let stroke = Stroke {
        width: s / 16.0,
        ..Stroke::default()
    };
    map.stroke_path(
        &edge,
        &paint((235, 238, 245), 255),
        &stroke,
        Transform::identity(),
        None,
    );
    Some(map)
}
