use std::{
    path::Path,
    process::{Command, Output},
};

fn cli(path: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-json")
        .arg(path)
        .output()
        .expect("run dur-next")
}

#[test]
fn cli_reports_valid_example_on_stdout() {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/main.dur");
    let out = cli(&path);
    assert_eq!(out.status.code(), Some(0), "{:?}", out);
    assert!(out.stderr.is_empty(), "{:?}", out);
    assert_eq!(out.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
}

#[test]
fn cli_reports_missing_file_as_one_machine_readable_error() {
    let name = "not-a-DUR-source-check-json-fixture.dur";
    let out = cli(&Path::new(env!("CARGO_MANIFEST_DIR")).join(name));
    assert_eq!(out.status.code(), Some(1), "{:?}", out);
    assert!(out.stderr.is_empty(), "{:?}", out);
    let doc = std::str::from_utf8(&out.stdout).expect("UTF-8 JSON");
    assert!(
        doc.starts_with(r#"{"ok":false,"diagnostic":{"severity":"error","message":""#),
        "{doc}"
    );
    assert!(doc.contains(name), "{doc}");
    assert!(doc.ends_with("\"}}\n"), "{doc}");
    assert_eq!(doc.lines().count(), 1);
}

// POSIX paths may contain these characters; Windows filenames cannot.
#[cfg(unix)]
#[test]
fn cli_escapes_arbitrary_filename_in_diagnostic_message() {
    let name = "absent\"Код\\🦀\n.dur";
    let out = cli(&Path::new(env!("CARGO_MANIFEST_DIR")).join(name));
    assert_eq!(out.status.code(), Some(1), "{:?}", out);
    assert!(out.stderr.is_empty(), "{:?}", out);
    let doc = std::str::from_utf8(&out.stdout).expect("UTF-8 JSON");
    assert!(doc.contains(r#"absent\"Код\\🦀\n.dur"#), "{doc}");
    assert_eq!(doc.lines().count(), 1);
}

struct Fixture(std::path::PathBuf);

impl Fixture {
    fn new() -> Self {
        use std::{
            env, fs, process,
            sync::atomic::{AtomicU64, Ordering},
        };
        static NONCE: AtomicU64 = AtomicU64::new(0);
        loop {
            let path = env::temp_dir().join(format!(
                "dur-json214-{}-{}",
                process::id(),
                NONCE.fetch_add(1, Ordering::Relaxed)
            ));
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(e) => panic!("cannot create test directory: {e}"),
            }
        }
    }

    fn put(&self, name: &str, source: &str) -> std::path::PathBuf {
        let path = self.0.join(name);
        std::fs::write(&path, source).unwrap();
        path
    }

    fn check_package(&self) -> Output {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(["package", "check-json"])
            .arg(&self.0)
            .output()
            .expect("run dur-next")
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn rejected(out: Output, stage: &str, code: &str, message_hint: &str) {
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stderr.is_empty(), "{out:?}");
    let doc = std::str::from_utf8(&out.stdout).expect("UTF-8 JSON");
    assert_eq!(doc.lines().count(), 1, "{doc}");
    assert!(
        doc.starts_with(r#"{"ok":false,"diagnostic":{"severity":"error","message":"#)
            && doc.contains(&format!(",\"stage\":\"{stage}\",\"code\":\"{code}\""))
            && doc.ends_with("}}\n"),
        "{doc}",
    );
    assert!(doc.contains(message_hint), "{doc}");
}

#[test]
fn distinguishes_source_loading_and_type_checking_failures() {
    let dir = Fixture::new();
    let main = dir.put("main.dur", "import missing; int main() { return 0; }");
    rejected(cli(&main), "load", "DUR-E-LOAD", "missing.dur");
    dir.put("missing.dur", "module missing; int helper() { return @; }");
    rejected(cli(&main), "load", "DUR-E-LOAD", "missing.dur: byte");
    dir.put("main.dur", "int main() { return true; }");
    rejected(cli(&main), "type", "DUR-E-TYPE", "return");
}

#[test]
fn package_reports_real_failing_stage_after_validating_entry() {
    let dir = Fixture::new();
    rejected(
        dir.check_package(),
        "project",
        "DUR-E-PROJECT",
        "dur.project",
    );
    dir.put(
        "dur.project",
        "name = p\nversion = invalid\nentry = main.dur\n",
    );
    rejected(dir.check_package(), "project", "DUR-E-PROJECT", "version");
    dir.put(
        "dur.project",
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    );
    rejected(dir.check_package(), "project", "DUR-E-PROJECT", "entry:");
    let main = dir.put("main.dur", "import missing; int main() { return 0; }");
    rejected(dir.check_package(), "load", "DUR-E-LOAD", "missing.dur");
    dir.put("main.dur", "int main() { return true; }");
    let single = cli(&main);
    let package = dir.check_package();
    assert_eq!(single.stdout, package.stdout);
    rejected(package, "type", "DUR-E-TYPE", "return");
    dir.put("main.dur", "int main() { return 0; }");
    let ok = dir.check_package();
    assert_eq!(ok.status.code(), Some(0), "{ok:?}");
    assert!(ok.stderr.is_empty(), "{ok:?}");
    assert_eq!(ok.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");
}

#[test]
fn ownership_is_classified_after_a_well_typed_program() {
    let dir = Fixture::new();
    let main = dir.put(
        "main.dur",
        r#"
int main() {
    own Bytes owner = own_bytes(bytes_from_hex("2a"));
    own Bytes other = move owner;
    ref Bytes late = ref owner;
    return bytes_get(borrow_bytes(late), 0);
}
"#,
    );
    dir.put(
        "dur.project",
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    );
    let single = cli(&main);
    let package = dir.check_package();
    assert_eq!(single.stdout, package.stdout);
    rejected(package, "ownership", "DUR-E-OWNERSHIP", "owner");
}

fn exact_range(source: &str, needle: &str, file: &str) -> String {
    let (start, _) = source
        .match_indices(needle)
        .next()
        .expect("expected marked source");
    format!(
        r#"{{"file":"{file}","start":{start},"end":{}}}"#,
        start + needle.len()
    )
}

fn check_without_tools(dir: &Fixture, verb: &str, path: &Path) -> Output {
    Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg(verb)
        .arg(path)
        .env("PATH", &dir.0)
        .output()
        .unwrap()
}

#[test]
fn nested_conflict_ranges_locate_exact_access_and_live_loan_without_host_tools() {
    let dir = Fixture::new();
    const DECL: &str = "struct Root { Inner child; } struct Inner { int count; int other; } mut ref int relay(mut ref int x) from x { return x; }";
    const INIT: &str = "Root{child:Inner{count:17,other:25}}";
    for (body, primary, related) in [
        ("mut ref int hold = mut ref  r.child.count; int other = (r).child.count; return *hold+other;", "(r).child.count", "mut ref  r.child.count"),
        ("mut ref int hold = relay(mut ref  r.child.count); Inner copy=(r).child; return *hold+copy.count;", "(r).child", "mut ref  r.child.count"),
        ("mut ref int hold = mut ref  r.child.count; Root copy=(r); return *hold+copy.child.count;", "r);", "mut ref  r.child.count"),
        ("ref int hold = ref r.child.count; r=Root{child:Inner{count:0,other:0}}; return *hold;", "r=Root", "ref r.child.count"),
        ("ref int hold = ref  r.child.count; mut ref int bad = mut ref r.child.count; return *hold + *bad;", "mut ref r.child.count", "ref  r.child.count"),
        ("mut ref int hold = mut ref r.child.count; ref int alias = ref hold; *hold=5; return *alias;", "*hold=5", "ref hold"),
    ] {
        let source=format!("/* 🦀 UTF-8 */\r\n{DECL}\r\nint main(){{ mut Root r={INIT}; /* 🦀 */ {body} }}");
        let entry=dir.put("main.dur",&source);
        let out=check_without_tools(&dir,"check-json",&entry);
        let doc=std::str::from_utf8(&out.stdout).unwrap();
        assert_eq!(out.status.code(),Some(1),"{doc}");
        assert_eq!(doc.lines().count(),1,"{doc}");
        assert!(doc.contains(r#""stage":"ownership","code":"DUR-E-OWNERSHIP""#) && doc.contains("DUR-O002"),"{doc}");
        let mut start=source.rfind(primary).unwrap();
        let wanted = match primary {
            "r);" => { /* select only the identifier even when grouped */ "r" }
            "r=Root" => "r",
            "*hold=5" => "*hold",
            _ => primary,
        };
        start += primary.find(wanted).unwrap();
        let end=start+wanted.len();
        assert!(doc.contains(&format!(r#""primary":{{"file":"main.dur","start":{start},"end":{end}}}"#)), "{body}: {doc}");
        assert!(doc.contains(&format!(r#""related":{}"#,exact_range(&source,related,"main.dur"))),"{body}: {doc}");
        let text=check_without_tools(&dir,"check",&entry);
        let msg=String::from_utf8_lossy(&text.stderr);
        assert!(msg.contains(&format!("main.dur:{start}..{end}: conflicting access")) && msg.contains("live loan"),"{msg}");
    }
}

#[test]
fn imported_method_ranges_keep_original_relative_file_and_offsets() {
    let dir = Fixture::new();
    std::fs::create_dir(dir.0.join("lib")).unwrap();
    let library = concat!(
        "/* 🦀 заголовок */\r\nmodule lib.ranks;\r\n",
        "pub trait Rank { static int rank(Self n) { ",
        "mut int value = 40; mut ref int hold = mut ref value; ",
        "return value + *hold; }}\r\n",
        "impl Rank for int {}\r\n",
    );
    dir.put("lib/ranks.dur", library);
    let entry = dir.put(
        "main.dur",
        "module app scoped; import lib.ranks; int main(){return lib.ranks.Rank::int::rank(2);}",
    );
    let out = check_without_tools(&dir, "check-json", &entry);
    let doc = std::str::from_utf8(&out.stdout).unwrap();
    assert_eq!(out.status.code(), Some(1), "{doc}");
    assert!(doc.contains("DUR-O002"), "{doc}");
    let start = library.find("return value").unwrap() + "return ".len();
    assert!(
        doc.contains(&format!(
            r#""primary":{{"file":"lib/ranks.dur","start":{start},"end":{}}}"#,
            start + "value".len()
        )),
        "{doc}"
    );
    assert!(
        doc.contains(&format!(
            r#""related":{}"#,
            exact_range(library, "mut ref value", "lib/ranks.dur")
        )),
        "{doc}"
    );
}

#[test]
fn location_metadata_preserves_package_parity_for_syntax_and_ownership() {
    let dir = Fixture::new();
    dir.put(
        "dur.project",
        "name = p\nversion = 1.0.0\nentry = main.dur\n",
    );
    let source = "int main(){mut int n=42; mutable_dummy_missing;}";
    let entry = dir.put("main.dur", source);
    let syntax = check_without_tools(&dir, "check-json", &entry);
    let doc = String::from_utf8_lossy(&syntax.stdout);
    assert_eq!(syntax.status.code(), Some(1), "{doc}");
    let mark = source.rfind(';').unwrap();
    assert!(
        doc.contains(&format!(
            r#""primary":{{"file":"main.dur","start":{mark},"end":{}}}"#,
            mark + 1
        )) && !doc.contains("\"related\""),
        "{doc}"
    );
    assert_eq!(syntax.stdout, dir.check_package().stdout);
    let source = "int main(){mut int n=42; mut ref int p=mut ref n; return n+*p;}";
    let entry = dir.put("main.dur", source);
    let single = check_without_tools(&dir, "check-json", &entry);
    let package = dir.check_package();
    assert_eq!(single.stdout, package.stdout);
    assert!(String::from_utf8_lossy(&package.stdout).contains("\"primary\""));
}

#[test]
fn ascii_identifier_spelling_and_binding_restrictions_are_distinct() {
    let dir = Fixture::new();
    let main = dir.put(
        "main.dur",
        "int main(){ int _a0=20; int Az09=22; int az09=1; return _a0+Az09-az09; }",
    );
    let accepted = cli(&main);
    assert_eq!(accepted.status.code(), Some(0), "{accepted:?}");
    assert_eq!(accepted.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");

    for (name, reason) in [
        ("1abc", "numeric suffixes are not supported"),
        ("я", "unsupported character"),
        ("aé", "unsupported character"),
        ("while", "reserved word 'while' is not an identifier"),
    ] {
        dir.put("main.dur", &format!("int main(){{ int {name}=1; return 0; }}"));
        rejected(cli(&main), "load", "DUR-E-LOAD", reason);
    }
}

#[test]
fn quoted_literals_distinguish_delimiters_and_scalar_escape_boundaries() {
    let dir = Fixture::new();
    let main = dir.put(
        "main.dur",
        r#"int main(){ string s="'\n\r\t\0\\\"\u{0}\u{10fFfF}"; char q='\''; char d='\"'; char x='\u{000041}'; return char_code_point(x); }"#,
    );
    let accepted = cli(&main);
    assert_eq!(accepted.status.code(), Some(0), "{accepted:?}");
    assert_eq!(accepted.stdout, b"{\"ok\":true,\"diagnostic\":null}\n");

    for (binding, why) in [
        (r#"string s="\'""#, "unsupported string escape"),
        (r#"char c='\x'"#, "unsupported character escape"),
        (r#"char c='\u{D800}'"#, "Unicode escape is not a scalar value"),
        (r#"string s="\u{110000}""#, "Unicode escape is not a scalar value"),
        (r#"char c='\u{0000041}'"#, "Unicode escape has more than six hex digits"),
        (r#"char c='ab'"#, "expected closing quote after one Unicode scalar"),
    ] {
        dir.put("main.dur", &format!("int main(){{ {binding}; return 0; }}"));
        rejected(cli(&main), "load", "DUR-E-LOAD", why);
    }
}
