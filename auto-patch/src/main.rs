#![cfg_attr(windows, windows_subsystem = "windows")]

mod platform;

use fs2::FileExt;
use schemars::{JsonSchema, schema_for};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{Value, json};
use std::{
    env,
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

type Result<T> = std::result::Result<T, Failure>;

#[derive(Debug, Serialize)]
struct Failure {
    code: &'static str,
    message: String,
}

fn fail(code: &'static str, message: impl Into<String>) -> Failure {
    Failure {
        code,
        message: message.into(),
    }
}

impl From<std::io::Error> for Failure {
    fn from(error: std::io::Error) -> Self {
        fail("io_error", error.to_string())
    }
}
impl From<serde_json::Error> for Failure {
    fn from(error: serde_json::Error) -> Self {
        fail("invalid_json", error.to_string())
    }
}

fn yes() -> bool {
    true
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Config {
    revision: u64,
    enabled: bool,
    allow_compatible: bool,
    app_dir: PathBuf,
    python: PathBuf,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Setup {
    app_dir: PathBuf,
    python: PathBuf,
}

#[derive(Default, Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct Empty {}

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct Change {
    #[serde(default = "yes")]
    dry_run: bool,
}

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct Configure {
    enabled: bool,
    expected_revision: u64,
    #[serde(default = "yes")]
    dry_run: bool,
}

#[derive(Deserialize, JsonSchema)]
#[serde(tag = "command", content = "input", deny_unknown_fields)]
enum BatchItem {
    #[serde(rename = "status")]
    Status(Empty),
    #[serde(rename = "apply")]
    Apply(Change),
    #[serde(rename = "restore")]
    Restore(Change),
    #[serde(rename = "configure")]
    Configure(Configure),
    #[serde(rename = "launch")]
    Launch(Empty),
}

#[derive(Deserialize, JsonSchema)]
#[serde(deny_unknown_fields)]
struct Batch {
    items: Vec<BatchItem>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Invocation {
    command: String,
    input: Value,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
struct Observation {
    version: String,
    sha256: String,
    #[serde(rename = "supportedOriginal")]
    supported_original: bool,
    #[serde(rename = "compatibleModules")]
    compatible_modules: bool,
    #[serde(rename = "koreanPatchDetected")]
    korean_patch_detected: bool,
    #[serde(rename = "managedPatch")]
    managed_patch: bool,
    #[serde(rename = "patchCurrent")]
    patch_current: bool,
}

#[derive(Debug, PartialEq)]
enum Plan {
    Current,
    Blocked,
    WaitForExit,
    Apply,
}

fn plan(status: &Observation, config: &Config, running: bool) -> Plan {
    if status.patch_current {
        return Plan::Current;
    }
    let eligible = status.supported_original
        || (config.allow_compatible && status.compatible_modules)
        || status.managed_patch;
    if !eligible || (status.korean_patch_detected && !status.managed_patch) {
        return Plan::Blocked;
    }
    if running {
        Plan::WaitForExit
    } else {
        Plan::Apply
    }
}

fn clock_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}

fn read_json<T: DeserializeOwned>(path: &Path) -> Result<T> {
    Ok(serde_json::from_slice(&fs::read(path)?)?)
}

fn atomic_json(path: &Path, value: &impl Serialize) -> Result<()> {
    fs::create_dir_all(
        path.parent()
            .ok_or_else(|| fail("invalid_path", "Missing parent folder"))?,
    )?;
    let temporary = path.with_extension(format!("{}.{}.tmp", std::process::id(), clock_ms()));
    let result = (|| {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&temporary)?;
        file.write_all(&serde_json::to_vec_pretty(value)?)?;
        file.sync_all()?;
        drop(file);
        platform::replace(&temporary, path)?;
        Ok(())
    })();
    if temporary.exists() {
        let _ = fs::remove_file(&temporary);
    }
    result
}

fn lock(path: &Path) -> Result<File> {
    fs::create_dir_all(
        path.parent()
            .ok_or_else(|| fail("invalid_path", "Missing parent folder"))?,
    )?;
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(path)?;
    FileExt::try_lock_exclusive(&file).map_err(|error| {
        if error.kind() == std::io::ErrorKind::WouldBlock
            || matches!(error.raw_os_error(), Some(32 | 33))
        {
            fail("busy", "Another operation is using this local state")
        } else {
            error.into()
        }
    })?;
    Ok(file)
}

fn hidden(command: &mut Command) -> &mut Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000); // CREATE_NO_WINDOW
    }
    command
}

// Pipe output is drained concurrently; neither a full pipe nor a stuck child can
// hang the launcher or an MCP request. A timeout is reported without resending.
fn output(mut command: Command, timeout: Duration) -> Result<std::process::Output> {
    hidden(&mut command)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = command.spawn()?;
    let stdout = child.stdout.take().unwrap();
    let stderr = child.stderr.take().unwrap();
    let reader = |mut pipe: Box<dyn Read + Send>| {
        thread::spawn(move || {
            let mut retained = Vec::new();
            let mut buffer = [0u8; 8192];
            loop {
                let size = pipe.read(&mut buffer)?;
                if size == 0 {
                    break;
                }
                if retained.len() + size > 1_048_576 {
                    return Err(std::io::Error::other("Child output exceeded 1 MiB"));
                }
                retained.extend_from_slice(&buffer[..size]);
            }
            Ok(retained)
        })
    };
    let out_thread = reader(Box::new(stdout));
    let err_thread = reader(Box::new(stderr));
    let started = Instant::now();
    let status = loop {
        if let Some(status) = child.try_wait()? {
            break status;
        }
        if started.elapsed() >= timeout {
            let _ = child.kill();
            let _ = child.wait();
            return Err(fail(
                "engine_timeout",
                "Patch process timed out; inspect status before retrying",
            ));
        }
        thread::sleep(Duration::from_millis(40));
    };
    let collect = |handle: thread::JoinHandle<std::io::Result<Vec<u8>>>| -> Result<Vec<u8>> {
        handle
            .join()
            .map_err(|_| fail("engine_io", "Output reader failed"))?
            .map_err(Into::into)
    };
    Ok(std::process::Output {
        status,
        stdout: collect(out_thread)?,
        stderr: collect(err_thread)?,
    })
}

struct App {
    root: PathBuf,
}

impl App {
    fn setup(&self, input: Setup) -> Result<Value> {
        let _operation = lock(&self.state("operation.lock"))?;
        let config = Config {
            revision: 1,
            enabled: false,
            allow_compatible: true,
            app_dir: fs::canonicalize(input.app_dir)?,
            python: fs::canonicalize(input.python)?,
        };
        self.validate(&config)?;
        if self.state("config.json").exists() {
            let current = self.config()?;
            if current.app_dir != config.app_dir || current.python != config.python {
                return Err(fail(
                    "installation_conflict",
                    "Existing installation paths were preserved",
                ));
            }
            return Ok(json!({"state":"already_configured","revision":current.revision}));
        }
        atomic_json(&self.state("config.json"), &config)?;
        Ok(json!({"state":"configured","revision":config.revision}))
    }
    fn state(&self, name: &str) -> PathBuf {
        self.root.join(".auto-state").join(name)
    }
    fn config(&self) -> Result<Config> {
        read_json(&self.state("config.json"))
    }
    fn validate(&self, config: &Config) -> Result<()> {
        if !config.app_dir.is_absolute()
            || !config.app_dir.join("Antigravity.exe").is_file()
            || !config.app_dir.join("resources/app.asar").is_file()
            || !config.python.is_absolute()
            || !config.python.is_file()
            || !self.root.join("patch.py").is_file()
        {
            return Err(fail(
                "invalid_installation",
                "App, Python and patch files must exist at their configured absolute paths",
            ));
        }
        Ok(())
    }
    fn engine(&self, config: &Config, action: &str) -> Result<Value> {
        self.validate(config)?;
        let mut command = Command::new(&config.python);
        command
            .arg("-B")
            .arg("-X")
            .arg("utf8")
            .arg(self.root.join("patch.py"))
            .arg(action)
            .arg("--app-dir")
            .arg(&config.app_dir)
            .arg("--state-dir")
            .arg(self.root.join(".patch-state"))
            .current_dir(&self.root)
            .env("PYTHONIOENCODING", "utf-8");
        if config.allow_compatible {
            command.arg("--allow-compatible");
        }
        if action == "install" {
            // The user enabled automatic patching; confirm the live write explicitly
            // so patch.py's approval gate stays meaningful for manual CLI use.
            command.arg("--approve-live-install");
        }
        let result = output(command, Duration::from_secs(30))?;
        if !result.status.success() {
            return Err(fail(
                "patch_rejected",
                String::from_utf8_lossy(&result.stderr).trim().to_string(),
            ));
        }
        Ok(serde_json::from_slice(&result.stdout)?)
    }
    fn observe(&self, config: &Config) -> Result<Observation> {
        Ok(serde_json::from_value(self.engine(config, "status")?)?)
    }
    fn running(&self, config: &Config) -> Result<bool> {
        platform::app_running(&config.app_dir.join("Antigravity.exe"))
    }
    fn record(&self, state: &str, details: Value) -> Result<Value> {
        let value = json!({"state":state,"checked_at_unix_ms":clock_ms(),"details":details});
        atomic_json(&self.state("last-result.json"), &value)?;
        Ok(value)
    }
    fn status(&self) -> Result<Value> {
        let config = self.config()?;
        let patch = self.engine(&config, "status")?;
        let last: Value = read_json(&self.state("last-result.json")).unwrap_or(Value::Null);
        let watcher_running = match lock(&self.state("watcher.lock")) {
            Ok(file) => {
                drop(file);
                false
            }
            Err(error) if error.code == "busy" => true,
            Err(error) => return Err(error),
        };
        let startup = self
            .legacy_startup_command()
            .and_then(|expected| platform::startup_get().map(|actual| actual == Some(expected)));
        let startup_registered = matches!(&startup, Ok(true));
        let startup_error = startup.err();
        Ok(
            json!({"revision":config.revision,"enabled":config.enabled,"allow_compatible":config.allow_compatible,
            "app_dir":config.app_dir,"mode":if config.enabled {"on_launch"} else {"disabled"},"watcher_running":watcher_running,"startup_registered":startup_registered,"startup_error":startup_error,
            "app_running":self.running(&config)?,"patch":patch,"last_result":last,
            "policy":"check once on explicit launcher invocation; no background monitor or login startup; unknown modules require review"}),
        )
    }
    fn apply(&self, input: Change) -> Result<Value> {
        let _operation = lock(&self.state("operation.lock"))?;
        self.apply_inner(&self.config()?, input.dry_run)
    }
    fn apply_on_launch(&self) -> Result<Value> {
        let _operation = lock(&self.state("operation.lock"))?;
        // Reload under the same lock used by configure and restore. A queued launcher
        // that observed enabled=true earlier cannot undo a completed restore.
        let config = self.config()?;
        if !config.enabled {
            return Ok(json!({"state":"disabled"}));
        }
        self.apply_inner(&config, false)
    }
    fn apply_inner(&self, config: &Config, dry_run: bool) -> Result<Value> {
        let observed = self.observe(config)?;
        let selected = plan(&observed, config, self.running(config)?);
        if dry_run {
            return Ok(
                json!({"dry_run":true,"plan":format!("{selected:?}"),"version":observed.version,"sha256":observed.sha256}),
            );
        }
        match selected {
            Plan::Current => self.record("current", json!(observed)),
            Plan::Blocked => self.record("needs_review", json!(observed)),
            Plan::WaitForExit => {
                // Back up and build while open, but do not replace any live file.
                let prepared = self.engine(config, "prepare")?;
                if prepared["expectedInstalledSHA256"] == prepared["patchedSHA256"] {
                    return self.record("current", json!(self.observe(config)?));
                }
                self.record("waiting_for_app_exit", prepared)
            }
            Plan::Apply => {
                self.record(
                    "applying",
                    json!({"version":observed.version,"before_sha256":observed.sha256}),
                )?;
                self.engine(config, "prepare")?;
                // Python independently checks every matching process again and
                // compares the archive immediately before its atomic replacement.
                let installed = self.engine(config, "install")?;
                let after = self.observe(config)?;
                if !after.patch_current {
                    return Err(fail(
                        "verification_failed",
                        "Installed patch does not match the current source",
                    ));
                }
                self.record("applied", json!({"install":installed,"patch":after}))
            }
        }
    }
    fn restore(&self, input: Change) -> Result<Value> {
        let _operation = lock(&self.state("operation.lock"))?;
        let config = self.config()?;
        if config.enabled {
            return Err(fail(
                "disable_auto_first",
                "Disable automatic patching before restoring the English original",
            ));
        }
        if self.running(&config)? {
            return Err(fail("app_running", "Close Antigravity before restoring"));
        }
        if input.dry_run {
            return Ok(json!({"dry_run":true,"patch":self.engine(&config,"status")?}));
        }
        let result = self.engine(&config, "restore")?;
        self.record("restored", result)
    }
    fn legacy_startup_command(&self) -> Result<String> {
        let executable = env::current_exe()?;
        let value = format!(
            "\"{}\" --root \"{}\" watch",
            executable.display(),
            self.root.display()
        );
        Ok(value)
    }
    fn configure(&self, input: Configure) -> Result<Value> {
        let _operation = lock(&self.state("operation.lock"))?;
        let mut config = self.config()?;
        if config.revision != input.expected_revision {
            return Err(fail(
                "revision_conflict",
                "Read status and use the latest revision",
            ));
        }
        self.validate(&config)?;
        let expected_startup = self.legacy_startup_command()?;
        let old_startup = platform::startup_get()?;
        if old_startup
            .as_ref()
            .is_some_and(|value| value != &expected_startup)
        {
            return Err(fail(
                "startup_conflict",
                "The startup entry belongs to another installation; it was preserved",
            ));
        }
        if input.dry_run {
            return Ok(
                json!({"dry_run":true,"revision":config.revision,"enabled":input.enabled,"mode":if input.enabled {"on_launch"} else {"disabled"},"startup_registered":false}),
            );
        }
        config.enabled = input.enabled;
        config.revision = config
            .revision
            .checked_add(1)
            .ok_or_else(|| fail("revision_overflow", "Configuration revision is exhausted"))?;
        platform::startup_set(None)?;
        if let Err(error) = atomic_json(&self.state("config.json"), &config) {
            platform::startup_set(old_startup.as_deref())?;
            return Err(error);
        }
        Ok(
            json!({"revision":config.revision,"enabled":config.enabled,"mode":if config.enabled {"on_launch"} else {"disabled"},"startup_registered":false}),
        )
    }
    fn dispatch(&self, command: &str, input: Value) -> Result<Value> {
        match command {
            "status" => {
                let _: Empty = serde_json::from_value(input)?;
                self.status()
            }
            "apply" => self.apply(serde_json::from_value(input)?),
            "restore" => self.restore(serde_json::from_value(input)?),
            "configure" => self.configure(serde_json::from_value(input)?),
            "launch" => {
                let _: Empty = serde_json::from_value(input)?;
                self.launch()
            }
            "batch" => {
                let batch: Batch = serde_json::from_value(input)?;
                if batch.items.is_empty() || batch.items.len() > 8 {
                    return Err(fail("invalid_arguments", "batch requires 1..8 items"));
                }
                let mut results = Vec::new();
                for item in batch.items {
                    let result = match item {
                        BatchItem::Status(_) => self.status(),
                        BatchItem::Apply(input) => self.apply(input),
                        BatchItem::Restore(input) => self.restore(input),
                        BatchItem::Configure(input) => self.configure(input),
                        BatchItem::Launch(_) => self.launch(),
                    };
                    match result {
                        Ok(value) => results.push(json!({"ok":true,"value":value})),
                        Err(error) => {
                            results.push(json!({"ok":false,"error":error}));
                            return Ok(json!({"completed":false,"results":results}));
                        }
                    }
                }
                Ok(json!({"completed":true,"results":results}))
            }
            _ => Err(fail(
                "unknown_command",
                "Use describe to discover supported commands",
            )),
        }
    }
    fn launch(&self) -> Result<Value> {
        let _launch = lock(&self.state("launch.lock"))?;
        let config = self.config()?;
        self.validate(&config)?;
        if !self.running(&config)? {
            // If automatic patching has been disabled, launch does not undo a
            // deliberate restore. An unsupported app still launches normally.
            if config.enabled {
                let started = Instant::now();
                loop {
                    match self.apply_on_launch() {
                        Ok(_) => break,
                        Err(error)
                            if error.code == "busy"
                                && started.elapsed() < Duration::from_secs(35) =>
                        {
                            thread::sleep(Duration::from_millis(250))
                        }
                        Err(error) => {
                            self.record("deferred", json!({"error":error}))?;
                            break;
                        }
                    }
                }
            }
        }
        platform::spawn_detached(
            &config.app_dir.join("Antigravity.exe"),
            &[],
            &config.app_dir,
        )?;
        Ok(json!({"state":"launched","mode":"on_launch","background_worker":false}))
    }
}

fn describe() -> Value {
    fn item<T: JsonSchema>(name: &str, description: &str, read_only: bool) -> Value {
        json!({"name":name,"description":description,"inputSchema":schema_for!(T),
            "effects":{"readOnly":read_only,"idempotent":read_only || name == "apply" || name == "restore","external":false}})
    }
    json!({"contract":"local-command-v1","app":"antigravity-korean-ui","version":env!("CARGO_PKG_VERSION"),"commands":[
        item::<Empty>("status","설치된 한글 패치, 실행 시 1회 확인 설정과 남은 감시·시작 프로그램 상태를 조회합니다.",true),
        item::<Change>("apply","버전별 원본을 백업하고 호환되는 한글 패치를 재적용합니다. 실행 중인 앱은 닫지 않고 종료를 기다립니다. dry_run 기본값 true.",false),
        item::<Configure>("configure","현재 revision을 검사해 앱 실행 시 1회 패치 확인을 켜거나 끕니다. 기존 로그인 자동 실행을 해제하며 상주 프로세스를 시작하지 않습니다. dry_run 기본값 true.",false),
        item::<Change>("restore","자동 적용을 끈 뒤 종료된 앱을 해당 버전의 원본으로 복원합니다. dry_run 기본값 true.",false),
        item::<Empty>("launch","설정된 Antigravity를 실행합니다. 앱이 닫혀 있고 실행 시 확인이 켜져 있으면 호환되는 패치를 먼저 한 번 적용합니다. 확인 프로세스는 종료되며 감시를 시작하지 않습니다.",false),
        item::<Batch>("batch","최대 8개 명령을 순서대로 실행하고 첫 오류에서 중단합니다. 이전 완료 효과는 유지됩니다.",false)
    ]})
}

fn run() -> Result<Value> {
    let mut args: Vec<_> = env::args_os().skip(1).collect();
    let root = if args.first().is_some_and(|arg| arg == "--root") {
        if args.len() < 3 {
            return Err(fail(
                "invalid_arguments",
                "--root requires a folder and command",
            ));
        }
        let root = PathBuf::from(args.remove(1));
        args.remove(0);
        root
    } else {
        env::current_exe()?.parent().unwrap().to_path_buf()
    };
    let command = args.first().and_then(|arg| arg.to_str()).unwrap_or("help");
    if command == "describe" {
        return Ok(describe());
    }
    if command == "help" {
        return Ok(
            json!({"commands":["setup JSON(app_dir,python)","status","apply [JSON]","configure JSON","restore [JSON]","batch JSON","launch","describe","invoke"],"root":root}),
        );
    }
    let app = App {
        root: root.canonicalize()?,
    };
    if command == "watch" {
        return Err(fail(
            "monitor_removed",
            "상시 감시는 제거됐습니다. launch 명령을 사용하세요.",
        ));
    }
    if command == "launch" {
        return app.launch();
    }
    if command == "invoke" {
        let mut bytes = Vec::new();
        std::io::stdin().take(1_048_577).read_to_end(&mut bytes)?;
        if bytes.len() > 1_048_576 {
            return Err(fail("invalid_arguments", "Input exceeds 1 MiB"));
        }
        let invocation: Invocation = serde_json::from_slice(&bytes)?;
        return app.dispatch(&invocation.command, invocation.input);
    }
    if args.len() > 2 {
        return Err(fail(
            "invalid_arguments",
            "Use one JSON argument or invoke with JSON stdin",
        ));
    }
    let input = match args.get(1) {
        Some(value) => serde_json::from_str(&value.to_string_lossy())?,
        None if command == "setup" => {
            let mut bytes = Vec::new();
            std::io::stdin().take(1_048_577).read_to_end(&mut bytes)?;
            if bytes.len() > 1_048_576 {
                return Err(fail("invalid_arguments", "Input exceeds 1 MiB"));
            }
            serde_json::from_slice(&bytes)?
        }
        None => json!({}),
    };
    if command == "setup" {
        app.setup(serde_json::from_value(input)?)
    } else {
        app.dispatch(command, input)
    }
}

fn main() {
    let raw = env::args_os().any(|arg| arg == "describe");
    let response = match run() {
        Ok(value) if raw => value,
        Ok(value) => json!({"ok":true,"value":value}),
        Err(error) => json!({"ok":false,"value":{"ok":false,"error":error}}),
    };
    println!("{}", response);
}

#[cfg(test)]
mod tests {
    use super::*;
    fn config() -> Config {
        Config {
            revision: 1,
            enabled: true,
            allow_compatible: true,
            app_dir: PathBuf::new(),
            python: PathBuf::new(),
        }
    }
    fn original() -> Observation {
        Observation {
            version: "2.36.0".into(),
            sha256: "original".into(),
            supported_original: false,
            compatible_modules: true,
            korean_patch_detected: false,
            managed_patch: false,
            patch_current: false,
        }
    }
    #[test]
    fn upgrade_waits_for_exit_then_applies() {
        assert_eq!(plan(&original(), &config(), true), Plan::WaitForExit);
        assert_eq!(plan(&original(), &config(), false), Plan::Apply);
    }
    #[test]
    fn changed_modules_and_unmanaged_patch_are_preserved() {
        let mut status = original();
        status.compatible_modules = false;
        assert_eq!(plan(&status, &config(), false), Plan::Blocked);
        status = original();
        status.korean_patch_detected = true;
        assert_eq!(plan(&status, &config(), false), Plan::Blocked);
    }
    #[test]
    fn compatible_policy_is_enforced() {
        let mut config = config();
        config.allow_compatible = false;
        assert_eq!(plan(&original(), &config, false), Plan::Blocked);
    }
    #[test]
    fn current_patch_is_not_written_again() {
        let mut status = original();
        status.patch_current = true;
        status.compatible_modules = false;
        assert_eq!(plan(&status, &config(), true), Plan::Current);
    }
    #[test]
    fn schema_and_parser_reject_unknown_and_wrong_types() {
        assert!(serde_json::from_value::<Change>(json!({"dry_run":"false"})).is_err());
        assert!(serde_json::from_value::<Empty>(json!({"execute":"anything"})).is_err());
        assert!(
            serde_json::from_value::<Configure>(json!({"enabled":true,"expected_revision":-1}))
                .is_err()
        );
        assert!(
            serde_json::from_value::<Batch>(json!({"items":[{"command":"batch","input":{}}]}))
                .is_err()
        );
        assert!(serde_json::from_value::<Change>(json!({})).unwrap().dry_run);
        assert_eq!(
            describe()["commands"][0]["inputSchema"]["additionalProperties"],
            false
        );
    }
    #[test]
    fn locks_reject_overlapping_operations() {
        let folder = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("target/test-state");
        fs::create_dir_all(&folder).unwrap();
        let path = folder.join(format!(
            "antigravity-auto-lock-{}-{}",
            std::process::id(),
            clock_ms()
        ));
        let file = lock(&path).unwrap();
        assert_eq!(lock(&path).unwrap_err().code, "busy");
        drop(file);
        drop(lock(&path).unwrap());
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn queued_launch_reloads_disabled_config_under_lock() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("target/test-state")
            .join(format!("disable-{}-{}", std::process::id(), clock_ms()));
        let app = App { root };
        let mut config = config();
        config.enabled = false;
        atomic_json(&app.state("config.json"), &config).unwrap();
        // Invalid engine paths prove no engine call is attempted after disabling.
        assert_eq!(app.apply_on_launch().unwrap()["state"], "disabled");
    }
}
