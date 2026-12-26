// Actual finite Python project differential: exact regenerated modules and
// caller-selected same-host ELF interpreter, trusted host Python runtime.
// No native compiled artifact, sandbox, or proof.
struct PythonProjectReceipt {
    lock: Option<String>,
    ir: Option<String>,
    manifest: Option<String>,
    vectors: Option<String>,
    interpreter: Option<String>,
    bundle: Option<String>,
    driver: Option<String>,
    count: usize,
    matched: usize,
    invoked: bool,
    pin_rechecked: bool,
    rows: Vec<NativeProjectObservationRow>,
    reason: Option<&'static str>,
}
impl PythonProjectReceipt {
    fn empty() -> Self {
        Self {
            lock: None,
            ir: None,
            manifest: None,
            vectors: None,
            interpreter: None,
            bundle: None,
            driver: None,
            count: 0,
            matched: 0,
            invoked: false,
            pin_rechecked: false,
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
            let args=row.args.iter().map(|v|match v {
                Value::Int(n)=>format!(r#"["i64","{n}"]"#),
                Value::Bool(b)=>format!(r#"["bool",{b}]"#),
            }).collect::<Vec<_>>().join(",");
            format!(r#"{{"index":{index},"function":"{}","args":[{args}],"vm":{},"interpreted":{},"matched":{}}}"#,row.name,row.vm.json(),row.native.json(),row.matched)
        }).collect::<Vec<_>>().join(",");
        let reason = self
            .reason
            .map(|v| format!(r#""{v}""#))
            .unwrap_or_else(|| "null".into());
        format!(
            r#"{{"profile":"genesis-trinity-python-project-v1","target":"python","host":"{}-{}","scope":"finite selected tests on regenerated exact Python modules; same-host Linux ELF interpreter, host Python runtime dependencies trusted; no OS sandbox or proof","proof":false,"compiled_artifact":false,"interpreted_trap_contract":"generic arithmetic trap exit1 stderr; coarse trap-class comparison only","status":"{}","lock_sha256":{},"ir_sha256":{},"morph_manifest_sha256":{},"vectors_sha256":{},"interpreter_sha256":{},"python_source_bundle_sha256":{},"driver_sha256":{},"interpreter_snapshot":false,"interpreter_invoked":{},"interpreter_pin_rechecked":{},"vector_count":{},"matched":{},"observations":[{rows}],"reason":{reason}}}"#,
            std::env::consts::ARCH,
            std::env::consts::OS,
            self.status(),
            h(&self.lock),
            h(&self.ir),
            h(&self.manifest),
            h(&self.vectors),
            h(&self.interpreter),
            h(&self.bundle),
            h(&self.driver),
            self.invoked,
            self.pin_rechecked,
            self.count,
            self.matched
        ) + "\n"
    }
}
struct PythonProjectInput<'a> {
    root: &'a str,
    pin: &'a str,
    exported: &'a str,
    vectors: &'a str,
    interpreter: &'a str,
    interpreter_pin: &'a str,
}

fn python_project_driver(
    module: &genesis_typed::Module,
    rows: &[NativeProjectRow],
) -> NativeR<String> {
    use genesis_typed_vm::Value;
    let mut text=String::from("import sys\nimport dur_project_link as linked\nfrom dur_runtime import DurTrap\nif len(sys.argv) != 2:\n    sys.exit(2)\ntry:\n    index = int(sys.argv[1])\nexcept ValueError:\n    sys.exit(2)\ntry:\n");
    for (i, row) in rows.iter().enumerate() {
        let fun = module
            .functions
            .iter()
            .find(|f| f.name == row.name)
            .ok_or("unknown typed vector function")?;
        let args = row
            .args
            .iter()
            .map(|v| match v {
                Value::Int(n) => n.to_string(),
                Value::Bool(b) => {
                    if *b {
                        "True".into()
                    } else {
                        "False".into()
                    }
                }
            })
            .collect::<Vec<_>>()
            .join(", ");
        let symbol = super::genesis_typed_morph::python_project_symbol(&row.name);
        text.push_str(&format!(
            "    {} index == {i}:\n        v = linked.{symbol}({args})\n",
            if i == 0 { "if" } else { "elif" }
        ));
        if fun.ret == genesis_typed::ScalarType::Bool {
            text.push_str("        if type(v) is not bool:\n            sys.exit(3)\n        print('bool true' if v else 'bool false')\n");
        } else {
            text.push_str("        if type(v) is not int or not -(1<<63) <= v <= (1<<63)-1:\n            sys.exit(3)\n        print('i64 ' + str(v))\n");
        }
    }
    text.push_str("    else:\n        sys.exit(2)\nexcept DurTrap:\n    print('DUR: arithmetic trap', file=sys.stderr)\n    sys.exit(1)\n");
    if text.len() > NATIVE_PROJECT_VECTOR_LIMIT * 4 {
        return Err("Python driver size limit");
    }
    Ok(text)
}

/// A canonical sorted membership/hash list of regenerated Python source
/// files, not a purported executable binary. Driver has its own pin.
type PythonProjectModules<'a> = Vec<(&'a str, &'a [u8])>;
fn python_project_source_bundle(
    files: &[(String, Vec<u8>)],
) -> NativeR<(String, PythonProjectModules<'_>)> {
    let mut py = std::collections::BTreeMap::new();
    for (name, bytes) in files {
        if name.ends_with(".py") && py.insert(name.as_str(), bytes.as_slice()).is_some() {
            return Err("duplicate regenerated Python module");
        }
    }
    if !["dur_runtime.py", "dur_project_link.py", "dur_entry.py"]
        .iter()
        .all(|n| py.contains_key(n))
        || !py.keys().any(|n| n.starts_with("unit_"))
        || py.contains_key("dur_vector_driver.py")
    {
        return Err("missing or unexpected regenerated Python source modules");
    }
    let mut list = String::from("DURPYPROJECT 1\n");
    for (name, bytes) in &py {
        list.push_str(&format!("{name} {} {}\n", bytes.len(), digest(bytes)));
    }
    Ok((digest(list.as_bytes()), py.into_iter().collect()))
}

fn python_project_interpreter_hash(path: &Path) -> NativeR<String> {
    let bytes = read_regular(path, NATIVE_PROJECT_TOOL_LIMIT)
        .map_err(|_| "interpreter must be bounded regular executable")?;
    if !native_project_elf(&bytes) {
        return Err("interpreter must be same-host Linux ELF executable");
    }
    Ok(digest(&bytes))
}

fn python_project_trinity_inner(
    input: &PythonProjectInput<'_>,
    receipt: &mut PythonProjectReceipt,
) -> NativeR<()> {
    if !cfg!(all(
        target_os = "linux",
        any(target_arch = "x86_64", target_arch = "aarch64")
    )) {
        return Err("Linux x86_64 or aarch64 Python project Trinity host required");
    }
    let root = normalized_root(input.root).map_err(|_| "invalid source project path")?;
    let exported = normalized_root(input.exported).map_err(|_| "invalid exported project path")?;
    let (artifacts, _) = typed_project_verified_artifacts(&root, "python", input.pin, &exported)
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
    let module =
        genesis_typed::decode(std::str::from_utf8(ir).map_err(|_| "invalid regenerated IR UTF-8")?)
            .map_err(|_| "invalid regenerated IR")?;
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
    let supplied = Path::new(input.interpreter);
    if !supplied.is_absolute() || typed_pin_budget(input.interpreter_pin, "65536").is_err() {
        return Err("absolute interpreter path and exact lowercase SHA256 required");
    }
    let interpreter = supplied
        .canonicalize()
        .map_err(|_| "interpreter path unavailable")?;
    if python_project_interpreter_hash(&interpreter)? != input.interpreter_pin {
        return Err("interpreter SHA256 mismatch");
    }
    receipt.interpreter = Some(input.interpreter_pin.into());
    // Scratch must never be physically beneath the pinned source or target,
    // including a caller-supplied TMPDIR alias.
    let temp = std::env::temp_dir()
        .canonicalize()
        .map_err(|_| "scratch parent failed")?;
    let source_root = root
        .canonicalize()
        .map_err(|_| "source canonicalization failed")?;
    let target_root = exported
        .canonicalize()
        .map_err(|_| "target canonicalization failed")?;
    if canonical_directory_within(&temp, &source_root)
        .map_err(|_| "scratch source authority check failed")?
        || canonical_directory_within(&temp, &target_root)
            .map_err(|_| "scratch target authority check failed")?
    {
        return Err("scratch parent must remain outside source and exported project");
    }
    let (bundle, py) = python_project_source_bundle(&artifacts.files)?;
    receipt.bundle = Some(bundle);
    let driver = python_project_driver(&module, &rows)?;
    receipt.driver = Some(digest(driver.as_bytes()));
    let scratch = native_project_scratch()?;
    let work = &scratch.0;
    for (name, bytes) in &py {
        write_new(work, name, bytes).map_err(|_| "scratch Python module write failed")?;
    }
    const DRIVER: &str = "dur_vector_driver.py";
    write_new(work, DRIVER, driver.as_bytes()).map_err(|_| "scratch Python driver write failed")?;
    let run_result = (|| {
        for (index, (row, vm)) in rows.into_iter().zip(expected).enumerate() {
            let mut run = std::process::Command::new(&interpreter);
            run.args(["-E", "-s", "-S", "-B", DRIVER])
                .arg(index.to_string());
            let interpreted = native_project_observed(native_project_process(
                &mut run,
                work,
                std::time::Duration::from_secs(3),
                &mut receipt.invoked,
                false,
            )?);
            let matched = vm.matches_native(&interpreted);
            receipt.matched += usize::from(matched);
            receipt.rows.push(NativeProjectObservationRow {
                name: row.name,
                args: row.args,
                vm,
                native: interpreted,
                matched,
            });
        }
        Ok(())
    })();
    // Always recheck after attempted execution, including a failed process.
    if python_project_interpreter_hash(&interpreter)? != input.interpreter_pin {
        return Err("interpreter pin changed during tests");
    }
    receipt.pin_rechecked = true;
    run_result?;
    // Trusted interpreter should not modify regenerated modules or produce
    // extra files. Exact private scratch checks also catch bytecode caches.
    for (name, bytes) in py {
        if read_regular(&work.join(name), bytes.len()).map_err(|_| "scratch module disappeared")?
            != bytes
        {
            return Err("scratch Python module changed during tests");
        }
    }
    if read_regular(&work.join(DRIVER), driver.len()).map_err(|_| "scratch driver disappeared")?
        != driver.as_bytes()
    {
        return Err("scratch Python driver changed during tests");
    }
    let actual = fs::read_dir(work)
        .map_err(|_| "scratch list failed")?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|_| "scratch list failed")?;
    let expected_count = artifacts
        .files
        .iter()
        .filter(|(name, _)| name.ends_with(".py"))
        .count()
        + 1;
    if actual.len() != expected_count {
        return Err("unexpected scratch Python members during tests");
    }
    Ok(())
}

pub fn typed_project_python_trinity(
    root: &str,
    pin: &str,
    exported: &str,
    vectors: &str,
    interpreter: &str,
    interpreter_pin: &str,
) -> (String, i32) {
    let input = PythonProjectInput {
        root,
        pin,
        exported,
        vectors,
        interpreter,
        interpreter_pin,
    };
    let mut receipt = PythonProjectReceipt::empty();
    if let Err(reason) = python_project_trinity_inner(&input, &mut receipt) {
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
mod python_project_trinity_tests {
    use super::*;
    #[test]
    fn exact_driver_and_sorted_source_bundle() {
        let module=genesis_typed::lower("int sum_val(int a,int b){return a+b;} bool same(bool a,bool b){return a==b;} int main(){return sum_val(20,22);}").unwrap();
        let rows = native_project_vectors(
            b"DURVECTORS 1\nsum_val -9223372036854775808 1\nsame true false\nmain\n",
        )
        .unwrap();
        let driver = python_project_driver(&module, &rows).unwrap();
        assert!(driver.contains("linked.dur_fn_sum_5fval(-9223372036854775808, 1)"));
        assert!(driver.contains("linked.dur_fn_same(True, False)"));
        assert!(driver.contains("type(v) is not bool") && driver.contains("type(v) is not int"));
        assert!(driver.contains("except DurTrap:"));
        let files = vec![
            ("unit_00.py".into(), b"unit".to_vec()),
            ("dur_runtime.py".into(), b"runtime".to_vec()),
            ("dur_entry.py".into(), b"entry".to_vec()),
            ("dur_project_link.py".into(), b"link".to_vec()),
            ("source.durir".into(), b"not python".to_vec()),
        ];
        let (pin, modules) = python_project_source_bundle(&files).unwrap();
        assert_eq!(
            modules.iter().map(|(n, _)| *n).collect::<Vec<_>>(),
            [
                "dur_entry.py",
                "dur_project_link.py",
                "dur_runtime.py",
                "unit_00.py"
            ]
        );
        let list = format!(
            "DURPYPROJECT 1\n{}",
            modules
                .iter()
                .map(|(n, b)| format!("{n} {} {}\n", b.len(), digest(b)))
                .collect::<String>()
        );
        assert_eq!(pin, digest(list.as_bytes()));
        assert!(python_project_source_bundle(&files[..2]).is_err());
    }
}
