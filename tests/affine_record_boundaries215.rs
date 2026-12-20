#![forbid(unsafe_code)]

use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static NEXT: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "dur-affine-record-fn-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn put(&self, name: &str, source: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, source).unwrap();
        path
    }

    fn check(&self, entry: &Path) -> Output {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-json")
            .arg(entry)
            .env("PATH", &self.0)
            .output()
            .unwrap()
    }

    fn build(&self, entry: &Path, profile: &str, tools: bool) -> (PathBuf, Output) {
        let binary = self.0.join(format!(
            "compiled-{profile}{}",
            std::env::consts::EXE_SUFFIX
        ));
        let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cli.arg("build")
            .arg("--profile")
            .arg(profile)
            .arg(entry)
            .arg(&binary);
        if !tools {
            cli.env("PATH", &self.0);
        }
        let output = cli.output().unwrap();
        (binary, output)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const API: &str = r#"
struct Piece { own Bytes b; int marker; }
struct Packet { Piece left; Piece right; }
int byte_value(ref Bytes b){return bytes_get(borrow_bytes(b),0);}
int read_piece(Piece p){return byte_value(ref p.b)+p.marker;}
int read_packet(Packet p){return read_piece(move p.left)+read_piece(move p.right);}
int borrow_a_then_move(ref Bytes x, Packet p){return byte_value(x)+read_packet(move p);}
int move_then_borrow(Packet p, ref Bytes x){return byte_value(x)+read_packet(move p);}
Packet make(){return Packet{left: Piece{b:own_bytes(bytes_from_hex("15")),marker:0},
                            right:Piece{b:own_bytes(bytes_from_hex("15")),marker:0}};}
"#;

#[test]
fn scoped_native_record_calls_subtree_restore_and_fresh_call_result_locals() {
    let dir = Fixture::new();
    dir.put(
        "wire.dur",
        r#"
          module wire;
          pub struct Cell { own Bytes b; int mark; }
          pub struct Packet { Cell body; Cell tail; }
          pub Cell cell(string hex) {return Cell{b:own_bytes(bytes_from_hex(hex)),mark:0};}
          pub Packet make(){return Packet{body: cell("15"), tail: cell("15")};}
          pub Cell unpack(Packet bundle){return move bundle.body;}
          pub int read_cell(Cell value){return bytes_get(borrow_bytes(ref value.b),0)+value.mark;}
          pub int read_packet(Packet p){return read_cell(move p.body)+read_cell(move p.tail);}
          pub Packet revise(Packet input){
              mut Packet p=move input;
              ref int tail=ref p.tail.mark;
              Cell moved=move p.body;
              int n=read_cell(move moved)+*tail;
              p.body=Cell{b:own_bytes(bytes_from_hex("00")),mark:n};
              return move p;
          }
        "#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
          module app scoped; import wire;
          int main(){
              mut int observed=0;
              mut int i=0;
              while(i<2){
                  wire.Packet item=wire.make();
                  wire.Cell part=move item.body;
                  observed+=wire.read_cell(move part);
                  i+=1;
              }
              if(observed!=42){return 1;}
              mut wire.Packet p=wire.make();
              p=wire.revise(move p);
              if(wire.read_cell(wire.unpack(wire.make()))!=21){return 2;}
              if(wire.read_cell(wire.Cell{b:own_bytes(bytes_from_hex("15")),mark:0})!=21){return 3;}
              return wire.read_packet(move p);
          }
        "#,
    );
    let checked = dir.check(&entry);
    assert!(checked.status.success(), "{checked:?}");
    let portable = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("check-deterministic")
        .arg(&entry)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert_eq!(portable.status.code(), Some(1), "{portable:?}");
    for profile in ["debug", "speed"] {
        let (binary, built) = dir.build(&entry, profile, true);
        assert!(built.status.success(), "{built:?}");
        let ran = Command::new(binary).output().unwrap();
        assert!(ran.status.success(), "{ran:?}");
        assert_eq!(ran.stdout, b"42\n");
    }
}

#[test]
fn tools_free_loan_lifetime_and_subtree_rejections_and_build_fail_closed() {
    let dir = Fixture::new();
    let init = "mut Packet p=make();";
    for (extra, body, expected) in [
        ("", "return read_packet(p);", "requires an explicit move"),
        (
            "Packet invalid(Packet q){return q;}",
            "return 0;",
            "requires an explicit move",
        ),
        (
            "",
            "return borrow_a_then_move(ref p.left.b,move p);",
            "DUR-O002",
        ),
        (
            "",
            "return move_then_borrow(move p,ref p.left.b);",
            "DUR-O001",
        ),
        (
            "",
            "own Bytes x=move p.left.b;return read_packet(move p);",
            "DUR-O001",
        ),
        (
            "",
            "Piece x=move p.left;p.left.b=own_bytes(bytes_from_hex(\"00\"));return 0;",
            "DUR-O001",
        ),
        (
            "",
            "ref Bytes x=ref p.left.b;Piece y=move p.left;return byte_value(x);",
            "DUR-O002",
        ),
        (
            "",
            "ref Bytes x=ref p.left.b;p=make();return byte_value(x);",
            "DUR-O002",
        ),
        (
            "",
            "if(true){Piece x=move p.left;}return read_packet(move p);",
            "DUR-O001",
        ),
        (
            "",
            "own Bytes x=move p.left.b;Piece y=move p.left;return 0;",
            "DUR-O001",
        ),
        (
            "",
            "Piece x=move p.left;Piece y=move p.left;return 0;",
            "DUR-O001",
        ),
        (
            "ref Bytes invalid(Packet q) from q {return ref q.left.b;}",
            "return 0;",
            "must name a borrowed Bytes parameter",
        ),
        (
            "ref Bytes invalid(ref Bytes source,Packet q) from source {return ref q.left.b;}",
            "return 0;",
            "DUR-O005",
        ),
        (
            "T identity<T>(T x){return x;}",
            "Packet q=identity(move p);return 0;",
            "generic argument T must be",
        ),
        (
            "",
            "Option<Packet[2]> o=Option<Packet[2]>::None;return 0;",
            "invalid Option/Result payload",
        ),
        (
            "",
            "return byte_value(ref p);",
            "record loan Packet requires",
        ),
    ] {
        let entry = dir.put(
            "main.dur",
            &format!("{API}\n{extra}\nint main(){{{init}{body}}}"),
        );
        let checked = dir.check(&entry);
        let doc = String::from_utf8_lossy(&checked.stdout);
        assert!(
            checked.status.code() == Some(1) && doc.contains(expected),
            "{body}: {doc}"
        );
        if expected == "DUR-O002" {
            assert!(
                doc.contains(r#""primary":"#) && doc.contains(r#""related":"#),
                "{doc}"
            );
        }
    }
    let entry = dir.put(
        "main.dur",
        &format!(
            "{API}\nint main(){{{init} own Bytes x=move p.left.b;return read_packet(move p);}}"
        ),
    );
    let (binary, built) = dir.build(&entry, "debug", false);
    assert_eq!(built.status.code(), Some(1), "{built:?}");
    assert!(
        String::from_utf8_lossy(&built.stderr).contains("DUR-O001"),
        "{built:?}"
    );
    assert!(!binary.exists());
}

#[test]
fn compiler_tracks_field_repair_of_callee_parameter_before_whole_transfer() {
    let src = format!(
        r#"{API}
        Packet finish(Packet input) {{
            mut Packet p=move input;
            Piece old=move p.left;
            p.left=Piece{{b:move old.b,marker:old.marker}};
            return move p;
        }}
        int main(){{return read_packet(finish(make()));}}"#
    );
    assert!(durc::next::check(&src).is_ok());
    let generated = durc::next::emit_rust(&src).unwrap();
    assert!(!generated.contains("#[derive(Clone, Copy)]\nstruct dur_ty_5069656365"));
    assert!(!generated.contains("#[derive(Clone, Copy)]\nstruct dur_ty_5061636b6574"));
}

const TYPED_PACKET: &str = r#"
struct Packet<T>{ T tag; own Bytes a; own Bytes b; }
struct Outer{ Packet<int> item; }
Packet<int> make_packet(){
    return Packet<int>{tag:2,a:own_bytes(bytes_from_hex("0a")),b:own_bytes(bytes_from_hex("09"))};
}
int read_byte(ref Bytes p){return bytes_get(borrow_bytes(p),0);}
int total(Packet<int> p){return p.tag+read_byte(ref p.a)+read_byte(ref p.b);}
"#;

#[test]
fn concrete_packet_partial_moves_repair_each_branch() {
    let dir = Fixture::new();
    let entry = dir.put(
        "main.dur",
        &format!(
            r#"{TYPED_PACKET}
        int branch(bool left){{
            mut Outer o=Outer{{item:make_packet()}};
            if(left){{
                ref Bytes sibling=ref o.item.b;
                own Bytes saved=move o.item.a;
                if(read_byte(sibling)!=9){{return -1;}}
                o.item.a=move saved;
            }}else{{
                own Bytes saved=move o.item.b;
                if(read_byte(ref o.item.a)!=10){{return -2;}}
                o.item.b=move saved;
            }}
            return total(move o.item);
        }}
        int main(){{return branch(true)+branch(false);}}"#
        ),
    );
    let checked = dir.check(&entry);
    assert!(checked.status.success(), "{checked:?}");
    let (binary, build) = dir.build(&entry, "debug", true);
    assert!(build.status.success(), "{build:?}");
    for out in [
        Command::new(binary).output().unwrap(),
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("run")
            .arg(entry)
            .output()
            .unwrap(),
    ] {
        assert!(out.status.success(), "{out:?}");
        assert_eq!(out.stdout, b"42\n");
    }
}

#[test]
fn concrete_packet_rejects_partial_transfers_and_overlapping_loans() {
    let dir = Fixture::new();
    for (body, expected) in [
        (
            "own Bytes x=move p.a; return read_byte(ref p.a);",
            "DUR-O001",
        ),
        (
            "if(p.tag==2){own Bytes x=move p.a;}else{p.a=move p.a;} return total(move p);",
            "DUR-O001",
        ),
        (
            "ref Bytes loan=ref p.b; own Bytes x=move p.b; return read_byte(loan);",
            "DUR-O002",
        ),
        (
            "own Bytes x=move p.a; p.b=move x; return total(move p);",
            "DUR-O001",
        ),
        (
            "Packet<int> q=p; return total(move q);",
            "requires an explicit move",
        ),
        ("Packet<bool> q=move p; return 0;", "type mismatch"),
        ("ref Packet<int> q=ref p; return 0;", "record loan"),
    ] {
        let entry = dir.put(
            "main.dur",
            &format!("{TYPED_PACKET} int main(){{mut Packet<int> p=make_packet();{body}}}"),
        );
        let checked = dir.check(&entry);
        assert_eq!(checked.status.code(), Some(1), "{body}: {checked:?}");
        assert!(
            String::from_utf8_lossy(&checked.stdout).contains(expected),
            "{body}: {checked:?}"
        );
        let (binary, build) = dir.build(&entry, "debug", false);
        assert_eq!(build.status.code(), Some(1), "{body}: {build:?}");
        assert!(
            String::from_utf8_lossy(&build.stderr).contains(expected),
            "{body}: {build:?}"
        );
        assert!(!binary.exists());
    }
    let entry = dir.put(
        "main.dur",
        "struct P<T>{T tag; Option<own Bytes> data;} int main(){return 0;}",
    );
    let checked = dir.check(&entry);
    assert_eq!(checked.status.code(), Some(1));
    assert!(
        String::from_utf8_lossy(&checked.stdout)
            .contains("generic record field P.data requires a bounded Copy shape"),
        "{checked:?}"
    );
}

#[test]
fn explicit_drop_uses_ownership_flow_and_keeps_immutable_snapshots() {
    let dir = Fixture::new();
    let entry = dir.put("drop.dur", include_str!("../examples/explicit_drop.dur"));
    let checked = dir.check(&entry);
    assert!(checked.status.success(), "{checked:?}");
    let (binary, built) = dir.build(&entry, "speed", true);
    assert!(built.status.success(), "{built:?}");
    let observed = Command::new(binary).output().unwrap();
    assert!(observed.status.success(), "{observed:?}");
    assert_eq!(observed.stdout, b"42\n");

    for (program, expected) in [
        ("int main(){drop(42);return 0;}", "drop requires an affine owned value"),
        ("int main(){own Bytes x=own_bytes(bytes_from_hex(\"2a\"));drop(x);return 0;}", "requires move or an explicit borrow"),
        ("int main(){own Bytes x=own_bytes(bytes_from_hex(\"2a\"));drop(move x);drop(move x);return 0;}", "DUR-E-OWNERSHIP"),
        ("int main(){own Bytes x=own_bytes(bytes_from_hex(\"2a\"));ref Bytes r=ref x;drop(move x);return bytes_get(borrow_bytes(r),0);}", "DUR-E-OWNERSHIP"),
    ] {
        let path = dir.put("bad-drop.dur", program);
        let report = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-json").arg(path).env("PATH", &dir.0).output().unwrap();
        assert_eq!(report.status.code(), Some(1), "{report:?}");
        assert!(String::from_utf8_lossy(&report.stdout).contains(expected), "{program}: {report:?}");
    }
}

#[test]
fn generated_owner_values_drop_once_on_moves_and_normal_scope_exits() {
    let dir = Fixture::new();
    let source = dir.put("drops.dur", include_str!("../examples/explicit_drop.dur"));
    let exported = dir.0.join("observer");
    let export = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("export-rust")
        .arg(source)
        .arg(&exported)
        .output()
        .unwrap();
    assert!(export.status.success(), "{export:?}");
    let path = exported.join("src/main.rs");
    // Preserve the exact constructor check even for an external CRLF checkout.
    let original = fs::read_to_string(&path).unwrap().replace("\r\n", "\n");
    let owner = "pub struct OwnBytes(Bytes);";
    assert_eq!(original.matches(owner).count(), 1);
    // Only the separately exported test program receives this observation.
    // The production runtime keeps no instrumentation or observable drops.
    let instrumented = original.replace(owner, r#"
pub struct OwnBytes(Bytes);
static MADE: core::sync::atomic::AtomicUsize = core::sync::atomic::AtomicUsize::new(0);
static DROPPED: core::sync::atomic::AtomicUsize = core::sync::atomic::AtomicUsize::new(0);
impl Drop for OwnBytes {
    fn drop(&mut self) { DROPPED.fetch_add(1, core::sync::atomic::Ordering::SeqCst); }
}
pub fn probe_counts() -> (usize,usize) {
    (MADE.load(core::sync::atomic::Ordering::SeqCst), DROPPED.load(core::sync::atomic::Ordering::SeqCst))
}
"#);
    let ctor = "    OwnBytes(value)\n}";
    assert_eq!(instrumented.matches(ctor).count(), 1);
    let instrumented = instrumented.replace(
        ctor,
        "    MADE.fetch_add(1, core::sync::atomic::Ordering::SeqCst);\n    OwnBytes(value)\n}",
    );
    let main = "fn main() { println!(\"{}\", dur_fn_6d61696e()); }";
    assert_eq!(instrumented.matches(main).count(), 1);
    fs::write(
        path,
        instrumented.replace(
            main,
            r#"fn main() {
        let actual=dur_fn_6d61696e();
        assert_eq!(dur_host::ownership::probe_counts(), (6,6));
        println!("{}",actual);
    }"#,
        ),
    )
    .unwrap();
    let execution = Command::new("cargo")
        .current_dir(exported)
        .args(["run", "--quiet", "--locked", "--offline"])
        .env_remove("CARGO_TARGET_DIR")
        .env_remove("CARGO_BUILD_TARGET")
        .env_remove("RUSTFLAGS")
        .env_remove("CARGO_ENCODED_RUSTFLAGS")
        .output()
        .unwrap();
    assert!(execution.status.success(), "{execution:?}");
    assert_eq!(execution.stdout, b"42\n");
}
