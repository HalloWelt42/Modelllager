#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    process::{Child, ChildStdin, Command, Stdio},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc, Arc, Mutex,
    },
    time::Duration,
};
use tauri::menu::{MenuBuilder, MenuItemBuilder, SubmenuBuilder};
use tauri::{Emitter, Manager};

type Reply = Result<Value, String>;

struct Worker {
    input: Mutex<Option<ChildStdin>>,
    child: Mutex<Child>,
    pending: Arc<Mutex<HashMap<u64, mpsc::Sender<Reply>>>>,
    sequence: AtomicU64,
}

impl Worker {
    fn launch(data_dir: &std::path::Path) -> Result<Self, String> {
        let mut command;
        if cfg!(debug_assertions) {
            let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                .parent()
                .unwrap();
            let python = if cfg!(windows) {
                root.join(".venv/Scripts/python.exe")
            } else {
                root.join(".venv/bin/python")
            };
            command = Command::new(python);
            command.arg(root.join("worker/main.py"));
        } else {
            let exe = std::env::current_exe().map_err(|e| e.to_string())?;
            let name = if cfg!(windows) {
                "modelllager-worker.exe"
            } else {
                "modelllager-worker"
            };
            command = Command::new(exe.parent().ok_or("Anwendungspfad fehlt")?.join(name));
        }
        let mut child = command
            .arg("--data-dir")
            .arg(data_dir)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit())
            .spawn()
            .map_err(|e| format!("Übertragungsprozess konnte nicht gestartet werden: {e}"))?;
        let input = child.stdin.take().ok_or("Eingabekanal fehlt")?;
        let output = child.stdout.take().ok_or("Ausgabekanal fehlt")?;
        let pending = Arc::new(Mutex::new(HashMap::<u64, mpsc::Sender<Reply>>::new()));
        let replies = pending.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Ok(message) = serde_json::from_str::<Value>(&line) {
                    if let Some(id) = message["id"].as_u64() {
                        if let Some(sender) = replies.lock().unwrap().remove(&id) {
                            let result = if let Some(error) = message["error"].as_str() {
                                Err(error.to_string())
                            } else {
                                Ok(message["result"].clone())
                            };
                            let _ = sender.send(result);
                        }
                    }
                }
            }
            for (_, sender) in replies.lock().unwrap().drain() {
                let _ = sender.send(Err(
                    "Der Übertragungsprozess wurde beendet. Bitte die App neu starten.".into(),
                ));
            }
        });
        Ok(Self {
            input: Mutex::new(Some(input)),
            child: Mutex::new(child),
            pending,
            sequence: AtomicU64::new(1),
        })
    }

    fn request(&self, method: String, params: Value) -> Reply {
        let id = self.sequence.fetch_add(1, Ordering::Relaxed);
        let (sender, receiver) = mpsc::channel();
        self.pending.lock().unwrap().insert(id, sender);
        let payload = json!({ "id": id, "method": method, "params": params }).to_string() + "\n";
        let sent = self
            .input
            .lock()
            .unwrap()
            .as_mut()
            .ok_or("Der Eingabekanal ist geschlossen".to_string())
            .and_then(|input| {
                input
                    .write_all(payload.as_bytes())
                    .and_then(|_| input.flush())
                    .map_err(|e| e.to_string())
            });
        if let Err(error) = sent {
            self.pending.lock().unwrap().remove(&id);
            return Err(error);
        }
        let reply = receiver
            .recv_timeout(Duration::from_secs(7200))
            .map_err(|_| "Der Vorgang hat nicht rechtzeitig geantwortet.".to_string());
        self.pending.lock().unwrap().remove(&id);
        reply?
    }

    fn shutdown(&self) {
        self.input.lock().unwrap().take();
        let mut child = self.child.lock().unwrap();
        for _ in 0..30 {
            if child.try_wait().ok().flatten().is_some() {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

#[tauri::command]
async fn worker_request(
    worker: tauri::State<'_, Arc<Worker>>,
    method: String,
    params: Value,
) -> Reply {
    let worker = worker.inner().clone();
    tauri::async_runtime::spawn_blocking(move || worker.request(method, params))
        .await
        .map_err(|e| e.to_string())?
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_window_state::Builder::default().build())
        .setup(|app| {
            let folder = std::env::var_os("MODELLLAGER_DATA_DIR")
                .map(std::path::PathBuf::from)
                .unwrap_or(app.path().app_data_dir()?);
            std::fs::create_dir_all(&folder)?;
            let worker = Worker::launch(&folder).map_err(std::io::Error::other)?;
            app.manage(Arc::new(worker));
            let application = SubmenuBuilder::new(app, "Modelllager")
                .about_with_text("Über Modelllager", None)
                .separator()
                .item(
                    &MenuItemBuilder::with_id("settings", "Einstellungen...")
                        .accelerator("CmdOrCtrl+,")
                        .build(app)?,
                )
                .separator()
                .hide_with_text("Modelllager ausblenden")
                .hide_others_with_text("Andere ausblenden")
                .show_all_with_text("Alle einblenden")
                .separator()
                .quit_with_text("Modelllager beenden")
                .build()?;
            let file = SubmenuBuilder::new(app, "Ablage")
                .item(
                    &MenuItemBuilder::with_id("erfassen", "Bestand neu erfassen")
                        .accelerator("CmdOrCtrl+R")
                        .build(app)?,
                )
                .separator()
                .close_window_with_text("Fenster schließen")
                .build()?;
            let edit = SubmenuBuilder::new(app, "Bearbeiten")
                .undo_with_text("Rückgängig")
                .redo_with_text("Wiederholen")
                .separator()
                .cut_with_text("Ausschneiden")
                .copy_with_text("Kopieren")
                .paste_with_text("Einfügen")
                .select_all_with_text("Alles auswählen")
                .build()?;
            let view = SubmenuBuilder::new(app, "Darstellung")
                .item(
                    &MenuItemBuilder::with_id("bestand", "Bestand")
                        .accelerator("CmdOrCtrl+1")
                        .build(app)?,
                )
                .item(
                    &MenuItemBuilder::with_id("katalog", "Katalog")
                        .accelerator("CmdOrCtrl+2")
                        .build(app)?,
                )
                .item(
                    &MenuItemBuilder::with_id("auftraege", "Aufträge")
                        .accelerator("CmdOrCtrl+3")
                        .build(app)?,
                )
                .separator()
                .item(
                    &MenuItemBuilder::with_id("font-increase", "Schrift vergrößern")
                        .accelerator("CmdOrCtrl+Equal")
                        .build(app)?,
                )
                .item(
                    &MenuItemBuilder::with_id("font-decrease", "Schrift verkleinern")
                        .accelerator("CmdOrCtrl+Minus")
                        .build(app)?,
                )
                .item(
                    &MenuItemBuilder::with_id("font-reset", "Schriftgröße zurücksetzen")
                        .accelerator("CmdOrCtrl+0")
                        .build(app)?,
                )
                .separator()
                .text("theme-light", "Heller Modus")
                .text("theme-dark", "Dunkler Modus")
                .text("theme-system", "Systemdarstellung folgen")
                .build()?;
            let window = SubmenuBuilder::new(app, "Fenster")
                .minimize_with_text("Im Dock ablegen")
                .maximize_with_text("Zoomen")
                .build()?;
            app.set_menu(
                MenuBuilder::new(app)
                    .items(&[&application, &file, &edit, &view, &window])
                    .build()?,
            )?;
            Ok(())
        })
        .on_menu_event(|app, event| {
            let _ = app.emit("desktop-action", event.id().as_ref());
        })
        .invoke_handler(tauri::generate_handler![worker_request])
        .build(tauri::generate_context!())
        .expect("Die Anwendung konnte nicht gestartet werden");
    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            handle.state::<Arc<Worker>>().shutdown();
        }
    });
}
