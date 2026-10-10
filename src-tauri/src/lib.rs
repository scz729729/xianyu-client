//! Tauri shell: manage FastAPI sidecar lifecycle.
//!
//! Dev mode: set `XIANYU_EXTERNAL_BACKEND=1` and run uvicorn yourself.
//! Production: place platform-suffixed binaries under `binaries/` per
//! `tauri.conf.json` `bundle.externalBin` (`binaries/fastapi-server`).

use tauri::Manager;
use tauri_plugin_shell::ShellExt;

fn should_use_external_backend() -> bool {
    std::env::var("XIANYU_EXTERNAL_BACKEND").unwrap_or_default() == "1"
        || std::env::var("XIANYU_DEV").unwrap_or_default() == "1"
}

#[tauri::command]
fn backend_mode() -> String {
    if should_use_external_backend() {
        "external".into()
    } else {
        "sidecar".into()
    }
}

fn try_spawn_sidecar(app: &tauri::AppHandle) {
    if should_use_external_backend() {
        eprintln!("[sidecar] external backend mode — not spawning");
        return;
    }

    match app.shell().sidecar("fastapi-server") {
        Ok(cmd) => match cmd.spawn() {
            Ok(_) => eprintln!("[sidecar] fastapi-server spawned"),
            Err(e) => eprintln!(
                "[sidecar] spawn failed ({e}). Dev tip: export XIANYU_EXTERNAL_BACKEND=1 and run uvicorn."
            ),
        },
        Err(e) => eprintln!(
            "[sidecar] binary not found ({e}). Build with scripts/build-sidecar.sh or use external uvicorn."
        ),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            try_spawn_sidecar(app.handle());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![backend_mode])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
