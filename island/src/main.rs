// Sin consola en la versión final.
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod core;
mod host;
mod platform;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.first().map(String::as_str) {
        // Dibuja cada estado a PNG, para revisar el diseño sin abrir la ventana.
        Some("--preview") => platform::preview(args.get(1).map_or(".", String::as_str)),
        _ => platform::run(host::Host::from_args(&args)),
    };
    if let Err(error) = result {
        platform::fatal(&error);
        std::process::exit(1);
    }
}
