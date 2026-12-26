//! La isla: qué muestra, qué tamaño tiene y qué pasa al pulsar.

use std::time::{Duration, Instant};

use super::anim::Spring;

/// Tamaño del lienzo (la ventana). Lo transparente deja pasar el ratón.
pub const CANVAS: (f32, f32) = (480.0, 232.0);
pub const TOP: f32 = 6.0;
const COMPACT: (f32, f32) = (176.0, 34.0);
const ACTIVITY: (f32, f32) = (340.0, 46.0);
const EXPANDED: (f32, f32) = (440.0, 196.0);
const NOTICE: Duration = Duration::from_millis(3200);
const ALARM: Duration = Duration::from_secs(10);
const LINGER: Duration = Duration::from_millis(260);

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Media {
    pub title: String,
    pub artist: String,
    pub playing: bool,
}

/// Lo que el sistema sabe en este momento.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Snapshot {
    pub hour: u32,
    pub minute: u32,
    pub date: String,
    pub battery: Option<u8>,
    pub charging: bool,
    pub cpu: u8,
    pub ram: u8,
    pub media: Option<Media>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Mode {
    Compact,
    Activity,
    Expanded,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Action {
    Previous,
    PlayPause,
    Next,
    Timer(u64),
    StopTimer,
    Capture,
}

#[derive(Clone, Copy, Debug)]
pub struct Rect {
    pub x: f32,
    pub y: f32,
    pub w: f32,
    pub h: f32,
}

impl Rect {
    pub fn contains(&self, x: f32, y: f32) -> bool {
        x >= self.x && x < self.x + self.w && y >= self.y && y < self.y + self.h
    }
}

pub struct Island {
    pub snapshot: Snapshot,
    pub width: Spring,
    pub height: Spring,
    hovered: bool,
    left_at: Option<Instant>,
    notice: Option<(String, Instant)>,
    timer: Option<Instant>,
    now: Instant,
}

impl Island {
    pub fn new(now: Instant) -> Self {
        Island {
            snapshot: Snapshot::default(),
            width: Spring::new(COMPACT.0),
            height: Spring::new(COMPACT.1),
            hovered: false,
            left_at: None,
            notice: None,
            timer: None,
            now,
        }
    }

    pub fn mode(&self) -> Mode {
        if self.hovered {
            Mode::Expanded
        } else if self.notice.is_some() {
            Mode::Activity
        } else {
            Mode::Compact
        }
    }

    pub fn notice(&self) -> Option<&str> {
        self.notice.as_ref().map(|(text, _)| text.as_str())
    }

    pub fn announce(&mut self, text: impl Into<String>) {
        self.notice = Some((text.into(), self.now + NOTICE));
    }

    /// Segundos que le quedan al temporizador, redondeando hacia arriba.
    pub fn remaining(&self) -> Option<u64> {
        self.timer.map(|end| {
            end.saturating_duration_since(self.now)
                .as_millis()
                .div_ceil(1000) as u64
        })
    }

    /// Cierra sin esperar (al ocultarse o al lanzar una captura).
    pub fn close(&mut self) {
        self.hovered = false;
        self.left_at = None;
        self.width = Spring::new(COMPACT.0);
        self.height = Spring::new(COMPACT.1);
    }

    /// El cursor está (o no) sobre la isla. Al salir tarda un poco en cerrarse.
    pub fn pointer(&mut self, inside: bool) {
        if inside {
            self.hovered = true;
            self.left_at = None;
        } else if self.hovered && self.left_at.is_none() {
            self.left_at = Some(self.now + LINGER);
        }
    }

    pub fn hovered(&self) -> bool {
        self.hovered
    }

    /// Datos nuevos del sistema; anuncia los cambios que merecen atención.
    pub fn update(&mut self, next: Snapshot) {
        let first = self.snapshot.date.is_empty();
        if !first && next.charging != self.snapshot.charging {
            if let Some(level) = next.battery {
                let verb = if next.charging {
                    "Cargando"
                } else {
                    "Con batería"
                };
                self.announce(format!("{verb} · {level} %"));
            }
        }
        if let Some(media) = next.media.as_ref().filter(|m| m.playing && !first) {
            let before = self.snapshot.media.as_ref().map(|m| &m.title);
            if before != Some(&media.title) && !media.title.is_empty() {
                self.announce(format!("♪ {}", media.title));
            }
        }
        self.snapshot = next;
    }

    /// Avanza el tiempo. Devuelve true si el temporizador acaba de terminar.
    pub fn tick(&mut self, now: Instant) -> bool {
        let seconds = now.saturating_duration_since(self.now).as_secs_f32();
        self.now = now;
        let finished = self.timer.is_some_and(|end| now >= end);
        if finished {
            self.timer = None;
            self.announce("Temporizador terminado");
            self.notice = self.notice.take().map(|(text, _)| (text, now + ALARM));
        }
        if self.notice.as_ref().is_some_and(|(_, until)| now >= *until) {
            self.notice = None;
        }
        if self.left_at.is_some_and(|at| now >= at) {
            self.hovered = false;
            self.left_at = None;
        }
        let (w, h) = match self.mode() {
            Mode::Compact => COMPACT,
            Mode::Activity => ACTIVITY,
            Mode::Expanded => EXPANDED,
        };
        self.width.target = w;
        self.height.target = h;
        self.width.step(seconds);
        self.height.step(seconds);
        finished
    }

    pub fn animating(&self) -> bool {
        !(self.width.resting() && self.height.resting())
    }

    /// La forma visible, dentro del lienzo.
    pub fn shape(&self) -> Rect {
        let w = self.width.value;
        Rect {
            x: (CANVAS.0 - w) / 2.0,
            y: TOP,
            w,
            h: self.height.value,
        }
    }

    /// Botones de la isla desplegada.
    pub fn buttons(&self) -> Vec<(Rect, Action)> {
        if self.mode() != Mode::Expanded {
            return Vec::new();
        }
        let x = (CANVAS.0 - EXPANDED.0) / 2.0;
        let button = |dx: f32, dy: f32, w: f32, h: f32, action| {
            (
                Rect {
                    x: x + dx,
                    y: TOP + dy,
                    w,
                    h,
                },
                action,
            )
        };
        let mut list = vec![
            button(312.0, 82.0, 34.0, 34.0, Action::Previous),
            button(352.0, 82.0, 34.0, 34.0, Action::PlayPause),
            button(392.0, 82.0, 34.0, 34.0, Action::Next),
        ];
        if self.timer.is_some() {
            list.push(button(16.0, 146.0, 196.0, 34.0, Action::StopTimer));
        } else {
            list.push(button(16.0, 146.0, 94.0, 34.0, Action::Timer(5)));
            list.push(button(118.0, 146.0, 94.0, 34.0, Action::Timer(25)));
        }
        list.push(button(296.0, 146.0, 128.0, 34.0, Action::Capture));
        list
    }

    pub fn hit(&self, x: f32, y: f32) -> Option<Action> {
        // Mientras crece, los botones aún no están donde se ven.
        if self.animating() {
            return None;
        }
        self.buttons()
            .into_iter()
            .find(|(r, _)| r.contains(x, y))
            .map(|(_, a)| a)
    }

    /// Aplica las acciones que son solo de la isla; el resto las hace el sistema.
    pub fn press(&mut self, action: Action) {
        match action {
            Action::Timer(minutes) => {
                self.timer = Some(self.now + Duration::from_secs(minutes * 60));
            }
            Action::StopTimer => self.timer = None,
            Action::PlayPause => {
                // Responder al instante; el sistema lo confirmará enseguida.
                if let Some(media) = self.snapshot.media.as_mut() {
                    media.playing = !media.playing;
                }
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn later(island: &mut Island, start: Instant, millis: u64) -> bool {
        island.tick(start + Duration::from_millis(millis))
    }

    fn settle(island: &mut Island, start: Instant, from: u64) -> u64 {
        let mut at = from;
        for _ in 0..120 {
            at += 16;
            later(island, start, at);
        }
        at
    }

    fn snapshot(charging: bool) -> Snapshot {
        Snapshot {
            date: "hoy".into(),
            battery: Some(80),
            charging,
            ..Snapshot::default()
        }
    }

    #[test]
    fn opens_on_hover_and_closes_after_a_moment() {
        let start = Instant::now();
        let mut island = Island::new(start);
        island.pointer(true);
        let at = settle(&mut island, start, 0);
        assert_eq!(island.mode(), Mode::Expanded);
        assert_eq!(island.width.value, EXPANDED.0);
        island.pointer(false);
        later(&mut island, start, at + 100);
        assert!(island.hovered(), "no se cierra al instante");
        later(&mut island, start, at + 400);
        assert_eq!(island.mode(), Mode::Compact);
    }

    #[test]
    fn timer_counts_down_and_announces() {
        let start = Instant::now();
        let mut island = Island::new(start);
        island.press(Action::Timer(5));
        assert_eq!(island.remaining(), Some(300));
        assert!(!later(&mut island, start, 1000));
        assert_eq!(island.remaining(), Some(299));
        assert!(later(&mut island, start, 300_000));
        assert_eq!(island.remaining(), None);
        assert_eq!(island.mode(), Mode::Activity);
    }

    #[test]
    fn plugging_in_is_announced_but_not_the_first_reading() {
        let mut island = Island::new(Instant::now());
        island.update(snapshot(true));
        assert_eq!(island.notice(), None);
        island.update(snapshot(false));
        assert_eq!(island.notice(), Some("Con batería · 80 %"));
    }

    #[test]
    fn buttons_work_only_when_fully_open() {
        let start = Instant::now();
        let mut island = Island::new(start);
        island.pointer(true);
        later(&mut island, start, 16);
        assert_eq!(island.hit(370.0, 100.0), None);
        settle(&mut island, start, 16);
        let x = (CANVAS.0 - EXPANDED.0) / 2.0;
        assert_eq!(island.hit(x + 369.0, TOP + 99.0), Some(Action::PlayPause));
        assert_eq!(island.hit(x + 60.0, TOP + 160.0), Some(Action::Timer(5)));
        assert_eq!(island.hit(2.0, 2.0), None);
    }

    #[test]
    fn buttons_stay_inside_the_island() {
        let start = Instant::now();
        let mut island = Island::new(start);
        island.pointer(true);
        settle(&mut island, start, 0);
        let shape = island.shape();
        for (r, action) in island.buttons() {
            assert!(
                shape.contains(r.x, r.y) && shape.contains(r.x + r.w - 1.0, r.y + r.h - 1.0),
                "{action:?} se sale"
            );
        }
    }
}
