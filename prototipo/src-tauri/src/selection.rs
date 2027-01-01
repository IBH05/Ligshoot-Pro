//! Geometría de la selección, en píxeles físicos del escritorio virtual.

use serde::Serialize;

/// Menos que esto entre pulsar y soltar es un clic.
const CLICK_SLOP: i32 = 4;

#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
}

impl Rect {
    pub fn contains(&self, (x, y): (i32, i32)) -> bool {
        x >= self.x && y >= self.y && x < self.x + self.width && y < self.y + self.height
    }

    /// El rectángulo que cubre los dos píxeles, ambos incluidos.
    pub fn between(a: (i32, i32), b: (i32, i32)) -> Rect {
        Rect {
            x: a.0.min(b.0),
            y: a.1.min(b.1),
            width: (a.0 - b.0).abs() + 1,
            height: (a.1 - b.1).abs() + 1,
        }
    }

    pub fn intersect(&self, other: Rect) -> Option<Rect> {
        let x = self.x.max(other.x);
        let y = self.y.max(other.y);
        let width = (self.x + self.width).min(other.x + other.width) - x;
        let height = (self.y + self.height).min(other.y + other.height) - y;
        (width > 0 && height > 0).then_some(Rect {
            x,
            y,
            width,
            height,
        })
    }
}

/// Caja que envuelve todos los monitores.
pub fn union(monitors: &[Rect]) -> Option<Rect> {
    let x = monitors.iter().map(|m| m.x).min()?;
    let y = monitors.iter().map(|m| m.y).min()?;
    let right = monitors.iter().map(|m| m.x + m.width).max()?;
    let bottom = monitors.iter().map(|m| m.y + m.height).max()?;
    Some(Rect {
        x,
        y,
        width: right - x,
        height: bottom - y,
    })
}

/// Lo que elegiría un clic: la ventana de encima (vienen ordenadas de arriba
/// abajo) o, si no hay ninguna, el monitor.
pub fn hovered(windows: &[Rect], monitors: &[Rect], point: (i32, i32)) -> Option<Rect> {
    let desktop = union(monitors)?;
    windows
        .iter()
        .find(|w| w.contains(point))
        .and_then(|w| w.intersect(desktop))
        .or_else(|| monitors.iter().copied().find(|m| m.contains(point)))
}

/// Flechas sobre una región: moverla o, con `resize`, cambiar su tamaño.
pub fn nudge(rect: Rect, (dx, dy): (i32, i32), resize: bool, bounds: Rect) -> Rect {
    let mut next = rect;
    if resize {
        let right = bounds.x + bounds.width;
        let bottom = bounds.y + bounds.height;
        next.width = (rect.width + dx).clamp(1, (right - rect.x).max(1));
        next.height = (rect.height + dy).clamp(1, (bottom - rect.y).max(1));
    } else {
        next.x = (rect.x + dx)
            .min(bounds.x + bounds.width - rect.width)
            .max(bounds.x);
        next.y = (rect.y + dy)
            .min(bounds.y + bounds.height - rect.height)
            .max(bounds.y);
    }
    next
}

/// Enteros: cada píxel de la captura ocupa siempre un cuadrado igual de grande.
const ZOOMS: [i32; 8] = [1, 2, 3, 4, 6, 8, 12, 16];

/// La parte de un monitor que se ve al ampliar; `x`, `y` es su esquina, en
/// píxeles físicos del escritorio.
#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
pub struct View {
    pub zoom: i32,
    pub x: f64,
    pub y: f64,
}

impl View {
    pub fn whole(monitor: Rect) -> View {
        View {
            zoom: 1,
            x: f64::from(monitor.x),
            y: f64::from(monitor.y),
        }
    }

    /// El centro de un píxel de la pantalla, llevado a la captura.
    fn under(&self, monitor: Rect, (x, y): (i32, i32)) -> (f64, f64) {
        let zoom = f64::from(self.zoom);
        (
            self.x + (f64::from(x - monitor.x) + 0.5) / zoom,
            self.y + (f64::from(y - monitor.y) + 0.5) / zoom,
        )
    }

    /// El píxel de la captura que se ve en ese punto de la pantalla.
    pub fn pixel(&self, monitor: Rect, point: (i32, i32)) -> (i32, i32) {
        let (x, y) = self.under(monitor, point);
        (x.floor() as i32, y.floor() as i32)
    }

    fn inside(self, monitor: Rect) -> View {
        let limit = |start: i32, size: i32, value: f64| {
            let hidden = f64::from(size) - f64::from(size) / f64::from(self.zoom);
            value.clamp(f64::from(start), f64::from(start) + hidden)
        };
        View {
            zoom: self.zoom,
            x: limit(monitor.x, monitor.width, self.x),
            y: limit(monitor.y, monitor.height, self.y),
        }
    }

    /// Amplía (`steps` > 0) o aleja; lo que hay bajo `point` no se mueve.
    pub fn zoomed(self, monitor: Rect, point: (i32, i32), steps: i32) -> View {
        let level = ZOOMS.iter().position(|z| *z == self.zoom).unwrap_or(0) as i32;
        let last = ZOOMS.len() as i32 - 1;
        let zoom = ZOOMS[level.saturating_add(steps).clamp(0, last) as usize];
        let (x, y) = self.under(monitor, point);
        View {
            zoom,
            x: x - (f64::from(point.0 - monitor.x) + 0.5) / f64::from(zoom),
            y: y - (f64::from(point.1 - monitor.y) + 0.5) / f64::from(zoom),
        }
        .inside(monitor)
    }

    /// Arrastra la imagen esos píxeles de pantalla.
    pub fn panned(self, monitor: Rect, (dx, dy): (f64, f64)) -> View {
        View {
            zoom: self.zoom,
            x: self.x - dx / f64::from(self.zoom),
            y: self.y - dy / f64::from(self.zoom),
        }
        .inside(monitor)
    }
}

#[derive(Default)]
pub struct Drag {
    anchor: Option<(i32, i32)>,
    pub rect: Option<Rect>,
    pub dragging: bool,
    /// Ampliado, unos pocos píxeles ya son un arrastre a propósito.
    pub zoom: i32,
}

impl Drag {
    pub fn down(&mut self, point: (i32, i32)) {
        *self = Drag {
            anchor: Some(point),
            rect: None,
            dragging: false,
            zoom: self.zoom,
        };
    }

    pub fn moved(&mut self, point: (i32, i32)) {
        let Some(anchor) = self.anchor else { return };
        let far =
            (point.0 - anchor.0).abs() + (point.1 - anchor.1).abs() > CLICK_SLOP / self.zoom.max(1);
        if self.dragging || far {
            self.dragging = true;
            self.rect = Some(Rect::between(anchor, point));
        }
    }

    /// Un clic sin arrastrar elige `clicked`.
    pub fn up(&mut self, point: (i32, i32), clicked: Option<Rect>) {
        self.moved(point);
        if self.anchor.take().is_some() && !self.dragging {
            self.rect = clicked;
        }
        self.dragging = false;
    }

    /// Una región elegida sin arrastrar (teclado).
    pub fn select(&mut self, rect: Option<Rect>) {
        *self = Drag {
            rect,
            zoom: self.zoom,
            ..Default::default()
        };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LEFT: Rect = Rect {
        x: -1920,
        y: 0,
        width: 1920,
        height: 1080,
    };
    const MAIN: Rect = Rect {
        x: 0,
        y: 0,
        width: 2560,
        height: 1440,
    };

    #[test]
    fn both_corner_pixels_are_included() {
        let rect = Rect::between((10, 20), (5, 29));
        assert_eq!((rect.x, rect.y, rect.width, rect.height), (5, 20, 6, 10));
    }

    #[test]
    fn a_drag_can_cross_monitors() {
        let mut drag = Drag::default();
        drag.down((-100, 50));
        drag.up((99, 149), Some(MAIN));
        assert_eq!(drag.rect, Some(Rect::between((-100, 50), (99, 149))));
        assert!(!drag.dragging);
    }

    #[test]
    fn a_click_picks_what_was_under_it() {
        let mut drag = Drag::default();
        drag.down((-500, 500));
        drag.up((-499, 500), Some(LEFT));
        assert_eq!(drag.rect, Some(LEFT));
    }

    #[test]
    fn moving_without_pressing_selects_nothing() {
        let mut drag = Drag::default();
        drag.moved((50, 50));
        drag.up((50, 50), Some(MAIN));
        assert_eq!(drag.rect, None);
    }

    #[test]
    fn hovering_prefers_the_top_window() {
        let top = Rect::between((10, 10), (109, 109));
        let below = Rect::between((-50, 0), (499, 499));
        let off = Rect::between((2500, 1400), (2999, 1999));
        let windows = [top, below, off];
        let monitors = [LEFT, MAIN];
        assert_eq!(hovered(&windows, &monitors, (50, 50)), Some(top));
        assert_eq!(hovered(&windows, &monitors, (200, 200)), Some(below));
        assert_eq!(hovered(&windows, &monitors, (1000, 1000)), Some(MAIN));
        // Lo que se sale del escritorio no se captura.
        let clipped = hovered(&windows, &monitors, (2550, 1430)).unwrap();
        assert_eq!((clipped.width, clipped.height), (60, 40));
        assert_eq!(hovered(&windows, &monitors, (9000, 0)), None);
    }

    #[test]
    fn arrows_move_and_resize_without_leaving_the_desktop() {
        let rect = Rect::between((0, 0), (9, 9));
        assert_eq!(
            nudge(rect, (-5, 3), false, MAIN),
            Rect::between((0, 3), (9, 12))
        );
        assert_eq!(nudge(rect, (5000, 0), false, MAIN).x, 2550);
        assert_eq!(
            nudge(rect, (1, -50), true, MAIN),
            Rect::between((0, 0), (10, 0))
        );
    }

    #[test]
    fn zooming_keeps_the_pixel_under_the_cursor() {
        for monitor in [LEFT, MAIN] {
            for point in [(0, 0), (1, 7), (701, 333), (1919, 1079)] {
                let point = (monitor.x + point.0, monitor.y + point.1);
                let mut view = View::whole(monitor);
                for steps in [1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, 2, -3] {
                    view = view.zoomed(monitor, point, steps);
                    assert_eq!(view.pixel(monitor, point), point, "{view:?}");
                }
                assert_eq!(view.zoomed(monitor, point, i32::MIN), View::whole(monitor));
            }
        }
    }

    #[test]
    fn a_zoomed_view_never_leaves_the_monitor() {
        let view = View::whole(LEFT).zoomed(LEFT, (-1000, 500), 3);
        assert_eq!(view.zoom, 4);
        let corner = view.panned(LEFT, (-99999.0, -99999.0));
        assert_eq!((corner.x, corner.y), (-480.0, 810.0));
        assert_eq!(corner.pixel(LEFT, (-1, 1079)), (-1, 1079));
        let start = view.panned(LEFT, (99999.0, 99999.0));
        assert_eq!(start.pixel(LEFT, (-1920, 0)), (-1920, 0));
        // Cuatro píxeles de pantalla son uno de la captura.
        assert_eq!(start.pixel(LEFT, (-1917, 4)), (-1920, 1));
    }

    #[test]
    fn a_tiny_region_can_be_dragged_when_zoomed() {
        let mut drag = Drag {
            zoom: 8,
            ..Default::default()
        };
        drag.down((10, 10));
        drag.up((12, 11), Some(MAIN));
        assert_eq!(drag.rect, Some(Rect::between((10, 10), (12, 11))));
    }

    #[test]
    fn union_covers_negative_coordinates() {
        let all = union(&[LEFT, MAIN]).unwrap();
        assert_eq!(
            (all.x, all.y, all.width, all.height),
            (-1920, 0, 4480, 1440)
        );
    }
}
