//! Cuando la isla forma parte de QuickSnap: quién la lanzó y cómo hablarle.

use std::io::Write;

#[derive(Clone, Debug, PartialEq)]
pub struct Host {
    pub pid: u32,
    pub pipe: String,
}

impl Host {
    /// `--host <pid> --pipe <nombre>`; sin ellos la isla va por su cuenta.
    pub fn from_args(args: &[String]) -> Option<Self> {
        let value = |name: &str| {
            let at = args.iter().position(|a| a == name)?;
            args.get(at + 1)
        };
        Some(Host {
            pid: value("--host")?.parse().ok()?,
            pipe: value("--pipe")?.clone(),
        })
    }

    pub fn send(&self, message: &str) {
        let path = format!(r"\\.\pipe\{}", self.pipe);
        let pipe = std::fs::OpenOptions::new().write(true).open(path);
        if let Ok(mut pipe) = pipe {
            let _ = pipe.write_all(message.as_bytes());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Host;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(|s| (*s).to_owned()).collect()
    }

    /// Necesita a QuickSnap (o un doble) escuchando en ISLA_PIPE.
    #[test]
    #[ignore = "necesita un canal abierto"]
    fn reaches_a_real_channel() {
        let pipe = std::env::var("ISLA_PIPE").expect("falta ISLA_PIPE");
        Host { pid: 0, pipe }.send("--capture");
    }

    #[test]
    fn needs_both_values() {
        let host = Host::from_args(&args(&["--host", "12", "--pipe", "QuickSnap-ana"]));
        assert_eq!(
            host.map(|h| (h.pid, h.pipe)),
            Some((12, "QuickSnap-ana".into()))
        );
        assert_eq!(
            Host::from_args(&args(&["--host", "x", "--pipe", "p"])),
            None
        );
        assert_eq!(Host::from_args(&args(&["--pipe", "p"])), None);
    }
}
