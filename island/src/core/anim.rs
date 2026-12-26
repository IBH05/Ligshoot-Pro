/// Muelle críticamente amortiguado (casi): rápido y con un rebote mínimo.
#[derive(Clone, Copy, Debug)]
pub struct Spring {
    pub value: f32,
    pub target: f32,
    velocity: f32,
}

const STIFFNESS: f32 = 420.0;
const DAMPING: f32 = 34.0;

impl Spring {
    pub fn new(value: f32) -> Self {
        Spring {
            value,
            target: value,
            velocity: 0.0,
        }
    }

    pub fn step(&mut self, seconds: f32) {
        // Pasos cortos: estable aunque el sistema se retrase en avisar.
        let mut left = seconds.min(0.1);
        while left > 0.0 {
            let dt = left.min(0.004);
            let force = (self.target - self.value) * STIFFNESS - self.velocity * DAMPING;
            self.velocity += force * dt;
            self.value += self.velocity * dt;
            left -= dt;
        }
        if self.resting() {
            self.value = self.target;
            self.velocity = 0.0;
        }
    }

    pub fn resting(&self) -> bool {
        (self.target - self.value).abs() < 0.3 && self.velocity.abs() < 4.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reaches_the_target_and_stops() {
        let mut spring = Spring::new(100.0);
        spring.target = 400.0;
        for _ in 0..90 {
            spring.step(1.0 / 60.0);
        }
        assert!(spring.resting());
        assert_eq!(spring.value, 400.0);
    }

    #[test]
    fn a_long_pause_does_not_blow_it_up() {
        let mut spring = Spring::new(0.0);
        spring.target = 100.0;
        spring.step(30.0);
        assert!((0.0..=130.0).contains(&spring.value));
    }
}
