#![forbid(unsafe_code)]
#[path = "support/temp_dir.rs"]
mod temp_dir;

use std::fs;
use std::io::Write;
use std::process::{Command, Stdio};

#[test]
fn unresolved_names_have_project_relative_original_utf8_ranges() {
    let dir = temp_dir::reserve("dur-primary-type-range");
    let entry = dir.join("main.dur");
    let library = dir.join("values.dur");
    fs::write(&entry, b"import values; int main(){return answer();}").unwrap();
    let bad = "module values;\r\n/* café 🦀 */ int answer(){return missing;}";
    fs::write(&library, bad).unwrap();
    let start = bad.find("missing").unwrap();
    let (report, ok) = durc::next::check_json_file(&entry);
    assert!(
        !ok && report.contains("\"code\":\"DUR-E-TYPE\""),
        "{report}"
    );
    assert!(
        report.contains(&format!(
            r#""primary":{{"file":"values.dur","start":{start},"end":{}}}"#,
            start + 7
        )),
        "{report}"
    );
    assert!(!report.contains("\"related\"") && !report.contains(&*dir.to_string_lossy()));

    fs::write(&library, "module values;int answer(){return 42;}").unwrap();
    let unsaved = "/* 😃 */ int main(){return absent;}";
    let start = unsaved.find("absent").unwrap();
    let empty = dir.join("no-toolchain");
    fs::create_dir(&empty).unwrap();
    let mut child = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-overlay-json")
        .arg(&entry)
        .env("PATH", &empty)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(unsaved.as_bytes())
        .unwrap();
    let out = child.wait_with_output().unwrap();
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    let overlay = String::from_utf8(out.stdout).unwrap();
    assert!(
        overlay.contains(&format!(
            r#""primary":{{"file":"main.dur","start":{start},"end":{}}}"#,
            start + 6
        )),
        "{overlay}"
    );
    assert!(
        durc::next::check_json_file(&entry).1,
        "saved source not preserved"
    );

    let wrong_return = "int main(){return false;}";
    fs::write(&entry, wrong_return).unwrap();
    type_span(&durc::next::check_json_file(&entry), "main.dur", "false",
              wrong_return, "type mismatch in return");
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn invalid_projections_and_immutable_writes_show_their_original_expression() {
    let dir = temp_dir::reserve("dur-type-field-ranges");
    let file = dir.join("main.dur");
    for (source, spelling, reason) in [
        (
            "/* 🦀 */ struct Inner{int value;}struct Outer{Inner child;}int main(){Outer p=Outer{child:Inner{value:42}};return p.child.missing;}",
            "p.child.missing",
            "unknown field Inner.missing",
        ),
        (
            "/* é */ int main(){int not_mutable=0;not_mutable=42;return not_mutable;}",
            "not_mutable=42",
            "assignment to immutable binding",
        ),
    ] {
        fs::write(&file, source).unwrap();
        let (report, good) = durc::next::check_json_file(&file);
        let start = source.find(spelling).unwrap();
        let length = spelling.split('=').next().unwrap().len();
        assert!(!good && report.contains(reason), "{report}");
        assert!(
            report.contains(&format!(
                r#""primary":{{"file":"main.dur","start":{start},"end":{}}}"#,
                start + length
            )),
            "{report}"
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

fn load_span(report: &(String, bool), file: &str, start: usize, end: usize) {
    assert!(
        !report.1 && report.0.contains(r#""code":"DUR-E-LOAD""#),
        "{report:?}"
    );
    assert!(
        report.0.contains(&format!(
            r#""primary":{{"file":"{file}","start":{start},"end":{end}}}"#,
        )),
        "{report:?}"
    );
    assert!(!report.0.contains("\"related\""), "{report:?}");
}

#[test]
fn syntax_locations_survive_import_context_batch_session_and_overlay() {
    let dir = temp_dir::reserve("dur-primary-syntax-range");
    let main = dir.join("main.dur");
    let product = "import lib.bridge; int main(){return 42;}";
    fs::write(&main, product).unwrap();
    let lib = dir.join("lib");
    fs::create_dir(&lib).unwrap();
    fs::write(
        lib.join("bridge.dur"),
        "module lib.bridge; import lib.leaf;",
    )
    .unwrap();
    let source = "module /* café */ lib.leaf;\r\nint leaf(){return 😃;}";
    let leaf = lib.join("leaf.dur");
    fs::write(&leaf, source).unwrap();
    let at = source.find('😃').unwrap();
    let direct = durc::next::check_json_file(&main);
    load_span(&direct, "lib/leaf.dur", at, at + 4);
    assert!(direct.0.contains("import lib.bridge") && direct.0.contains("import lib.leaf"));
    assert_eq!(durc::next::check_deterministic_json_file(&main), direct);
    assert_eq!(
        durc::next::check_json_overlay(&main, product.as_bytes()),
        direct
    );
    let mut session = durc::next::CheckSession::default();
    assert_eq!(session.check_json(&main).0, direct);
    let (warm, cache) = session.check_json(&main);
    assert_eq!(warm, direct);
    assert!(cache.hits > 0);

    let batch = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-batch-json")
        .arg(&main)
        .arg(&main)
        .output()
        .unwrap();
    assert_eq!(batch.status.code(), Some(1));
    assert!(batch.stderr.is_empty());
    assert_eq!(
        String::from_utf8(batch.stdout)
            .unwrap()
            .matches(&direct.0)
            .count(),
        2
    );

    let header = "module lib./* café */ 😄;";
    fs::write(&leaf, header).unwrap();
    let at = header.find('😄').unwrap();
    load_span(&session.check_json(&main).0, "lib/leaf.dur", at, at + 4);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn syntax_locations_support_overlay_eof_and_leave_non_text_errors_unlocated() {
    let dir = temp_dir::reserve("dur-primary-syntax-eof");
    let file = dir.join("main.dur");
    let saved = "int main(){return 42;}";
    fs::write(&file, saved).unwrap();
    let missing_brace = "/* 🦀 */ int main(){return 42;";
    load_span(
        &durc::next::check_json_overlay(&file, missing_brace.as_bytes()),
        "main.dur",
        missing_brace.len(),
        missing_brace.len(),
    );
    let punctuation = "/* 🦀 */ int main(){return (;);}";
    let at = punctuation.find(';').unwrap();
    load_span(
        &durc::next::check_json_overlay(&file, punctuation.as_bytes()),
        "main.dur",
        at,
        at + 1,
    );
    assert_eq!(fs::read_to_string(&file).unwrap(), saved);
    for input in [
        b"//\xff".as_slice(),
        b"import missing; int main(){return 0;}",
    ] {
        let rejected = durc::next::check_json_overlay(&file, input);
        assert!(
            !rejected.1 && !rejected.0.contains("\"primary\""),
            "{rejected:?}"
        );
    }
    fs::remove_dir_all(dir).unwrap();
}

fn type_span(report: &(String, bool), file: &str, spelling: &str, source: &str, message: &str) {
    let start = source.rfind(spelling).unwrap();
    let end = start + spelling.len();
    assert!(
        !report.1 && report.0.contains(r#""code":"DUR-E-TYPE""#) && report.0.contains(message),
        "{report:?}"
    );
    assert!(
        report.0.contains(&format!(
            r#""primary":{{"file":"{file}","start":{start},"end":{end}}}"#,
        )),
        "{report:?}"
    );
    assert!(!report.0.contains("\"related\""), "{report:?}");
}

#[test]
fn named_call_errors_locate_the_callee_or_the_more_specific_inner_error() {
    let dir = temp_dir::reserve("dur-primary-call-range");
    let file = dir.join("main.dur");
    let saved = "int main(){return 42;}";
    fs::write(&file, saved).unwrap();
    for (call, spelling, message) in [
        ("ghost /* gap */ ()", "ghost", "unknown function"),
        ("id /* gap */ ()", "id", "wrong number of arguments"),
        ("id::<bool> /* gap */ (true)", "id::<bool>", "explicit type arguments"),
        ("bytes_len(false)", "bytes_len", "argument 1"),
        ("id(missing)", "missing", "unknown variable"),
        ("id(ghost())", "ghost", "unknown function"),
        ("id(false)", "id", "argument n"),
    ] {
        let source = format!("/* 🦀 */ int id(int n){{return n;}}\r\nint main(){{return {call};}}");
        let report = durc::next::check_json_overlay(&file, source.as_bytes());
        type_span(&report, "main.dur", spelling, &source, message);
    }
    assert_eq!(fs::read_to_string(&file).unwrap(), saved);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn linked_calls_keep_the_imported_file_and_written_qualified_name() {
    let dir = temp_dir::reserve("dur-imported-primary-call-range");
    let entry = dir.join("main.dur");
    fs::create_dir(dir.join("lib")).unwrap();
    fs::write(
        &entry,
        "module app scoped;import lib.bridge;int main(){return lib.bridge.answer();}",
    )
    .unwrap();
    fs::write(
        dir.join("lib/value.dur"),
        "module lib.value;pub int id(int n){return n;}",
    )
    .unwrap();
    let source = "module lib.bridge;import lib.value;\r\n/* café 🦀 */ pub int answer(){return lib./* middle */value.id /* gap */ ();}";
    fs::write(dir.join("lib/bridge.dur"), source).unwrap();
    let direct = durc::next::check_json_file(&entry);
    type_span(
        &direct,
        "lib/bridge.dur",
        "lib./* middle */value.id",
        source,
        "wrong number of arguments",
    );
    assert!(!direct.0.contains(&*dir.to_string_lossy()), "{direct:?}");
    let mut session = durc::next::CheckSession::default();
    assert_eq!(session.check_json(&entry).0, direct);
    assert_eq!(session.check_json(&entry).0, direct);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn scoped_call_lookup_errors_point_to_the_written_call_in_each_entry_mode() {
    let dir = temp_dir::reserve("dur-scoped-callee-load");
    let entry = dir.join("main.dur");
    let lib = dir.join("lib");
    fs::create_dir(&lib).unwrap();
    fs::write(
        lib.join("items.dur"),
        "module lib.items;int hidden(){return 21;}pub int visible(){return 42;}",
    )
    .unwrap();
    fs::write(
        dir.join("dur.project"),
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    )
    .unwrap();
    for (header, written, message) in [
        ("", "lib.items.visible", "not directly imported"),
        ("import lib.items;", "lib./* split */items.missing", "has no function 'missing'"),
        ("import lib.items;", "lib.items.hidden", "is private"),
        ("", "unknown", "unknown local function"),
    ] {
        let source = format!(
            "module app scoped;{header}\r\n/* café 🦀 */ int main(){{return {written}();}}"
        );
        let at = source.find(written).unwrap();
        fs::write(&entry, &source).unwrap();
        let direct = durc::next::check_json_file(&entry);
        load_span(&direct, "main.dur", at, at + 1);
        assert!(direct.0.contains(message), "{direct:?}");
        assert_eq!(durc::next::check_json_package(&dir), direct);
        assert_eq!(durc::next::check_json_overlay(&entry, source.as_bytes()), direct);
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn missing_calls_in_imported_trait_defaults_keep_the_library_location() {
    let dir = temp_dir::reserve("dur-scoped-default-load");
    let entry = dir.join("main.dur");
    fs::write(
        &entry,
        "module app scoped;import hooks;int main(){return 42;}",
    )
    .unwrap();
    let library = dir.join("hooks.dur");
    let declaration =
        "module hooks;\r\n/* Unicode: 🦀 */ pub trait Hook{static int run(Self x){return unknown(x);}}";
    fs::write(&library, declaration).unwrap();
    let start = declaration.find("unknown").unwrap();
    let direct = durc::next::check_json_file(&entry);
    load_span(&direct, "hooks.dur", start, start + 1);
    assert!(direct.0.contains("Hook::run default: unknown local function"));
    let mut session = durc::next::CheckSession::default();
    assert_eq!(session.check_json(&entry).0, direct);
    assert_eq!(session.check_json(&entry).0, direct);
    let repaired = declaration.replace("unknown(x)", "42");
    fs::write(&library, repaired).unwrap();
    assert!(session.check_json(&entry).0.1);
    fs::remove_dir_all(dir).unwrap();
}


#[test]
fn return_contract_points_to_written_value_or_bare_keyword() {
    let dir = temp_dir::reserve("dur-return-contract-range");
    let file = dir.join("main.dur");
    fs::write(
        dir.join("dur.project"),
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    )
    .unwrap();
    for (source, spelling, reason) in [
        ("/* café 🦀 */\r\nint main(){return /* start */ ('🦀') /* before semicolon */;}",
         "('🦀')", "type mismatch in return"),
        ("/* café */ int main(){return ;}", "return", "type mismatch in return"),
        ("void bad(){return (true);}int main(){return 42;}",
         "(true)", "void procedure must return without a value"),
        ("never bad(){return;}int main(){loop{}}", "return", "never procedure cannot use return"),
        ("int choose(int n){return n;}int main(){return choose(unknown);}",
         "unknown", "unknown variable"),
    ] {
        fs::write(&file, source).unwrap();
        let direct = durc::next::check_json_file(&file);
        type_span(&direct, "main.dur", spelling, source, reason);
        assert_eq!(durc::next::check_json_package(&dir), direct);
        assert_eq!(durc::next::check_json_overlay(&file, source.as_bytes()), direct);
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn initializer_and_for_bound_mismatches_locate_original_values() {
    let dir = temp_dir::reserve("dur-primary-initializer-range");
    let entry = dir.join("main.dur");
    let library = dir.join("lib.dur");
    let main_source = b"module app scoped;import lib;int main(){return lib.answer();}";
    fs::write(&entry, main_source).unwrap();
    let good = "module lib;pub int answer(){int n=42;return n;}";
    fs::write(&library, good).unwrap();
    let mut session = durc::next::CheckSession::default();
    for (body, spelling, reason) in [
        ("int n=/* πριν */ (false || true) /* after */;return n;", "(false || true)", "type mismatch in initializer n"),
        ("for(int j in (false)..1){}return 42;", "(false)", "type mismatch in for range start"),
        ("for(int j in 0..(false)){}return 42;", "(false)", "type mismatch in for range end"),
        ("int n=(missing);return n;", "missing", "unknown variable"),
    ] {
        let source = format!("module lib;\r\n/* café 🦀 */ pub int answer(){{{body}}}");
        let mut frame = format!("DUR-OVERLAY-1\nlib.dur\t{}\n", source.len()).into_bytes();
        frame.extend_from_slice(source.as_bytes());
        let ordinary = durc::next::check_project_overlays_json(&entry, frame.as_slice());
        type_span(&ordinary, "lib.dur", spelling, &source, reason);
        assert_eq!(session.check_project_overlays_json(&entry, frame.as_slice()).0, ordinary);
        let cached = session.check_project_overlays_json(&entry, frame.as_slice());
        assert_eq!(cached.0, ordinary);
        assert_eq!((cached.1.hits, cached.1.misses), (2, 0));
        assert_eq!(fs::read(&library).unwrap(), good.as_bytes());
    }
    assert!(durc::next::check_json_file(&entry).1);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn branch_condition_mismatches_locate_the_written_expression_in_each_snapshot() {
    let dir = temp_dir::reserve("dur-primary-condition-range");
    let entry = dir.join("main.dur");
    let library = dir.join("lib.dur");
    fs::write(&entry, b"module app scoped;import lib;int main(){return lib.answer();}").unwrap();
    let valid = b"module lib;pub int answer(){return 42;}";
    let mut session = durc::next::CheckSession::default();
    for (body, spelling, reason) in [
        ("if (/* first */ (21+21) /* last */) {return 1;}return 42;", "(21+21)", "type mismatch in if condition"),
        ("if(false){}else if(/* first */ (60+1)){}return 42;", "(60+1)", "type mismatch in if condition"),
        ("while (/* first */ 4 + 0 /* last */) {}return 42;", "4 + 0", "type mismatch in while condition"),
        ("match (/* first */ (1+2)) {true=>{return 42;},false=>{return 0;}}", "(1+2)", "type mismatch in if condition"),
        ("while ((unknown)) {}return 42;", "unknown", "unknown variable"),
    ] {
        let source = format!("module lib;\r\n/* café 🦀 */ pub int answer(){{{body}}}");
        let mut frame = format!("DUR-OVERLAY-1\nlib.dur\t{}\n", source.len()).into_bytes();
        frame.extend_from_slice(source.as_bytes());
        fs::write(&library, &source).unwrap();
        let direct = durc::next::check_json_file(&entry);
        type_span(&direct, "lib.dur", spelling, &source, reason);
        fs::write(&library, valid).unwrap();
        assert_eq!(durc::next::check_project_overlays_json(&entry, frame.as_slice()), direct);
        assert_eq!(session.check_project_overlays_json(&entry, frame.as_slice()).0, direct);
        assert_eq!(session.check_project_overlays_json(&entry, frame.as_slice()).0, direct);
        assert_eq!(fs::read(&library).unwrap(), valid);
    }
    assert!(durc::next::check_json_file(&entry).1);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn rejected_local_declarations_point_to_the_written_identifier() {
    let dir = temp_dir::reserve("dur-primary-binding");
    let entry = dir.join("main.dur");
    let module = dir.join("helpers.dur");
    fs::write(&entry, "import helpers; int main(){return helper(0);}").unwrap();
    let accepted = "module helpers; int helper(int n) { { int n=42; return n; } }";
    fs::write(&module, accepted).unwrap();
    assert!(durc::next::check_json_file(&entry).1);

    let mut session = durc::next::CheckSession::default();
    for (local, spelling, reason) in [
        ("int n /*gap*/ = 42;", "n /*gap*/", "duplicate local or parameter"),
        ("auto n /*gap*/ = 42;", "n /*gap*/", "duplicate local or parameter"),
        ("const int n /*gap*/ = 42;", "n /*gap*/", "duplicate local or parameter"),
        ("mut own Bytes n /*gap*/ ;", "n /*gap*/", "duplicate local or parameter"),
        ("for(int Label /*gap*/ in 0..1){}", "Label /*gap*/", "binding shadows type name"),
        ("int n = missing;", "missing", "unknown variable"),
        ("int n = false;", "false", "type mismatch in initializer"),
    ] {
        let source = format!(
            "module helpers;\r\nstruct Label{{int v;}} /* ⚙️ 🦀 */ int helper(int n){{{local} return n;}}"
        );
        let offset = source.find(spelling).unwrap();
        let token = spelling.split_whitespace().next().unwrap();
        let assert_diagnostic = |report: &(String, bool)| {
            assert!(!report.1 && report.0.contains(reason), "{report:?}");
            assert!(
                report.0.contains(&format!(
                    r#""primary":{{"file":"helpers.dur","start":{offset},"end":{}}}"#,
                    offset + token.len()
                )),
                "{report:?}"
            );
        };
        fs::write(&module, &source).unwrap();
        let direct = durc::next::check_json_file(&entry);
        assert_diagnostic(&direct);
        fs::write(&module, accepted).unwrap();
        let mut frame = format!("DUR-OVERLAY-1\nhelpers.dur\t{}\n", source.len()).into_bytes();
        frame.extend_from_slice(source.as_bytes());
        assert_eq!(durc::next::check_project_overlays_json(&entry, frame.as_slice()), direct);
        assert_eq!(session.check_project_overlays_json(&entry, frame.as_slice()).0, direct);
        assert_eq!(session.check_project_overlays_json(&entry, frame.as_slice()).0, direct);
    }
    assert!(durc::next::check_json_file(&entry).1);
    fs::remove_dir_all(dir).unwrap();
}
