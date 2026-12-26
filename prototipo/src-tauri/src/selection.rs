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

#[derive(Default)]
pub struct Drag {
    anchor: Option<(i32, i32)>,
    pub rect: Option<Rect>,
    pub dragging: bool,
}

impl Drag {
    pub fn down(&mut self, point: (i32, i32)) {
        *self = Drag {
            anchor: Some(point),
            rect: None,
            dragging: false,
        };
    }

    pub fn moved(&mut self, point: (i32, i32)) {
        let Some(anchor) = self.anchor else { return };
        let far = (point.0 - anchor.0).abs() + (point.1 - anchor.1).abs() > CLICK_SLOP;
        if self.dragging || far {
            self.dragging = true;
            self.rect = Some(Rect::between(anchor, point));
        }
    }

    /// Un clic sin arrastrar elige el monitor entero.
    pub fn up(&mut self, point: (i32, i32), monitors: &[Rect]) {
        self.moved(point);
        if self.anchor.take().is_some() && !self.dragging {
            self.rect = monitors.iter().copied().find(|m| m.contains(point));
        }
        self.dragging = false;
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
        drag.up((99, 149), &[LEFT, MAIN]);
        assert_eq!(drag.rect, Some(Rect::between((-100, 50), (99, 149))));
        assert!(!drag.dragging);
    }

    #[test]
    fn a_click_picks_the_monitor() {
        let mut drag = Drag::default();
        drag.down((-500, 500));
        drag.up((-499, 500), &[LEFT, MAIN]);
        assert_eq!(drag.rect, Some(LEFT));
    }

    #[test]
    fn moving_without_pressing_selects_nothing() {
        let mut drag = Drag::default();
        drag.moved((50, 50));
        drag.up((50, 50), &[MAIN]);
        assert_eq!(drag.rect, None);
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
