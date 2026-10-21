//! Tauri shell: manage FastAPI sidecar lifecycle.
//!
//! Dev mode: set `XIANYU_EXTERNAL_BACKEND=1` and run uvicorn yourself.
//! Production: spawns `binaries/fastapi-server`, kills it on exit, and evicts a
//! stale xianyu-client backend still holding port 8000 before spawning.

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, RunEvent, WindowEvent};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

const PORT: u16 = 8000;

/// Helper command that never flashes a console window on Windows.
fn quiet_cmd(program: &str) -> std::process::Command {
    #[allow(unused_mut)]
    let mut c = std::process::Command::new(program);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        c.creation_flags(CREATE_NO_WINDOW);
    }
    c
}

struct Sidecar(Mutex<Option<CommandChild>>);

fn should_use_external_backend() -> bool {
    std::env::var("XIANYU_EXTERNAL_BACKEND").unwrap_or_default() == "1"
        || std::env::var("XIANYU_DEV").unwrap_or_default() == "1"
}

#[tauri::command]
fn backend_mode() -> String {
    if should_use_external_backend() { "external".into() } else { "sidecar".into() }
}

#[tauri::command]
#[allow(deprecated)]
fn open_path(app: tauri::AppHandle, path: String) -> Result<(), String> {
    app.shell().open(path, None).map_err(|e| e.to_string())
}

fn http(method: &str, path: &str) -> Option<String> {
    let addr: SocketAddr = format!("127.0.0.1:{PORT}").parse().ok()?;
    let mut s = TcpStream::connect_timeout(&addr, Duration::from_millis(500)).ok()?;
    s.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
    let req = format!(
        "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Xianyu-Shutdown: 1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
    );
    s.write_all(req.as_bytes()).ok()?;
    let mut buf = String::new();
    let _ = s.read_to_string(&mut buf);
    Some(buf)
}

fn port_in_use() -> bool {
    let addr: SocketAddr = format!("127.0.0.1:{PORT}").parse().unwrap();
    TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok()
}

/// Kill processes named fastapi-server listening on PORT (old builds lack /api/shutdown).
fn kill_stale_by_port() {
    #[cfg(unix)]
    {
        if let Ok(out) = quiet_cmd("lsof")
            .args(["-nP", &format!("-iTCP:{PORT}"), "-sTCP:LISTEN", "-Fpc"])
            .output()
        {
            let text = String::from_utf8_lossy(&out.stdout);
            let mut pid: Option<String> = None;
            for line in text.lines() {
                if let Some(p) = line.strip_prefix('p') {
                    pid = Some(p.to_string());
                } else if let Some(c) = line.strip_prefix('c') {
                    if c.contains("fastapi-server") {
                        if let Some(p) = &pid {
                            eprintln!("[sidecar] killing stale fastapi-server pid {p}");
                            let _ = quiet_cmd("kill").arg(p).status();
                        }
                    }
                }
            }
        }
    }
    #[cfg(windows)]
    {
        // Only kill the PID that LISTENs on our port, never every process by name.
        if let Ok(out) = quiet_cmd("netstat").args(["-ano", "-p", "TCP"]).output() {
            let text = String::from_utf8_lossy(&out.stdout);
            let needle = format!("127.0.0.1:{PORT}");
            for line in text.lines() {
                let cols: Vec<&str> = line.split_whitespace().collect();
                if cols.len() >= 5 && cols[1] == needle && cols[3].eq_ignore_ascii_case("LISTENING") {
                    let pid = cols[4];
                    let name = quiet_cmd("tasklist")
                        .args(["/FI", &format!("PID eq {pid}"), "/NH"])
                        .output()
                        .map(|o| String::from_utf8_lossy(&o.stdout).to_lowercase())
                        .unwrap_or_default();
                    if name.contains("fastapi-server") {
                        eprintln!("[sidecar] killing stale fastapi-server pid {pid}");
                        let _ = quiet_cmd("taskkill").args(["/F", "/T", "/PID", pid]).status();
                    }
                }
            }
        }
    }
}

fn evict_stale_backend() {
    if !port_in_use() {
        return;
    }
    let health = http("GET", "/api/health").unwrap_or_default();
    let ours = health.contains("\"app\":\"xianyu-client\"") || health.contains("goofish_cli");
    if !ours {
        eprintln!("[sidecar] port {PORT} is used by another program; not touching it");
        return;
    }
    eprintln!("[sidecar] stale xianyu backend on {PORT}, asking it to shut down");
    let _ = http("POST", "/api/shutdown");
    for _ in 0..20 {
        if !port_in_use() { return; }
        std::thread::sleep(Duration::from_millis(200));
    }
    kill_stale_by_port();
    for _ in 0..20 {
        if !port_in_use() { return; }
        std::thread::sleep(Duration::from_millis(200));
    }
    eprintln!("[sidecar] warning: port {PORT} still in use");
}

fn try_spawn_sidecar(app: &tauri::AppHandle) {
    if should_use_external_backend() {
        eprintln!("[sidecar] external backend mode — not spawning");
        return;
    }
    evict_stale_backend();
    match app.shell().sidecar("fastapi-server") {
        Ok(cmd) => match cmd
            .env("XIANYU_PARENT_PID", std::process::id().to_string())
            .spawn()
        {
            Ok((_rx, child)) => {
                eprintln!("[sidecar] fastapi-server spawned pid {}", child.pid());
                *app.state::<Sidecar>().0.lock().unwrap() = Some(child);
            }
            Err(e) => eprintln!("[sidecar] spawn failed ({e})"),
        },
        Err(e) => eprintln!("[sidecar] binary not found ({e})"),
    }
}

fn kill_sidecar(app: &tauri::AppHandle) {
    if let Some(state) = app.try_state::<Sidecar>() {
        if let Some(child) = state.0.lock().unwrap().take() {
            eprintln!("[sidecar] stopping fastapi-server pid {}", child.pid());
            // PyInstaller onefile: the spawned pid is the bootloader; SIGKILL on it
            // would orphan the real server. Ask the server to exit first.
            let _ = http("POST", "/api/shutdown");
            for _ in 0..10 {
                if !port_in_use() { break; }
                std::thread::sleep(Duration::from_millis(100));
            }
            let _ = child.kill();
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_notification::init())
        .manage(Sidecar(Mutex::new(None)))
        .setup(|app| {
            try_spawn_sidecar(app.handle());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::Destroyed = event {
                kill_sidecar(window.app_handle());
            }
        })
        .invoke_handler(tauri::generate_handler![backend_mode, open_path])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| match event {
            RunEvent::ExitRequested { .. } | RunEvent::Exit => kill_sidecar(app),
            _ => {}
        });
}
