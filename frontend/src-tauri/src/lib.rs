use rand::Rng;
use serde::Serialize;
use std::io::Write;
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;
use tauri::{AppHandle, Manager, RunEvent};

#[derive(Clone, Serialize)]
struct BackendConnection {
    base_url: String,
    auth_token: String,
}

struct BackendState {
    connection: BackendConnection,
    port: u16,
    child: Mutex<Option<Child>>,
    #[cfg(windows)]
    job_handle: Mutex<isize>,
}

fn find_free_loopback_port() -> u16 {
    TcpListener::bind(("127.0.0.1", 0))
        .expect("Failed to bind ephemeral localhost port")
        .local_addr()
        .expect("Failed to inspect bound port")
        .port()
}

fn generate_session_token() -> String {
    let mut bytes = [0u8; 32];
    rand::thread_rng().fill(&mut bytes);
    bytes.iter().map(|b| format!("{:02x}", b)).collect()
}

/// Locate the repository root when running in `tauri dev` mode.
fn detect_dev_repo_root() -> Option<PathBuf> {
    let cwd = std::env::current_dir().ok()?;
    for candidate in [cwd.clone(), cwd.join(".."), cwd.join("..").join("..")] {
        if candidate.join("scripts").join("run_backend.py").is_file() {
            return candidate.canonicalize().ok().or(Some(candidate));
        }
    }
    None
}

#[cfg(windows)]
fn attach_kill_on_close_job(child: &Child) -> isize {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return 0;
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const std::ffi::c_void,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        AssignProcessToJobObject(job, child.as_raw_handle() as _);
        job as isize
    }
}

fn spawn_managed_backend(
    app: &AppHandle,
    port: u16,
    llama_port: u16,
    auth_token: &str,
) -> Result<(Child, isize), String> {
    let app_data_dir = app
        .path()
        .app_data_dir()
        .map_err(|e| format!("Failed to resolve OS app data dir: {e}"))?;
    let app_local_dir = app
        .path()
        .app_local_data_dir()
        .unwrap_or_else(|_| app_data_dir.clone());

    let resource_dir = app.path().resource_dir().ok();
    let exe_name = if cfg!(windows) {
        "localmind-backend.exe"
    } else {
        "localmind-backend"
    };
    let llama_exe = if cfg!(windows) {
        "llama-server.exe"
    } else {
        "llama-server"
    };

    let bundled_backend = resource_dir
        .as_ref()
        .map(|r| r.join("backend").join(exe_name))
        .filter(|p| p.is_file());

    let (mut cmd, data_dir, models_dir, research_dir, llama_bin): (
        Command,
        PathBuf,
        PathBuf,
        PathBuf,
        PathBuf,
    ) = if let Some(sidecar_exe) = bundled_backend {
        let data_dir = app_data_dir.join("data");
        let models_dir = app_local_dir.join("models");
        let research_dir = app_data_dir.join("research");
        let llama_bin = resource_dir
            .as_ref()
            .map(|r| r.join("llama.cpp").join(llama_exe))
            .unwrap_or_else(|| PathBuf::from(llama_exe));
        (Command::new(sidecar_exe), data_dir, models_dir, research_dir, llama_bin)
    } else if let Some(repo_root) = detect_dev_repo_root() {
        let venv_python = if cfg!(windows) {
            repo_root
                .join("backend")
                .join(".venv")
                .join("Scripts")
                .join("python.exe")
        } else {
            repo_root.join("backend").join(".venv").join("bin").join("python")
        };
        let mut c = Command::new(venv_python);
        c.arg(repo_root.join("scripts").join("run_backend.py"));
        (
            c,
            repo_root.join("data"),
            repo_root.join("models"),
            repo_root.join("research"),
            repo_root.join("tools").join("llama.cpp").join(llama_exe),
        )
    } else {
        return Err("Could not locate bundled localmind-backend executable or development workspace.".into());
    };

    let embedding_dir = models_dir.join("embeddings").join("multilingual-e5-small");
    let _ = std::fs::create_dir_all(&data_dir);
    let _ = std::fs::create_dir_all(&models_dir);
    let _ = std::fs::create_dir_all(&research_dir);

    cmd.args([
        "--host",
        "127.0.0.1",
        "--port",
        &port.to_string(),
        "--llama-port",
        &llama_port.to_string(),
        "--data-dir",
        &path_str(&data_dir),
        "--models-dir",
        &path_str(&models_dir),
        "--research-dir",
        &path_str(&research_dir),
        "--embedding-dir",
        &path_str(&embedding_dir),
        "--llama-bin",
        &path_str(&llama_bin),
        "--auth-token",
        auth_token,
    ])
    .stdin(Stdio::null())
    .stdout(Stdio::null())
    .stderr(Stdio::null());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    let child = cmd
        .spawn()
        .map_err(|e| format!("Failed to spawn managed Python backend sidecar: {e}"))?;

    #[cfg(windows)]
    let job_handle = attach_kill_on_close_job(&child);
    #[cfg(not(windows))]
    let job_handle: isize = 0;

    Ok((child, job_handle))
}

fn path_str(p: &Path) -> String {
    p.to_string_lossy().to_string()
}

fn request_graceful_backend_shutdown(port: u16, token: &str) {
    if let Ok(mut stream) = TcpStream::connect_timeout(
        &format!("127.0.0.1:{port}").parse().unwrap(),
        Duration::from_millis(400),
    ) {
        let _ = stream.set_write_timeout(Some(Duration::from_millis(400)));
        let req = format!(
            "POST /api/system/shutdown HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-LocalMind-Token: {token}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        );
        let _ = stream.write_all(req.as_bytes());
        let _ = stream.flush();
    }
}

fn shutdown_managed_backend(state: &BackendState) {
    request_graceful_backend_shutdown(state.port, &state.connection.auth_token);
    std::thread::sleep(Duration::from_millis(450));

    if let Ok(mut guard) = state.child.lock() {
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    #[cfg(windows)]
    if let Ok(mut job_guard) = state.job_handle.lock() {
        let handle = *job_guard;
        if handle != 0 {
            unsafe {
                windows_sys::Win32::Foundation::CloseHandle(handle as _);
            }
            *job_guard = 0;
        }
    }
}

#[tauri::command]
fn get_backend_config(state: tauri::State<'_, BackendState>) -> BackendConnection {
    state.connection.clone()
}

#[tauri::command]
fn set_app_zoom(app: AppHandle, scale: f64) -> Result<f64, String> {
    let clamped = scale.clamp(0.75, 2.0);
    if let Some(window) = app.get_webview_window("main") {
        window
            .set_zoom(clamped)
            .map_err(|e| format!("Failed to apply WebView zoom: {e}"))?;
    }
    Ok(clamped)
}

#[tauri::command]
fn open_folder_in_explorer(path: String) -> Result<(), String> {
    let dir = PathBuf::from(&path);
    if !dir.is_dir() {
        return Err(format!("Directory does not exist: {path}"));
    }
    #[cfg(target_os = "windows")]
    {
        Command::new("explorer.exe")
            .arg(&dir)
            .spawn()
            .map_err(|e| format!("Failed to open Explorer: {e}"))?;
    }
    #[cfg(target_os = "linux")]
    {
        Command::new("xdg-open")
            .arg(&dir)
            .spawn()
            .map_err(|e| format!("Failed to open file manager: {e}"))?;
    }
    #[cfg(target_os = "macos")]
    {
        Command::new("open")
            .arg(&dir)
            .spawn()
            .map_err(|e| format!("Failed to open Finder: {e}"))?;
    }
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port = find_free_loopback_port();
    let llama_port = find_free_loopback_port();
    let auth_token = generate_session_token();

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_window_state::Builder::default().build())
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .manage(BackendState {
            connection: BackendConnection {
                base_url: format!("http://127.0.0.1:{port}"),
                auth_token: auth_token.clone(),
            },
            port,
            child: Mutex::new(None),
            #[cfg(windows)]
            job_handle: Mutex::new(0),
        })
        .setup(move |app| {
            let handle = app.handle();
            match spawn_managed_backend(handle, port, llama_port, &auth_token) {
                Ok((child, job_handle)) => {
                    let state = handle.state::<BackendState>();
                    if let Ok(mut guard) = state.child.lock() {
                        *guard = Some(child);
                    }
                    #[cfg(windows)]
                    if let Ok(mut jg) = state.job_handle.lock() {
                        *jg = job_handle;
                    };
                }
                Err(err) => {
                    eprintln!("[LocalMind Desktop] {err}");
                }
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_backend_config,
            set_app_zoom,
            open_folder_in_explorer
        ])
        .build(tauri::generate_context!())
        .expect("Failed to build LocalMind AI Tauri desktop application");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit) {
            let state = app_handle.state::<BackendState>();
            shutdown_managed_backend(&state);
        }
    });
}
