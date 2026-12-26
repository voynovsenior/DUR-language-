// Source-only project import; no foreign executable, generated metadata,
// package manager, or arbitrary dependency/module resolution is consulted.
const CPP_IMPORT_MANIFEST: &str = "cpp.import";
const CPP_IMPORT_MANIFEST_LIMIT: usize = 2048;
struct CppImportManifest<'a> {
    name: &'a str,
    version: &'a str,
    header_pin: &'a str,
    files: Vec<(&'a str, &'a str)>, // entry first, then sorted modules
}
fn cpp_import_basename(name: &str) -> bool {
    // Canonical flat C++17 source basenames only; no arbitrary include paths.
    name.strip_suffix(".cpp").is_some_and(|s| {
        portable_slug(s)
            && s.bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())
    })
}
fn cpp_import_member<'a>(row: &'a str, prefix: &str) -> R<(&'a str, &'a str)> {
    let row = row
        .strip_prefix(prefix)
        .ok_or("C++17 project import: missing source row")?;
    let (name, pin) = row
        .split_once(' ')
        .ok_or("C++17 project import: missing source hash")?;
    if !cpp_import_basename(name) || typed_pin_budget(pin, "65536").is_err() {
        return Err("C++17 project import: invalid source basename or SHA256".into());
    }
    Ok((name, pin))
}
fn parse_cpp_import_manifest(raw: &[u8]) -> R<CppImportManifest<'_>> {
    let text = std::str::from_utf8(raw).map_err(|_| "C++17 project import: manifest UTF8 required")?;
    if raw.len() > CPP_IMPORT_MANIFEST_LIMIT || !text.is_ascii() || !text.ends_with('\n') {
        return Err("C++17 project import: canonical bounded ASCII manifest required".into());
    }
    let rows = text.split_terminator('\n').collect::<Vec<_>>();
    let ["CPPSOURCEPROJECT 1", name, version, "namespace dur_source", header, entry, modules @ ..] =
        rows.as_slice()
    else {
        return Err("C++17 project import: invalid manifest framing".into());
    };
    let name = name
        .strip_prefix("name ")
        .ok_or("C++17 project import: project name required")?;
    let version = version
        .strip_prefix("version ")
        .ok_or("C++17 project import: version required")?;
    if !portable_slug(name)
        || !version_ok(version)
        || !(1..=MAX_AUX_MODULES).contains(&modules.len())
    {
        return Err("C++17 project import: project identity or module count invalid".into());
    }
    let header_pin = header
        .strip_prefix("header durproject.hpp ")
        .ok_or("C++17 project import: canonical header required")?;
    typed_pin_budget(header_pin, "65536")?;
    let entry = cpp_import_member(entry, "entry ")?;
    if entry.0 != "lib.cpp" {
        return Err("C++17 project import: canonical library entry lib.cpp required".into());
    }
    let mut files = vec![entry];
    let mut previous = None;
    for row in modules {
        let unit = cpp_import_member(row, "module ")?;
        if unit.0 == entry.0 || previous.is_some_and(|p| p >= unit.0) {
            return Err("C++17 project import: duplicate/unsorted module".into());
        }
        previous = Some(unit.0);
        files.push(unit);
    }
    Ok(CppImportManifest {
        name,
        version,
        header_pin,
        files,
    })
}
fn typed_project_import_cpp(root: &Path, pin: &str, output: &Path) -> R<String> {
    typed_pin_budget(pin, "65536")?;
    let (resolved_root, resolved_output) = source_import_paths(root, output)?;
    let root = resolved_root.as_path();
    let output = resolved_output.as_path();
    let raw = read_regular(&root.join(CPP_IMPORT_MANIFEST), CPP_IMPORT_MANIFEST_LIMIT)?;
    if digest(&raw) != pin {
        return Err("C++17 project import: independently pinned manifest SHA256 mismatch".into());
    }
    let source = parse_cpp_import_manifest(&raw)?;
    let expected = source
        .files
        .iter()
        .map(|(name, _)| *name)
        .chain([CPP_IMPORT_MANIFEST, "durproject.hpp"])
        .collect::<std::collections::BTreeSet<_>>();
    let mut actual = std::collections::BTreeSet::new();
    for member in fs::read_dir(root).map_err(|e| fs_err("list C imports", root, e))? {
        let member = member.map_err(|e| fs_err("read C import member", root, e))?;
        let name = member
            .file_name()
            .into_string()
            .map_err(|_| "C++17 project import: invalid member name")?;
        if actual.len() == expected.len()
            || !expected.contains(name.as_str())
            || !actual.insert(name)
        {
            return Err("C++17 project import: unexpected source member".into());
        }
    }
    if actual.len() != expected.len() {
        return Err("C++17 project import: missing source member".into());
    }
    let mut inputs = Vec::new();
    let header = read_regular(&root.join("durproject.hpp"), MAX_SOURCE)?;
    if digest(&header) != source.header_pin {
        return Err("C++17 project import: header SHA256 mismatch".into());
    }
    let header = String::from_utf8(header).map_err(|_| "C++17 project import: header UTF8 required")?;
    let mut total = header.len();
    for (file, hash) in &source.files {
        let bytes = read_regular(&root.join(file), MAX_SOURCE - total)?;
        total += bytes.len();
        if digest(&bytes) != *hash {
            return Err(format!("C++17 project import: {file} source SHA256 mismatch"));
        }
        inputs.push(String::from_utf8(bytes).map_err(|_| "C++17 project import: invalid source UTF8")?);
    }
    let ordered = inputs
        .iter()
        .skip(1)
        .chain(inputs.iter().take(1))
        .map(String::as_str)
        .collect::<Vec<_>>();
    let mut units = super::genesis_typed_import_cpp::import_cpp_project_units(&ordered, &header)?;
    // Publish canonical DURPROJECT3 layout: entry first, then sorted modules.
    units.rotate_right(1);
    let mut manifest = format!(
        "DURPROJECT 3\nname {}\nversion {}\nprofile typed\n",
        source.name, source.version
    );
    let mut files = std::collections::BTreeMap::new();
    let mut rows = Vec::new();
    for (i, ((file, hash), unit)) in source.files.iter().zip(units).enumerate() {
        let name = format!(
            "{}.dur",
            file.strip_suffix(".cpp")
                .ok_or("C++17 project import: invalid extension")?
        );
        manifest.push_str(&format!(
            "{} {name}\n",
            if i == 0 { "entry" } else { "module" }
        ));
        rows.push(format!(r#"{{"source":"{file}","source_sha256":"{hash}","output":"{name}","output_sha256":"{}"}}"#, digest(unit.as_bytes())));
        if files.insert(name, unit.into_bytes()).is_some() {
            return Err("C++17 project import: duplicate output".into());
        }
    }
    let state = typed_snapshot_from(manifest.as_bytes(), &mut |file, limit| {
        let bytes = files
            .get(file)
            .ok_or("C++17 project import: missing translated unit")?;
        if bytes.len() > limit {
            return Err("C++17 project import: translated aggregate size limit".into());
        }
        Ok(bytes.clone())
    })?;
    files.insert(MANIFEST.into(), manifest.into_bytes());
    files.insert(LOCK.into(), state.lock.as_bytes().to_vec());
    files.insert(ARTIFACT.into(), state.ir.as_bytes().to_vec());
    let report = format!(
        r#"{{"profile":"genesis-typed-cpp-project-source-import-v1","project":"{}","version":"{}","source_language":"cpp","namespace":"dur_source","source_manifest_sha256":"{pin}","source_header":"durproject.hpp","source_header_sha256":"{}","manifest_format":3,"dur_manifest_sha256":"{}","dur_lock_sha256":"{}","dur_ir_sha256":"{}","source_units":[{}],"exact_source_membership":true,"source_only":true,"locked":true,"executed":false,"proof":false,"scope":"flat explicit C++17 scalar declaration units; bounded checked subset, canonical pinned namespace/header prototypes, checked cross-unit calls; no arbitrary preprocessing, dependencies or metadata recovery"}}"#,
        state.name,
        state.version,
        source.header_pin,
        state.manifest_sha256,
        digest(state.lock.as_bytes()),
        digest(state.ir.as_bytes()),
        rows.join(",")
    ) + "\n";
    // Reject no-clobber before writing; rollback only our own created entries.
    source_import_check_publication(root, output)?;
    fs::create_dir(output).map_err(|e| fs_err("create new C-imported project", output, e))?;
    let mut created = Vec::new();
    for (name, bytes) in &files {
        if let Err(reason) = write_new(output, name, bytes) {
            let mut failed = 0;
            for previous in created.iter().rev() {
                if fs::remove_file(output.join(previous)).is_err() {
                    failed += 1;
                }
            }
            if fs::remove_dir(output).is_err() {
                failed += 1;
            }
            return Err(if failed == 0 {
                reason
            } else {
                format!("{reason}; C++17 project import rollback incomplete ({failed} entries)")
            });
        }
        created.push(name);
    }
    Ok(report)
}
