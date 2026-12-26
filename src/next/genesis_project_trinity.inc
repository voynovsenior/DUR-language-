// Native project Trinity: finite differential execution of only the regenerated
// checked C11/Rust/Go project. A caller explicitly trusts the selected compiler
// executable and its host toolchain/linker dependencies. No OS sandbox or proof.
const NATIVE_PROJECT_VECTOR_LIMIT: usize = 65_536;
const NATIVE_PROJECT_ROW_LIMIT: usize = 64;
const NATIVE_PROJECT_TOOL_LIMIT: usize = 256 * 1024 * 1024;
const NATIVE_PROJECT_BINARY_LIMIT: usize = 64 * 1024 * 1024;
const NATIVE_PROJECT_PIPE_LIMIT: u64 = 128 * 1024;

type NativeR<T> = Result<T, &'static str>;
#[derive(Clone, Debug, Eq, PartialEq)]
enum NativeProjectObserved {
    Int(i64),
    Bool(bool),
    Trap(&'static str),
    Error(&'static str),
}
impl NativeProjectObserved {
    fn json(&self) -> String {
        match self {
            Self::Int(n) => format!(r#"["i64","{n}"]"#),
            Self::Bool(b) => format!(r#"["bool",{b}]"#),
            Self::Trap(k) => format!(r#"["trap","{k}"]"#),
            Self::Error(k) => format!(r#"["error","{k}"]"#),
        }
    }
    fn matches_native(&self, native: &Self) -> bool {
        matches!(
            (self, native),
            (
                Self::Trap("overflow" | "division_by_zero" | "invalid_shift"),
                Self::Trap("arithmetic_trap")
            )
        ) || self == native
    }
}
struct NativeProjectRow {
    name: String,
    args: Vec<genesis_typed_vm::Value>,
}
struct NativeProjectInput<'a> {
    root: &'a str,
    target: &'a str,
    pin: &'a str,
    exported: &'a str,
    vectors: &'a str,
    compiler: &'a str,
    compiler_pin: &'a str,
}
struct NativeProjectObservationRow {
    name: String,
    args: Vec<genesis_typed_vm::Value>,
    vm: NativeProjectObserved,
    native: NativeProjectObserved,
    matched: bool,
}
struct NativeProjectReceipt {
    target: &'static str,
    lock: Option<String>,
    ir: Option<String>,
    manifest: Option<String>,
    vectors: Option<String>,
    compiler: Option<String>,
    artifact: Option<String>,
    count: usize,
    matched: usize,
    compiler_invoked: bool,
    compiler_pin_rechecked: bool,
    native_executed: bool,
    rows: Vec<NativeProjectObservationRow>,
    reason: Option<&'static str>,
}
impl NativeProjectReceipt {
    fn empty(target: &str) -> Self {
        Self {
            target: match target {
                "c" => "c",
                "rust" => "rust",
                "go" => "go",
                "cpp" => "cpp",
                _ => "unsupported",
            },
            lock: None,
            ir: None,
            manifest: None,
            vectors: None,
            compiler: None,
            artifact: None,
            count: 0,
            matched: 0,
            compiler_invoked: false,
            compiler_pin_rechecked: false,
            native_executed: false,
            rows: Vec::new(),
            reason: None,
        }
    }
    fn status(&self) -> &'static str {
        if self.reason.is_some() {
            "UNSUPPORTED"
        } else if self.count > 0 && self.matched == self.count && self.rows.len() == self.count {
            "MATCHED_TESTS"
        } else {
            "FAILED"
        }
    }
    fn json(&self) -> String {
        use genesis_typed_vm::Value;
        let h = |v: &Option<String>| {
            v.as_ref()
                .map(|s| format!(r#""{s}""#))
                .unwrap_or_else(|| "null".into())
        };
        let rows=self.rows.iter().enumerate().map(|(index,row)|{
            let name=&row.name;let vm=&row.vm;let native=&row.native;let matched=row.matched;
            let args=row.args.iter().map(|v|match v{Value::Int(n)=>format!(r#"["i64","{n}"]"#),Value::Bool(b)=>format!(r#"["bool",{b}]"#)}).collect::<Vec<_>>().join(",");
            format!(r#"{{"index":{index},"function":"{name}","args":[{args}],"vm":{},"native":{},"matched":{matched}}}"#,vm.json(),native.json())
        }).collect::<Vec<_>>().join(",");
        let reason = self
            .reason
            .map(|v| format!(r#""{v}""#))
            .unwrap_or_else(|| "null".into());
        let trap_contract = if self.target == "cpp" {
            "arithmetic trap exit1 stderr with exact overflow, division_by_zero or invalid_shift category"
        } else {
            "generic arithmetic trap exit1 stderr; coarse trap-class comparison only"
        };
        format!(
            r#"{{"profile":"genesis-trinity-native-project-v1","target":"{}","host":"{}-{}","scope":"finite selected tests on regenerated exact project modules; same-host Linux ELF compiler and artifact, host dependencies trusted; no OS sandbox or proof","proof":false,"native_trap_contract":"{trap_contract}","status":"{}","lock_sha256":{},"ir_sha256":{},"morph_manifest_sha256":{},"vectors_sha256":{},"compiler_sha256":{},"native_artifact_sha256":{},"compiler_snapshot":false,"compiler_invoked":{},"compiler_pin_rechecked":{},"native_executed":{},"vector_count":{},"matched":{},"observations":[{rows}],"reason":{reason}}}"#,
            self.target,
            std::env::consts::ARCH,
            std::env::consts::OS,
            self.status(),
            h(&self.lock),
            h(&self.ir),
            h(&self.manifest),
            h(&self.vectors),
            h(&self.compiler),
            h(&self.artifact),
            self.compiler_invoked,
            self.compiler_pin_rechecked,
            self.native_executed,
            self.count,
            self.matched
        ) + "\n"
    }
}
fn native_project_int(s: &str) -> Option<i64> {
    let n = s.parse::<i64>().ok()?;
    (n.to_string() == s).then_some(n)
}
fn native_project_vectors(raw: &[u8]) -> NativeR<Vec<NativeProjectRow>> {
    use genesis_typed_vm::Value;
    let text = std::str::from_utf8(raw).map_err(|_| "invalid vector UTF-8")?;
    let body = text
        .strip_prefix("DURVECTORS 1\n")
        .and_then(|s| s.strip_suffix('\n'))
        .ok_or("invalid DURVECTORS 1 framing")?;
    if body.is_empty() || !body.is_ascii() {
        return Err("empty or non-ASCII vectors");
    }
    let mut rows = Vec::new();
    for line in body.split('\n') {
        if rows.len() == NATIVE_PROJECT_ROW_LIMIT {
            return Err("vector count limit");
        }
        let mut words = line.split(' ');
        let name = words.next().ok_or("missing function")?;
        if name.is_empty()
            || name.len() > 128
            || !name
                .bytes()
                .enumerate()
                .all(|(i, b)| b.is_ascii_alphabetic() || b == b'_' || (i > 0 && b.is_ascii_digit()))
        {
            return Err("invalid function identifier");
        }
        let mut args = Vec::new();
        for word in words {
            if args.len() == 16 {
                return Err("vector argument limit");
            }
            args.push(match word {
                "true" => Value::Bool(true),
                "false" => Value::Bool(false),
                _ => Value::Int(native_project_int(word).ok_or("noncanonical scalar argument")?),
            });
        }
        rows.push(NativeProjectRow {
            name: name.into(),
            args,
        });
    }
    Ok(rows)
}
fn native_project_vm(
    module: &genesis_typed::Module,
    row: &NativeProjectRow,
) -> NativeR<NativeProjectObserved> {
    use genesis_typed_vm::{Outcome, TrapKind, Value};
    let r = genesis_typed_vm::execute(module, &row.name, &row.args, FUEL, 0)
        .map_err(|_| "invalid typed VM vector")?;
    Ok(match r.outcome {
        Outcome::Value(Value::Int(n)) => NativeProjectObserved::Int(n),
        Outcome::Value(Value::Bool(b)) => NativeProjectObserved::Bool(b),
        Outcome::Trap(t) => match t.kind {
            TrapKind::Overflow => NativeProjectObserved::Trap("overflow"),
            TrapKind::DivisionByZero => NativeProjectObserved::Trap("division_by_zero"),
            TrapKind::InvalidShift => NativeProjectObserved::Trap("invalid_shift"),
            TrapKind::FuelExhausted => return Err("VM fuel exhausted"),
        },
    })
}
fn native_project_symbol(name: &str) -> String {
    let mut s = String::from("dur_fn_");
    for b in name.bytes() {
        if b.is_ascii_alphanumeric() {
            s.push(char::from(b));
        } else {
            s.push_str(&format!("_{b:02x}"));
        }
    }
    s
}
fn native_project_literal(v: &genesis_typed_vm::Value, target: &str) -> String {
    use genesis_typed_vm::Value;
    match v {
        Value::Bool(b) => b.to_string(),
        Value::Int(n) if target == "c" => {
            if *n == i64::MIN {
                "INT64_MIN".into()
            } else if *n < 0 {
                format!("(-INT64_C({}))", -*n)
            } else {
                format!("INT64_C({n})")
            }
        }
        Value::Int(n) if target == "cpp" => {
            if *n == i64::MIN {
                "std::int64_t{INT64_MIN}".into()
            } else if *n < 0 {
                format!("std::int64_t{{-INT64_C({})}}", -*n)
            } else {
                format!("std::int64_t{{INT64_C({n})}}")
            }
        }
        Value::Int(n) if target == "go" => format!("int64({n})"),
        Value::Int(n) if *n == i64::MIN => "i64::MIN".into(),
        Value::Int(n) => format!("{n}i64"),
    }
}
fn native_project_cpp_driver(
    module: &genesis_typed::Module,
    rows: &[NativeProjectRow],
    root_source: &str,
) -> NativeR<String> {
    if !root_source.starts_with("#include \"dur_project.hpp\"\n#ifndef DUR_GENESIS_NO_MAIN\n") {
        return Err("unknown generated C++ entry prelude");
    }
    let mut text = String::from("#include \"dur_project.hpp\"\n#include <cstdlib>\nint main(int argc, char **argv) {\n if (argc != 2) return 2;\n char *end; long index = std::strtol(argv[1], &end, 10);\n if (end == argv[1] || *end != '\\0') return 2;\n try { switch (index) {\n");
    for (i, row) in rows.iter().enumerate() {
        let fun = module.functions.iter().find(|f| f.name == row.name)
            .ok_or("unknown typed vector function")?;
        let call = format!("dur_genesis::{}({})", native_project_symbol(&row.name),
            row.args.iter().map(|v| native_project_literal(v, "cpp")).collect::<Vec<_>>().join(","));
        let print = if fun.ret == genesis_typed::ScalarType::Bool {
            "std::cout << (value ? \"bool true\\n\" : \"bool false\\n\");"
        } else {
            "std::cout << \"i64 \" << value << '\\n';"
        };
        text.push_str(&format!("case {i}: {{ const auto value = {call}; {print} return 0; }}\n"));
    }
    text.push_str("default: return 2; } } catch (const dur_genesis::DurTrap& trap) { std::cerr << \"DUR: arithmetic trap \" << trap.category() << '\\n'; return 1; }\n}\n");
    if text.len() > 32 * 1024 * 1024 { return Err("native driver size limit"); }
    Ok(text)
}
fn native_project_driver(
    module: &genesis_typed::Module,
    rows: &[NativeProjectRow],
    root_source: &str,
    target: &str,
) -> NativeR<String> {
    if target == "cpp" { return native_project_cpp_driver(module, rows, root_source); }
    const C_ENTRY: &str =
        "\nint main(void) { int64_t v=dur_fn_main(); printf(\"%\" PRId64 \"\\n\",v); return 0; }\n";
    const RUST_ENTRY: &str = "\nfn main() { println!(\"{}\", dur_fn_main()); }\n";
    const GO_ENTRY: &str = "\nfunc main() { fmt.Println(dur_fn_main()) }\n";
    let c = target == "c";
    let go = target == "go";
    let mut text = root_source
        .strip_suffix(if c {
            C_ENTRY
        } else if go {
            GO_ENTRY
        } else {
            RUST_ENTRY
        })
        .ok_or("unknown generated project entry")?
        .to_owned();
    if c {
        text.push_str("\nint main(int argc,char **argv){if(argc!=2)return 2;char *end;long index=strtol(argv[1],&end,10);if(end==argv[1]||*end!='\\0')return 2;switch(index){\n");
    } else if go {
        if text != "package main\n\nimport \"fmt\"\n" {
            return Err("unknown generated Go entry prelude");
        }
        text.push_str("import \"os\"\nimport \"strconv\"\n\nfunc main(){if len(os.Args)!=2 {os.Exit(2)}; index,err:=strconv.Atoi(os.Args[1]); if err!=nil {os.Exit(2)}; switch index {\n");
    } else {
        text.push_str("\nfn main(){let Some(index)=std::env::args().nth(1).and_then(|s|s.parse::<usize>().ok()) else {std::process::exit(2)};match index {\n");
    }
    for (i, row) in rows.iter().enumerate() {
        let fun = module
            .functions
            .iter()
            .find(|f| f.name == row.name)
            .ok_or("unknown typed vector function")?;
        let call = format!(
            "{}({})",
            native_project_symbol(&row.name),
            row.args
                .iter()
                .map(|v| native_project_literal(v, target))
                .collect::<Vec<_>>()
                .join(",")
        );
        let is_bool = fun.ret == genesis_typed::ScalarType::Bool;
        if c {
            let action = if is_bool {
                format!("puts({call} ? \"bool true\" : \"bool false\")")
            } else {
                format!("printf(\"i64 %\" PRId64 \"\\n\", {call})")
            };
            text.push_str(&format!("case {i}: {action}; return 0;\n"));
        } else if go {
            text.push_str(&format!(
                "case {i}: fmt.Printf(\"{}\\n\", {call})\n",
                if is_bool { "bool %t" } else { "i64 %d" }
            ));
        } else {
            text.push_str(&format!(
                "{i} => println!(\"{} {{}}\", {call}),\n",
                if is_bool { "bool" } else { "i64" }
            ));
        }
    }
    text.push_str(if c {
        "default:return 2;}}\n"
    } else if go {
        "default:os.Exit(2) }}\n"
    } else {
        "_=>std::process::exit(2),}}\n"
    });
    if text.len() > 32 * 1024 * 1024 {
        return Err("native driver size limit");
    }
    Ok(text)
}
struct NativeProjectScratch(PathBuf);
impl Drop for NativeProjectScratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn native_project_scratch() -> NativeR<NativeProjectScratch> {
    use std::time::{SystemTime, UNIX_EPOCH};
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|_| "scratch clock failed")?
        .as_nanos();
    let temp = std::env::temp_dir()
        .canonicalize()
        .map_err(|_| "scratch parent failed")?;
    for _ in 0..32 {
        let id = TEMP_ID.fetch_add(1, Ordering::Relaxed);
        let p = temp.join(format!(
            "dur-project-trinity-{}-{stamp}-{id}",
            std::process::id()
        ));
        let b = fs::DirBuilder::new();
        #[cfg(unix)]
        let b = {
            use std::os::unix::fs::DirBuilderExt;
            let mut b = b;
            b.mode(0o700);
            b
        };
        match b.create(&p) {
            Ok(()) => return Ok(NativeProjectScratch(p)),
            Err(e) if e.kind() == ErrorKind::AlreadyExists => {}
            Err(_) => return Err("scratch creation failed"),
        }
    }
    Err("scratch allocation limit")
}
fn native_project_pipe<Rd: Read + Send + 'static>(
    reader: Rd,
) -> std::sync::mpsc::Receiver<std::io::Result<Vec<u8>>> {
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let mut b = Vec::new();
        let r = reader
            .take(NATIVE_PROJECT_PIPE_LIMIT + 1)
            .read_to_end(&mut b)
            .map(|_| b);
        let _ = tx.send(r);
    });
    rx
}
struct NativeProjectProcess {
    status: std::process::ExitStatus,
    out: Vec<u8>,
    err: Vec<u8>,
}
fn native_project_process(
    cmd: &mut std::process::Command,
    root: &Path,
    deadline: std::time::Duration,
    invoked: &mut bool,
    go_build: bool,
) -> NativeR<NativeProjectProcess> {
    use std::{process::Stdio, time::Instant};
    cmd.current_dir(root)
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("LANG", "C")
        .env("LC_ALL", "C")
        .env("HOME", root)
        .env("TMPDIR", root)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if go_build {
        // Go refuses modules located directly at its TMPDIR root. Keep the
        // private compiler temporary directory separate from the module.
        let tmp = root.join("go-tmp");
        fs::create_dir(&tmp).map_err(|_| "Go scratch temp creation failed")?;
        cmd.env("TMPDIR", tmp)
            .env("GOENV", "off")
            .env("GOFLAGS", "")
            .env("GOTOOLCHAIN", "local")
            .env("GOWORK", "off")
            .env("GOPROXY", "off")
            .env("GOSUMDB", "off")
            .env("CGO_ENABLED", "0")
            .env("GOCACHE", root.join("go-cache"))
            .env("GOMODCACHE", root.join("go-mod-cache"))
            .env("GOPATH", root.join("go-path"));
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        cmd.process_group(0);
    }
    let mut child = cmd.spawn().map_err(|_| "native process launch failed")?;
    *invoked = true;
    let stdout = native_project_pipe(child.stdout.take().ok_or("native stdout unavailable")?);
    let stderr = native_project_pipe(child.stderr.take().ok_or("native stderr unavailable")?);
    let start = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if start.elapsed() < deadline => {
                std::thread::sleep(std::time::Duration::from_millis(10))
            }
            Ok(None) => {
                // Linux child owns its process group. While the child is unreaped,
                // its PID cannot be reused. Fixed host kill tool is trusted like linker.
                #[cfg(target_os = "linux")]
                {
                    let _ = std::process::Command::new("/bin/kill")
                        .args(["-KILL", "--", &format!("-{}", child.id())])
                        .env_clear()
                        .stdin(Stdio::null())
                        .stdout(Stdio::null())
                        .stderr(Stdio::null())
                        .status();
                }
                let _ = child.kill();
                let _ = child.wait();
                return Err("native process deadline or failure");
            }
            Err(_) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("native process wait failed");
            }
        }
    };
    let get = |rx: std::sync::mpsc::Receiver<std::io::Result<Vec<u8>>>| {
        rx.recv_timeout(std::time::Duration::from_secs(2))
            .map_err(|_| "native pipe deadline")?
            .map_err(|_| "native pipe read failed")
    };
    let out = get(stdout)?;
    let err = get(stderr)?;
    if out.len() as u64 > NATIVE_PROJECT_PIPE_LIMIT || err.len() as u64 > NATIVE_PROJECT_PIPE_LIMIT
    {
        return Err("native pipe output limit");
    }
    Ok(NativeProjectProcess { status, out, err })
}
fn native_project_observed(process: NativeProjectProcess) -> NativeProjectObserved {
    if process.status.code() == Some(1)
        && process.out.is_empty()
        && process.err == b"DUR: arithmetic trap\n"
    {
        return NativeProjectObserved::Trap("arithmetic_trap");
    }
    if !process.status.success() || !process.err.is_empty() {
        return NativeProjectObserved::Error("unexpected_native_exit_or_stderr");
    }
    let Some(text) = std::str::from_utf8(&process.out)
        .ok()
        .and_then(|s| s.strip_suffix('\n'))
    else {
        return NativeProjectObserved::Error("invalid_native_result_framing");
    };
    if let Some(n) = text.strip_prefix("i64 ") {
        return native_project_int(n)
            .map(NativeProjectObserved::Int)
            .unwrap_or(NativeProjectObserved::Error("invalid_native_i64"));
    }
    match text {
        "bool true" => NativeProjectObserved::Bool(true),
        "bool false" => NativeProjectObserved::Bool(false),
        _ => NativeProjectObserved::Error("invalid_native_result_schema"),
    }
}
fn native_project_cpp_observed(process: NativeProjectProcess) -> NativeProjectObserved {
    if process.status.code() == Some(1) && process.out.is_empty() {
        return match process.err.as_slice() {
            b"DUR: arithmetic trap overflow\n" => NativeProjectObserved::Trap("overflow"),
            b"DUR: arithmetic trap division_by_zero\n" => NativeProjectObserved::Trap("division_by_zero"),
            b"DUR: arithmetic trap invalid_shift\n" => NativeProjectObserved::Trap("invalid_shift"),
            _ => NativeProjectObserved::Error("unexpected_native_exit_or_stderr"),
        };
    }
    native_project_observed(process)
}
/// Admit real same-host Linux ELF executables (ET_EXEC/ET_DYN), not scripts.
/// The OS loader and explicitly trusted compiler/toolchain remain the trust base.
fn native_project_elf(bytes: &[u8]) -> bool {
    let machine = if cfg!(target_arch = "x86_64") {
        62
    } else if cfg!(target_arch = "aarch64") {
        183
    } else {
        return false;
    };
    if bytes.len() < 64
        || &bytes[..4] != b"\x7fELF"
        || bytes[4] != 2
        || bytes[5] != (if cfg!(target_endian = "little") { 1 } else { 2 })
        || bytes[6] != 1
    {
        return false;
    }
    let u16at = |i: usize| {
        if cfg!(target_endian = "little") {
            u16::from_le_bytes([bytes[i], bytes[i + 1]])
        } else {
            u16::from_be_bytes([bytes[i], bytes[i + 1]])
        }
    };
    matches!(u16at(16), 2 | 3) && u16at(18) == machine
}
fn native_project_tool_hash(path: &Path) -> NativeR<String> {
    let bytes = read_regular(path, NATIVE_PROJECT_TOOL_LIMIT)
        .map_err(|_| "compiler must be bounded regular executable")?;
    if !native_project_elf(&bytes) {
        return Err("compiler must be same-host Linux ELF executable");
    }
    Ok(digest(&bytes))
}
fn native_project_trinity_inner(
    input: &NativeProjectInput<'_>,
    receipt: &mut NativeProjectReceipt,
) -> NativeR<()> {
    if !cfg!(all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )) {
        return Err("Linux x86_64 or aarch64 native project Trinity host required");
    }
    if !matches!(input.target, "c" | "rust" | "go" | "cpp") {
        return Err("unsupported native project target");
    }
    let root = normalized_root(input.root).map_err(|_| "invalid source project path")?;
    let exported = normalized_root(input.exported).map_err(|_| "invalid exported project path")?;
    let (artifacts, _) =
        typed_project_verified_artifacts(&root, input.target, input.pin, &exported)
            .map_err(|_| "project integrity refusal; run verify-morph")?;
    receipt.lock = Some(input.pin.into());
    receipt.manifest = Some(digest(artifacts.report.as_bytes()));
    let ir = artifacts
        .files
        .iter()
        .find(|(n, _)| n == "source.durir")
        .ok_or("missing regenerated IR")?
        .1
        .as_slice();
    receipt.ir = Some(digest(ir));
    let ir_text = std::str::from_utf8(ir).map_err(|_| "invalid regenerated IR UTF-8")?;
    let module = genesis_typed::decode(ir_text).map_err(|_| "invalid regenerated IR")?;
    if module.encode().as_bytes() != ir {
        return Err("noncanonical regenerated IR");
    }
    let vector_file = normalized_root(input.vectors).map_err(|_| "invalid vector path")?;
    let vector_raw = read_regular(&vector_file, NATIVE_PROJECT_VECTOR_LIMIT)
        .map_err(|_| "bounded regular vector file required")?;
    receipt.vectors = Some(digest(&vector_raw));
    let rows = native_project_vectors(&vector_raw)?;
    receipt.count = rows.len();
    let expected = rows
        .iter()
        .map(|r| native_project_vm(&module, r))
        .collect::<NativeR<Vec<_>>>()?;
    let supplied = Path::new(input.compiler);
    if !supplied.is_absolute() || typed_pin_budget(input.compiler_pin, "65536").is_err() {
        return Err("absolute compiler path and exact lowercase SHA256 required");
    }
    let compiler = supplied
        .canonicalize()
        .map_err(|_| "compiler path unavailable")?;
    if native_project_tool_hash(&compiler)? != input.compiler_pin {
        return Err("compiler SHA256 mismatch");
    }
    receipt.compiler = Some(input.compiler_pin.into());
    let scratch = native_project_scratch()?;
    let work = &scratch.0;
    let c = input.target == "c";
    let go = input.target == "go";
    let cpp = input.target == "cpp";
    let root_name = if cpp {
        "dur_entry.cpp"
    } else if c {
        "dur_entry.c"
    } else if go {
        "dur_entry.go"
    } else {
        "main.rs"
    };
    let root_source = artifacts
        .files
        .iter()
        .find(|(n, _)| n == root_name)
        .ok_or("missing regenerated entry")?;
    let driver = native_project_driver(
        &module,
        &rows,
        std::str::from_utf8(&root_source.1).map_err(|_| "invalid regenerated entry UTF-8")?,
        input.target,
    )?;
    let driver_name = if cpp {
        "driver.cpp"
    } else if c {
        "driver.c"
    } else if go {
        "driver.go"
    } else {
        "driver.rs"
    };
    write_new(work, driver_name, driver.as_bytes()).map_err(|_| "scratch driver write failed")?;
    let mut units = Vec::new();
    for (name, bytes) in &artifacts.files {
        let unit = if go {
            name.starts_with("unit_") && name.ends_with("_durunit.go")
        } else {
            name.starts_with("unit_") && name.ends_with(if cpp { ".cpp" } else if c { ".c" } else { ".rs" })
        };
        if unit
            || c && name == "dur_project.h"
            || cpp && name == "dur_project.hpp"
            || go && matches!(name.as_str(), "dur_runtime.go" | "go.mod")
        {
            write_new(work, name, bytes).map_err(|_| "scratch module write failed")?;
            if unit {
                units.push(name.as_str());
            }
        }
    }
    if units.is_empty() {
        return Err("missing regenerated project modules");
    }
    let mut command = std::process::Command::new(&compiler);
    if cpp {
        command.args(["-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic-errors", driver_name]).args(units);
    } else if c {
        command
            .args([
                "-std=c11",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                driver_name,
            ])
            .args(units);
    } else if go {
        command.args(["build", "-mod=readonly", "-buildvcs=false", "-trimpath"]);
    } else {
        command.args([
            "--edition=2021",
            "-O",
            "-C",
            "overflow-checks=yes",
            "-D",
            "warnings",
            driver_name,
        ]);
    }
    command.args(["-o", "native-project"]);
    if go {
        command.arg(".");
    }
    let compiled = native_project_process(
        &mut command,
        work,
        std::time::Duration::from_secs(if go { 90 } else { 45 }),
        &mut receipt.compiler_invoked,
        go,
    )?;
    if native_project_tool_hash(&compiler)? != input.compiler_pin {
        return Err("compiler pin changed during build");
    }
    receipt.compiler_pin_rechecked = true;
    if !compiled.status.success() || !compiled.out.is_empty() || !compiled.err.is_empty() {
        return Err("native compiler build failed or produced diagnostics");
    }
    let artifact = work.join("native-project");
    let native_bytes = read_regular(&artifact, NATIVE_PROJECT_BINARY_LIMIT)
        .map_err(|_| "invalid native artifact")?;
    if !native_project_elf(&native_bytes) {
        return Err("compiled artifact must be same-host Linux ELF executable");
    }
    let artifact_hash = digest(&native_bytes);
    receipt.artifact = Some(artifact_hash.clone());
    drop(native_bytes);
    for (index, (row, vm)) in rows.into_iter().zip(expected).enumerate() {
        let mut run = std::process::Command::new(&artifact);
        run.arg(index.to_string());
        let process = native_project_process(
            &mut run,
            work,
            std::time::Duration::from_secs(3),
            &mut receipt.native_executed,
            false,
        )?;
        let native = if cpp { native_project_cpp_observed(process) } else { native_project_observed(process) };
        let matched = if cpp { vm == native } else { vm.matches_native(&native) };
        receipt.matched += usize::from(matched);
        receipt.rows.push(NativeProjectObservationRow {
            name: row.name,
            args: row.args,
            vm,
            native,
            matched,
        });
    }
    if digest(
        &read_regular(&artifact, NATIVE_PROJECT_BINARY_LIMIT)
            .map_err(|_| "native artifact disappeared")?,
    ) != artifact_hash
    {
        return Err("native artifact changed during tests");
    }
    Ok(())
}
/// Native project Trinity receipt and exit code: 0 matched tests, 1 mismatch,
/// 2 unsupported/refused or incomplete execution. This is not a proof.
pub fn typed_project_trinity(
    root: &str,
    target: &str,
    pin: &str,
    exported: &str,
    vectors: &str,
    compiler: &str,
    compiler_pin: &str,
) -> (String, i32) {
    let mut receipt = NativeProjectReceipt::empty(target);
    let input = NativeProjectInput {
        root,
        target,
        pin,
        exported,
        vectors,
        compiler,
        compiler_pin,
    };
    if let Err(reason) = native_project_trinity_inner(&input, &mut receipt) {
        receipt.reason = Some(reason);
    }
    let code = match receipt.status() {
        "MATCHED_TESTS" => 0,
        "FAILED" => 1,
        _ => 2,
    };
    (receipt.json(), code)
}

#[cfg(test)]
mod native_project_trinity_tests {
    use super::*;
    #[test]
    fn vectors_and_trap_scope_are_strict() {
        assert_eq!(
            native_project_vectors(b"DURVECTORS 1\nfoo_bar -9223372036854775808 true\nmain\n")
                .unwrap()
                .len(),
            2
        );
        for raw in [
            b"DURVECTORS 1\nmain +1\n".as_slice(),
            b"DURVECTORS 1\nmain -0\n",
            b"DURVECTORS 1\nmain  1\n",
            b"DURVECTORS 1\n\n",
            b"DURVECTORS 1\nmain",
            b"DURVECTORS 1\nfoo 9223372036854775808\n",
        ] {
            assert!(native_project_vectors(raw).is_err());
        }
        assert!(native_project_vectors(
            format!("DURVECTORS 1\n{}", "main\n".repeat(65)).as_bytes()
        )
        .is_err());
        assert!(NativeProjectObserved::Trap("overflow")
            .matches_native(&NativeProjectObserved::Trap("arithmetic_trap")));
        assert!(!NativeProjectObserved::Trap("overflow")
            .matches_native(&NativeProjectObserved::Trap("division_by_zero")));
        assert!(!NativeProjectObserved::Int(1).matches_native(&NativeProjectObserved::Bool(true)));
        assert!(!native_project_elf(b"#!/bin/sh\nexit 0\n"));
    }
    #[cfg(all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    ))]
    #[test]
    fn direct_process_deadline_and_output_bound() {
        use std::{process::Command, time::Duration};
        let scratch = native_project_scratch().unwrap();
        let mut invoked = false;
        let mut cmd = Command::new("/bin/sleep");
        cmd.arg("2");
        assert_eq!(
            native_project_process(
                &mut cmd,
                &scratch.0,
                Duration::from_millis(50),
                &mut invoked,
                false,
            )
            .err(),
            Some("native process deadline or failure")
        );
        assert!(invoked);
        let mut cmd = Command::new("/bin/sh");
        cmd.args([
            "-c",
            "x=0; while [ \"$x\" -lt 20000 ]; do printf '%s' 'abcdefghij'; x=$((x+1)); done",
        ]);
        assert_eq!(
            native_project_process(
                &mut cmd,
                &scratch.0,
                Duration::from_secs(4),
                &mut invoked,
                false
            )
            .err(),
            Some("native pipe output limit")
        );
    }
}
