// A real editable project with exact existing scalar emission, explicit
// declaration-unit mapping, deterministic metadata and no execution.
struct MorphArtifactSet {
    files: Vec<(String, Vec<u8>)>,
    report: String,
}
fn typed_project_morph_artifacts(root: &Path, target: &str, pin: &str) -> R<MorphArtifactSet> {
    if !matches!(target, "c" | "rust" | "go" | "python" | "javascript" | "typescript" | "cpp" | "kotlin") {
        return Err("Typed Morph project: only c, rust, go, python, javascript, typescript, cpp and kotlin supported".into());
    }
    typed_pin_budget(pin, "65536")?;
    root_directory(root)?;
    let manifest = read_regular(&root.join(MANIFEST), MAX_MANIFEST)?;
    let mut declared = std::collections::BTreeMap::new();
    let mut source_files = Vec::new();
    let mut source_ranges = Vec::new();
    let mut virtual_offset = 0usize;
    let state = typed_snapshot_from(&manifest, &mut |file, limit| {
        let bytes = read_regular(&root.join(file), limit)?;
        let unit = std::str::from_utf8(&bytes)
            .map_err(|_| "Typed Morph project: invalid UTF-8 declaration unit")?;
        let ast = super::parse::parse_unlinked(unit)
            .map_err(|why| format!("Typed Morph project: {file}: {why}"))?;
        let index = source_files.len();
        if index != 0 {
            virtual_offset = virtual_offset
                .checked_add(1)
                .ok_or("Typed Morph project: source offset overflow")?;
        }
        let start = virtual_offset;
        virtual_offset = virtual_offset
            .checked_add(bytes.len())
            .ok_or("Typed Morph project: source offset overflow")?;
        source_ranges.push((start, virtual_offset));
        for f in ast.functions {
            if declared.insert(f.name, index).is_some() {
                return Err("Typed Morph project: ambiguous declaration origin".into());
            }
        }
        source_files.push(file.to_owned());
        Ok(bytes)
    })?;
    if source_files
        .iter()
        .map(String::as_str)
        .ne(state.sources.iter().map(|(name, _)| name.as_str()))
    {
        return Err("Typed Morph project: source inventory mismatch".into());
    }
    let lock = read_regular(&root.join(LOCK), state.lock.len())?;
    if lock != state.lock.as_bytes() || digest(&lock) != pin {
        return Err(
            "Typed Morph project: locked source or independently pinned SHA256 mismatch".into(),
        );
    }
    let ir = read_regular(&root.join(ARTIFACT), state.ir.len())?;
    if ir != state.ir.as_bytes() {
        return Err("Typed Morph project: built artifact differs from canonical locked IR".into());
    }
    let parts = super::genesis_typed_morph::project_parts(&state.module, target)?;
    struct Unit {
        source: Option<String>,
        stem: String,
        names: Vec<String>,
        text: String,
    }
    let mut units = Vec::new();
    for (i, file) in source_files.iter().enumerate() {
        let stem = file
            .strip_suffix(".dur")
            .ok_or("Typed Morph project: invalid source basename")?
            .replace('-', "_");
        units.push(Unit {
            source: Some(file.clone()),
            stem: format!("unit_{i:02}_{stem}"),
            names: vec![],
            text: String::new(),
        });
    }
    let generated = units.len();
    units.push(Unit {
        source: None,
        stem: "unit_generated".into(),
        names: vec![],
        text: String::new(),
    });
    for (name, body) in parts.functions {
        let ix = declared.get(&name).copied().unwrap_or(generated);
        let unit = &mut units[ix];
        unit.names.push(name);
        if target == "rust" {
            let rest = body
                .strip_prefix("\nfn ")
                .ok_or("Typed Morph project: unexpected Rust function boundary")?;
            unit.text.push_str("\npub(crate) fn ");
            unit.text.push_str(rest);
        } else {
            unit.text.push_str(&body);
        }
    }
    if units.last().is_some_and(|u| u.names.is_empty()) {
        units.pop();
    }
    let extension = match target {
        "c" => "c",
        "go" => "go",
        "python" => "py",
        "javascript" => "mjs",
        "typescript" => "mts",
        "cpp" => "cpp",
        "kotlin" => "kt",
        _ => "rs",
    };
    let mut files: Vec<(String, Vec<u8>)> = Vec::new();
    let mut unit_rows = Vec::new();
    let mut code_names = Vec::new();
    let mut root_code = String::new();
    let mut python_link = String::new();
    if target == "c" {
        files.push((
            "dur_project.h".into(),
            format!(
                "#ifndef DUR_MORPH_PROJECT_H\n#define DUR_MORPH_PROJECT_H\n{}\n#endif\n",
                parts.prelude
            )
            .into_bytes(),
        ));
        root_code.push_str("#include \"dur_project.h\"\n");
    } else if target == "cpp" {
        files.push(("dur_project.hpp".into(),format!("#ifndef DUR_MORPH_PROJECT_HPP\n#define DUR_MORPH_PROJECT_HPP\n{}\n#endif\n",parts.prelude).into_bytes()));
        root_code.push_str("#include \"dur_project.hpp\"\n");
    } else if target == "go" {
        // Go imports are file-local; the runtime holds its exact prelude and
        // the standalone entry imports fmt independently. All units share one
        // package and intentionally introduce no imported dependencies.
        files.push(("dur_runtime.go".into(), parts.prelude.as_bytes().to_vec()));
        root_code.push_str("package main\n\nimport \"fmt\"\n");
    } else if target == "python" {
        files.push(("dur_runtime.py".into(), parts.prelude.as_bytes().to_vec()));
        python_link.push_str("# DUR Morph explicit declaration-unit links.\n");
        root_code.push_str(
            "from dur_runtime import DurTrap\nfrom dur_project_link import dur_fn_main\n",
        );
    } else if target == "javascript" {
        let runtime = format!("{}\nexport {{ durChecked, durIntArg, durBoolArg, durDiv, durRem, durShl, durShr }};\n", parts.prelude);
        files.push(("dur_runtime.mjs".into(), runtime.into_bytes()));
        root_code.push_str("import process from 'node:process';\nimport { fileURLToPath } from 'node:url';\nimport { realpathSync } from 'node:fs';\nimport { DurTrap } from './dur_runtime.mjs';\nimport { dur_fn_main } from './dur_project_link.mjs';\n");
    } else if target == "typescript" {
        let runtime = format!("{}\nexport {{ durChecked, durIntArg, durBoolArg, durDiv, durRem, durShl, durShr }};\n", parts.prelude);
        files.push(("dur_runtime.mts".into(), runtime.into_bytes()));
        root_code.push_str("import { DurTrap } from './dur_runtime.mjs';\nimport { dur_fn_main } from './dur_project_link.mjs';\ndeclare const process: { exitCode?: number };\n");
    } else if target == "kotlin" {
        // The public facade retains the existing scalar API. Runtime helpers
        // are shared only within the compiled Kotlin module.
        root_code.push_str(&parts.prelude.replace("    private fun ", "    internal fun "));
    } else {
        root_code.push_str("#![allow(unused_imports)]\n");
        root_code.push_str(&parts.prelude);
    }
    for unit in &units {
        // Avoid Go's special `_GOOS`, `_GOARCH` and `_test.go` suffixes even
        // when a source unit is named `windows.dur` or `test.dur`.
        let filename = if target == "go" {
            format!("{}_durunit.go", unit.stem)
        } else {
            format!("{}.{}", unit.stem, extension)
        };
        let source_json = unit
            .source
            .as_ref()
            .map_or_else(|| "null".into(), |name| format!("\"{name}\""));
        // Function names originate in the checked ASCII identifier grammar.
        let names = unit
            .names
            .iter()
            .map(|n| format!("\"{n}\""))
            .collect::<Vec<_>>()
            .join(",");
        unit_rows.push(format!(
            r#"{{"source":{source_json},"output":"{filename}","functions":[{names}]}}"#
        ));
        let label = unit
            .source
            .as_deref()
            .unwrap_or("generated lowering helpers");
        let text = if target == "c" {
            format!(
                "/* DUR Morph declaration unit: {label}. */\n#include \"dur_project.h\"\n{}",
                unit.text
            )
        } else if target == "cpp" {
            format!("// DUR Morph declaration unit: {label}.\n#include \"dur_project.hpp\"\nnamespace dur_genesis {{ namespace detail {{\n{}\n}} }}\n", unit.text)
        } else if target == "go" {
            format!(
                "// DUR Morph declaration unit: {label}.\npackage main\n{}",
                unit.text
            )
        } else if target == "python" {
            for name in &unit.names {
                let function = super::genesis_typed_morph::python_project_symbol(name);
                python_link.push_str(&format!("from {} import {function}\n", unit.stem));
            }
            format!("# DUR Morph declaration unit: {label}.\nfrom dur_runtime import dur_checked, dur_bool, dur_div, dur_rem, dur_shl, dur_shr\n{}",unit.text)
        } else if matches!(target, "javascript" | "typescript") {
            let symbols = |names: &[String]| names.iter().map(|name| super::genesis_typed_morph::python_project_symbol(name)).collect::<Vec<_>>().join(", ");
            let mut imports = String::new();
            for other in &units {
                if other.stem != unit.stem && !other.names.is_empty() {
                    imports.push_str(&format!("import {{ {} }} from './{}.mjs';\n", symbols(&other.names), other.stem));
                }
            }
            if !unit.names.is_empty() {
                python_link.push_str(&format!("export {{ {} }} from './{}.mjs';\n", symbols(&unit.names), unit.stem));
            }
            format!("// DUR Morph declaration unit: {label}.\nimport {{ durChecked, durIntArg, durBoolArg, durDiv, durRem, durShl, durShr }} from './dur_runtime.mjs';\n{imports}{}",unit.text)
        } else if target == "kotlin" {
            let mut imports = String::new();
            for helper in ["dur_add", "dur_sub", "dur_mul", "dur_neg", "dur_div", "dur_rem", "dur_shl", "dur_shr"] {
                imports.push_str(&format!("import DurProgram.{helper}\n"));
            }
            for other in &units {
                if other.stem != unit.stem {
                    for name in &other.names {
                        let symbol = super::genesis_typed_morph::python_project_symbol(name);
                        imports.push_str(&format!("import DurProgram.{symbol}\n"));
                    }
                }
            }
            for name in &unit.names {
                let f = state.module.functions.iter().find(|f| f.name == *name)
                    .ok_or("Typed Morph project: missing Kotlin function signature")?;
                root_code.push_str(&super::genesis_typed_morph::kotlin_project_wrapper(f, &unit.stem));
            }
            format!("// DUR Morph declaration unit: {label}.\n@file:Suppress(\"UNUSED_PARAMETER\", \"UNUSED_VARIABLE\")\n{imports}\ninternal object {} {{\n{}\n}}\n",unit.stem,unit.text)
        } else {
            root_code.push_str(&format!("\nmod {};\nuse {}::*;\n", unit.stem, unit.stem));
            format!(
                "// DUR Morph declaration unit: {label}.\nuse crate::*;\n{}",
                unit.text
            )
        };
        code_names.push(filename.clone());
        files.push((filename, text.into_bytes()));
    }
    root_code.push_str(&parts.entry);
    let build = if target == "c" {
        files.push(("dur_entry.c".into(), root_code.into_bytes()));
        files.push(("Makefile".into(),format!("CC ?= cc\nCFLAGS ?= -std=c11 -O2 -Wall -Wextra\nSOURCES := dur_entry.c {}\n.PHONY: all\nall: dur-program\ndur-program: $(SOURCES) dur_project.h\n\t$(CC) $(CFLAGS) $(SOURCES) -o $@\n",code_names.join(" ")).into_bytes()));
        format!(
            "cc -std=c11 -O2 -Wall -Wextra dur_entry.c {} -o dur-program",
            code_names.join(" ")
        )
    } else if target == "cpp" {
        files.push(("dur_entry.cpp".into(), root_code.into_bytes()));
        files.push(("Makefile".into(),format!("CXX ?= c++\nCXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -pedantic-errors\nSOURCES := dur_entry.cpp {}\n.PHONY: all\nall: dur-program\ndur-program: $(SOURCES) dur_project.hpp\n\t$(CXX) $(CXXFLAGS) $(SOURCES) -o $@\n",code_names.join(" ")).into_bytes()));
        format!("c++ -std=c++17 -O2 -Wall -Wextra -pedantic-errors dur_entry.cpp {} -o dur-program",code_names.join(" "))
    } else if target == "go" {
        files.push(("dur_entry.go".into(), root_code.into_bytes()));
        files.push((
            "go.mod".into(),
            format!("module dur-morph.local/{}\n\ngo 1.22\n", state.name).into_bytes(),
        ));
        "GOENV=off GOFLAGS= GOTOOLCHAIN=local GOWORK=off GOPROXY=off GOSUMDB=off CGO_ENABLED=0 go build -mod=readonly -buildvcs=false -o dur-program .".into()
    } else if target == "python" {
        files.push(("dur_project_link.py".into(), python_link.into_bytes()));
        files.push(("dur_entry.py".into(), root_code.into_bytes()));
        "python3 -E -s -S -B dur_entry.py".into()
    } else if target == "javascript" {
        files.push(("dur_project_link.mjs".into(), python_link.into_bytes()));
        files.push(("dur_entry.mjs".into(), root_code.into_bytes()));
        "node dur_entry.mjs".into()
    } else if target == "typescript" {
        root_code.push_str("try {\n    console.log(dur_fn_main().toString());\n} catch (error) {\n    if (!(error instanceof DurTrap)) throw error;\n    console.error('DUR: arithmetic trap');\n    process.exitCode = 1;\n}\n");
        files.push(("dur_project_link.mts".into(), python_link.into_bytes()));
        files.push(("dur_entry.mts".into(), root_code.into_bytes()));
        "tsc --strict --noEmitOnError --target ES2022 --module NodeNext --outDir ../dur-js-build *.mts".into()
    } else if target == "kotlin" {
        files.push(("DurProgram.kt".into(), root_code.into_bytes()));
        format!("kotlinc -Werror DurProgram.kt {} -include-runtime -d dur-program.jar",code_names.join(" "))
    } else {
        files.push(("main.rs".into(), root_code.into_bytes()));
        files.push(("Cargo.toml".into(),format!("[package]\nname = \"dur-morph-project\"\nversion = \"{}\"\nedition = \"2021\"\n\n[[bin]]\nname = \"dur-program\"\npath = \"main.rs\"\n",state.version).into_bytes()));
        "rustc --edition=2021 -O main.rs -o dur-program".into()
    };
    let readme = if target == "python" {
        format!("# {} {} — DUR Morph Python\n\nEditable target project from pinned typed DURPROJECT {}.\n\nRun from this directory (no dependencies; -B avoids writing bytecode caches):\n\n```sh\n{build}\n```\n\nDeclaration units import the checked runtime and resolve calls through explicit dur_project_link.py. Function-local link imports allow a declaration unit to be imported directly without circular initialization. Original declaration-unit names and concrete function mapping are in morph.json; generated helpers remain separate. The source.durir, source.dur.lock and source.dur.project files are immutable provenance sidecars; original comments/source text are not included. Changes to exported code invalidate these original output hashes. Conversion did not execute target code or establish formal equivalence.\n",state.name,state.version,state.manifest_format)
    } else if target == "javascript" {
        format!("# {} {} — DUR Morph JavaScript\n\nEditable Node ESM project from pinned typed DURPROJECT {}.\n\nRun from this directory (no package dependencies):\n\n    {build}\n\nExact checked BigInt i64 and Bool semantics. Each declaration unit exports functions and imports the checked runtime and other units. The link module re-exports all concrete functions, including generated helpers. Original unit names and function mapping are in morph.json; source.durir, source.dur.lock and source.dur.project are provenance sidecars. Conversion did not execute target code or establish formal equivalence.\n",state.name,state.version,state.manifest_format)
    } else if target == "typescript" {
        format!("# {} {} — DUR Morph TypeScript\n\nEditable Node-targeted TypeScript ESM project from pinned typed DURPROJECT {}.\n\nCompile all .mts files with TypeScript in a separate output directory, then run Node (no package dependencies):\n\n    {build}\n    node ../dur-js-build/dur_entry.mjs\n\nExact checked bigint i64 and boolean semantics, runtime guards and typed declarations. Each declaration unit exports functions and imports the checked runtime and other units. The link re-exports all concrete functions, including generated helpers. Original unit names and function mapping are in morph.json; source.durir, source.dur.lock and source.dur.project are provenance sidecars. Conversion did not execute target code or establish formal equivalence.\n",state.name,state.version,state.manifest_format)
    } else if target == "kotlin" {
        format!("# {} {} — DUR Morph Kotlin/JVM\n\nEditable Kotlin project from pinned typed DURPROJECT {}.\n\nCompile using a local Kotlin/JVM compiler and run Java (no package dependencies):\n\n    {build}\n    java -cp dur-program.jar DurProgram\n\nDurProgram exposes the typed scalar public facade and checked internal runtime. Concrete functions live in separate source-unit objects with explicit imports. Original unit names and function mapping are in morph.json; source.durir, source.dur.lock and source.dur.project are provenance sidecars. Build outside the export when preserving exact membership. Conversion did not execute target code or establish formal equivalence.\n",state.name,state.version,state.manifest_format)
    } else {
        format!("# {} {} — DUR Morph {target}\n\nEditable target project from pinned typed DURPROJECT {}.\n\nBuild from this directory (no dependencies):\n\n```sh\n{build}\n./dur-program\n```\n\nThe original declaration-unit names and concrete function mapping are in morph.json. Generated lowering helpers are separate. The source.durir, source.dur.lock and source.dur.project files are immutable provenance sidecars; original comments/source text are not included. Changes to exported code invalidate these original output hashes. Conversion did not execute target code or establish formal equivalence.\n",state.name,state.version,state.manifest_format)
    };
    files.push(("README.md".into(), readme.into_bytes()));
    files.push(("source.durir".into(), ir));
    files.push(("source.dur.lock".into(), lock));
    files.push(("source.dur.project".into(), manifest));
    let mut total = 0usize;
    for (name, bytes) in &files {
        if !name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.'))
            || name == "."
            || name == ".."
        {
            return Err("Typed Morph project: invalid output basename".into());
        }
        total = total
            .checked_add(bytes.len())
            .ok_or("Typed Morph project: output size overflow")?;
    }
    if total > 32 * 1024 * 1024 {
        return Err("Typed Morph project: output exceeds 32 MiB".into());
    }
    let sources = state
        .sources
        .iter()
        .zip(source_ranges.iter())
        .map(|((name,hash),(start,end))|format!(r#"{{"file":"{name}","sha256":"{hash}","virtual_start":{start},"virtual_end":{end}}}"#))
        .collect::<Vec<_>>();
    let function_spans = state
        .module
        .functions
        .iter()
        .map(|f| {
            format!(
                r#"{{"function":"{}","terminal_span":[{},{}]}}"#,
                f.name, f.span.0, f.span.1
            )
        })
        .collect::<Vec<_>>();
    let outputs = files
        .iter()
        .map(|(name, bytes)| {
            format!(
                r#"{{"file":"{name}","sha256":"{}","bytes":{}}}"#,
                digest(bytes),
                bytes.len()
            )
        })
        .collect::<Vec<_>>();
    let report = format!(
        r#"{{"profile":"genesis-typed-project-morph-v1","project":"{}","version":"{}","target":"{target}","manifest_format":{},"manifest_sha256":"{}","lock_sha256":"{pin}","ir_sha256":"{}","locked":true,"built_ir_verified":true,"executed":false,"proof":false,"original_source_included":false,"scope":"flat typed scalar declaration units; generated helpers separate; no dependencies","source_span_scope":"IR8 terminal spans in virtual source; generated helper attribution separate","sources":[{}],"units":[{}],"ir_functions":[{}],"outputs":[{}]}}"#,
        state.name,
        state.version,
        state.manifest_format,
        state.manifest_sha256,
        digest(state.ir.as_bytes()),
        sources.join(","),
        unit_rows.join(","),
        function_spans.join(","),
        outputs.join(",")
    ) + "\n";
    files.push(("morph.json".into(), report.as_bytes().to_vec()));
    Ok(MorphArtifactSet { files, report })
}
fn typed_project_convert(root: &Path, target: &str, pin: &str, output: &Path) -> R<String> {
    let canonical = if matches!(target, "python" | "javascript" | "typescript" | "cpp" | "kotlin") {
        Some(source_import_paths(root, output)?)
    } else {
        None
    };
    let (root, output) = canonical.as_ref().map_or((root, output), |(root, output)|
        (root.as_path(), output.as_path()));
    let MorphArtifactSet { files, report } = typed_project_morph_artifacts(root, target, pin)?;
    // Never replace an existing target. Roll back only entries created here.
    if canonical.is_some() { source_import_check_publication(root, output)?; }
    fs::create_dir(output).map_err(|e| fs_err("create new Morph project", output, e))?;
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
                format!("{reason}; Typed Morph project rollback incomplete ({failed} entries)")
            });
        }
        created.push(name);
    }
    Ok(report)
}

/// Recompute the entire canonical target from independently pinned original
/// source/build bytes. Do not trust target metadata or use it to choose paths.
fn typed_project_verify_morph(root: &Path, target: &str, pin: &str, exported: &Path) -> R<String> {
    let (_, report) = typed_project_verified_artifacts(root, target, pin, exported)?;
    Ok(report)
}
fn typed_project_verified_artifacts(
    root: &Path,
    target: &str,
    pin: &str,
    exported: &Path,
) -> R<(MorphArtifactSet, String)> {
    let artifacts = typed_project_morph_artifacts(root, target, pin)?;
    let files = &artifacts.files;
    let report = &artifacts.report;
    root_directory(exported)?;
    let expected: std::collections::BTreeSet<&str> =
        files.iter().map(|(name, _)| name.as_str()).collect();
    if expected.len() != files.len() {
        return Err("Typed Morph project: duplicate expected output basename".into());
    }
    let mut actual = std::collections::BTreeSet::new();
    for entry in fs::read_dir(exported).map_err(|e| fs_err("list Morph project", exported, e))? {
        let entry = entry.map_err(|e| fs_err("read Morph member", exported, e))?;
        let name = entry
            .file_name()
            .into_string()
            .map_err(|_| "Typed Morph project: non-UTF8 target member")?;
        if actual.len() >= expected.len()
            || !expected.contains(name.as_str())
            || !actual.insert(name)
        {
            return Err("Typed Morph project: unexpected target member; require exact unbuilt exported directory".into());
        }
    }
    if actual.len() != expected.len() {
        return Err("Typed Morph project: missing target member".into());
    }
    let mut total = 0usize;
    let mut members = Vec::new();
    for (name, bytes) in files {
        let observed = read_regular(&exported.join(name), bytes.len())?;
        if observed != *bytes {
            return Err(format!(
                "Typed Morph project: target member {name} differs from regenerated pinned output"
            ));
        }
        total = total
            .checked_add(bytes.len())
            .ok_or("Typed Morph project: verified size overflow")?;
        members.push(format!(
            r#"{{"file":"{name}","sha256":"{}","bytes":{}}}"#,
            digest(bytes),
            bytes.len()
        ));
    }
    let export_report = report
        .strip_suffix('\n')
        .ok_or("Typed Morph project: invalid export report framing")?;
    let verification = format!(
        r#"{{"profile":"genesis-typed-project-morph-verified-v1","target":"{target}","lock_sha256":"{pin}","morph_manifest_sha256":"{}","verified":true,"exact_membership":true,"executed":false,"proof":false,"wrote_files":false,"scope":"regenerated exact target bytes; not authentication or semantic equivalence proof","file_count":{},"total_bytes":{total},"members":[{}],"export":{export_report}}}"#,
        digest(report.as_bytes()),
        members.len(),
        members.join(",")
    ) + "\n";
    Ok((artifacts, verification))
}
