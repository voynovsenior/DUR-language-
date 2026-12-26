// Source-only project import; no foreign executable, generated metadata,
// package manager, or arbitrary dependency/module resolution is consulted.
const TYPESCRIPT_IMPORT_MANIFEST: &str = "typescript.import";
const TYPESCRIPT_IMPORT_MANIFEST_LIMIT: usize = 2048;
struct TypeScriptImportManifest<'a> {
    name: &'a str,
    version: &'a str,
    files: Vec<(&'a str, &'a str)>, // entry first, then sorted modules
}
fn typescript_import_basename(name: &str) -> bool {
    // Canonical local independent TypeScript source modules only.
    name.strip_suffix(".mts").is_some_and(|s| {
        portable_slug(s)
            && (s == "durmain" || s.strip_prefix("durunit").is_some_and(|suffix| !suffix.is_empty()))
            && s.bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())
    })
}
fn typescript_import_member<'a>(row: &'a str, prefix: &str) -> R<(&'a str, &'a str)> {
    let row = row
        .strip_prefix(prefix)
        .ok_or("TypeScript project import: missing source row")?;
    let (name, pin) = row
        .split_once(' ')
        .ok_or("TypeScript project import: missing source hash")?;
    if !typescript_import_basename(name) || typed_pin_budget(pin, "65536").is_err() {
        return Err("TypeScript project import: invalid source basename or SHA256".into());
    }
    Ok((name, pin))
}
fn parse_typescript_import_manifest(raw: &[u8]) -> R<TypeScriptImportManifest<'_>> {
    let text =
        std::str::from_utf8(raw).map_err(|_| "TypeScript project import: manifest UTF8 required")?;
    if raw.len() > TYPESCRIPT_IMPORT_MANIFEST_LIMIT || !text.is_ascii() || !text.ends_with('\n') {
        return Err("TypeScript project import: canonical bounded ASCII manifest required".into());
    }
    let rows = text.split_terminator('\n').collect::<Vec<_>>();
    let ["TYPESCRIPTSOURCEPROJECT 1", name, version, "modules independent", entry, modules @ ..] =
        rows.as_slice()
    else {
        return Err("TypeScript project import: invalid manifest framing".into());
    };
    let name = name
        .strip_prefix("name ")
        .ok_or("TypeScript project import: project name required")?;
    let version = version
        .strip_prefix("version ")
        .ok_or("TypeScript project import: version required")?;
    if !portable_slug(name)
        || !version_ok(version)
        || !(1..=MAX_AUX_MODULES).contains(&modules.len())
    {
        return Err("TypeScript project import: project identity or module count invalid".into());
    }
    let entry = typescript_import_member(entry, "entry ")?;
    if entry.0 != "durmain.mts" {
        return Err("TypeScript project import: canonical entry durmain.mts required".into());
    }
    let mut files = vec![entry];
    let mut previous = None;
    for row in modules {
        let unit = typescript_import_member(row, "module ")?;
        if unit.0 == entry.0 || previous.is_some_and(|p| p >= unit.0) {
            return Err("TypeScript project import: duplicate/unsorted module".into());
        }
        previous = Some(unit.0);
        files.push(unit);
    }
    Ok(TypeScriptImportManifest {
        name,
        version,
        files,
    })
}
fn typed_project_import_typescript(root: &Path, pin: &str, output: &Path) -> R<String> {
    typed_pin_budget(pin, "65536")?;
    let (resolved_root, resolved_output) = source_import_paths(root, output)?;
    let root = resolved_root.as_path();
    let output = resolved_output.as_path();
    let raw = read_regular(&root.join(TYPESCRIPT_IMPORT_MANIFEST), TYPESCRIPT_IMPORT_MANIFEST_LIMIT)?;
    if digest(&raw) != pin {
        return Err("TypeScript project import: independently pinned manifest SHA256 mismatch".into());
    }
    let source = parse_typescript_import_manifest(&raw)?;
    let expected = source
        .files
        .iter()
        .map(|(name, _)| *name)
        .chain(std::iter::once(TYPESCRIPT_IMPORT_MANIFEST))
        .collect::<std::collections::BTreeSet<_>>();
    let mut actual = std::collections::BTreeSet::new();
    for member in fs::read_dir(root).map_err(|e| fs_err("list TypeScript imports", root, e))? {
        let member = member.map_err(|e| fs_err("read TypeScript import member", root, e))?;
        let name = member
            .file_name()
            .into_string()
            .map_err(|_| "TypeScript project import: invalid member name")?;
        if actual.len() == expected.len()
            || !expected.contains(name.as_str())
            || !actual.insert(name)
        {
            return Err("TypeScript project import: unexpected source member".into());
        }
    }
    if actual.len() != expected.len() {
        return Err("TypeScript project import: missing source member".into());
    }
    let mut inputs = Vec::new();
    let mut total = 0usize;
    for (file, hash) in &source.files {
        let bytes = read_regular(&root.join(file), MAX_SOURCE - total)?;
        total += bytes.len();
        if digest(&bytes) != *hash {
            return Err(format!(
                "TypeScript project import: {file} source SHA256 mismatch"
            ));
        }
        inputs.push(
            String::from_utf8(bytes).map_err(|_| "TypeScript project import: invalid source UTF8")?,
        );
    }
    let names = source.files.iter().skip(1).map(|(name, _)| {
        name.strip_suffix(".mts").ok_or("TypeScript project import: invalid module extension")
    }).collect::<Result<Vec<_>, _>>()?;
    let module_text = inputs.iter().skip(1).map(String::as_str).collect::<Vec<_>>();
    let mut units = super::genesis_typed_import_js::import_typescript_project_units(
        &inputs[0], &names, &module_text)?;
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
            file.strip_suffix(".mts")
                .ok_or("TypeScript project import: invalid extension")?
        );
        manifest.push_str(&format!(
            "{} {name}\n",
            if i == 0 { "entry" } else { "module" }
        ));
        rows.push(format!(r#"{{"source":"{file}","source_sha256":"{hash}","output":"{name}","output_sha256":"{}"}}"#, digest(unit.as_bytes())));
        if files.insert(name, unit.into_bytes()).is_some() {
            return Err("TypeScript project import: duplicate output".into());
        }
    }
    let state = typed_snapshot_from(manifest.as_bytes(), &mut |file, limit| {
        let bytes = files
            .get(file)
            .ok_or("TypeScript project import: missing translated unit")?;
        if bytes.len() > limit {
            return Err("TypeScript project import: translated aggregate size limit".into());
        }
        Ok(bytes.clone())
    })?;
    files.insert(MANIFEST.into(), manifest.into_bytes());
    files.insert(LOCK.into(), state.lock.as_bytes().to_vec());
    files.insert(ARTIFACT.into(), state.ir.as_bytes().to_vec());
    let report = format!(
        r#"{{"profile":"genesis-typed-typescript-project-source-import-v1","project":"{}","version":"{}","source_language":"typescript","modules":"independent","source_manifest_sha256":"{pin}","manifest_format":3,"dur_manifest_sha256":"{}","dur_lock_sha256":"{}","dur_ir_sha256":"{}","source_units":[{}],"exact_source_membership":true,"source_only":true,"locked":true,"executed":false,"proof":false,"scope":"flat explicit TypeScript scalar declaration units; bounded checked scalar subset, exact explicit local ESM imports, independent helper modules, checked cross-unit signatures; no packages, dependencies, execution or metadata recovery"}}"#,
        state.name,
        state.version,
        state.manifest_sha256,
        digest(state.lock.as_bytes()),
        digest(state.ir.as_bytes()),
        rows.join(",")
    ) + "\n";
    // Reject no-clobber before writing; rollback only our own created entries.
    source_import_check_publication(root, output)?;
    fs::create_dir(output).map_err(|e| fs_err("create new TypeScript-imported project", output, e))?;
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
                format!("{reason}; TypeScript project import rollback incomplete ({failed} entries)")
            });
        }
        created.push(name);
    }
    Ok(report)
}
