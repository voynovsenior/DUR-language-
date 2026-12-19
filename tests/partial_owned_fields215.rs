use std::{
    env, fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicUsize, Ordering},
};

static NEXT: AtomicUsize = AtomicUsize::new(0);
const EXAMPLE: &str = include_str!("../examples/partial-owned-fields215.dur");
const PRE: &str = r#"
struct Packet { own Bytes left; own Bytes right; int tag; }
int read(ref Bytes value){return bytes_get(borrow_bytes(value),0);}
int take(own Bytes value){return read(ref value);}
ref Bytes relay(ref Bytes p) from p { return p; }
"#;
const INITIAL: &str = r#"mut Packet p=Packet{left:own_bytes(bytes_from_hex("15")),right:own_bytes(bytes_from_hex("15")),tag:0};"#;
const NEW: &str = r#"own_bytes(bytes_from_hex("2a"))"#;

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-215-partial-move-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn put(&self, source: &str) -> PathBuf {
        let path = self.0.join("main.dur");
        fs::write(&path, source).unwrap();
        path
    }
    fn without_tools(&self, command: &str, path: &Path) -> Output {
        cli(command, path).env("PATH", &self.0).output().unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn cli(command: &str, path: &Path) -> Command {
    let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    cli.arg(command).arg(path);
    cli
}

#[test]
fn sibling_loans_survive_moves_and_reinitialization_and_native_runs() {
    let dir = Fixture::new();
    let (main_declarations, example_body) = EXAMPLE.split_once("int main()").unwrap();
    const PACKET: &str = r#"mut Packet p=Packet{head:own_bytes(bytes_from_hex("15")),tail:own_bytes(bytes_from_hex("15")),tag:0};"#;
    let other=[
        format!("int loop_move(){{mut int i=0; mut int total=0; while(i<2){{i+=1; {PACKET} total+=consume(move p.head);}} return total;}}"),
        format!("int flow(bool use_left){{{PACKET} if(use_left){{int n=consume(move p.head); p.head={NEW};}}else{{p.head={NEW};}} return read(ref p.head);}}"),
        format!("int right_move(){{{PACKET} ref Bytes hold=relay(ref p.head); p.tail=move p.tail; int n=consume(move p.tail); return n+read(hold);}}"),
        format!(r#"int mutable_sibling(){{{PACKET} mut ref Bytes hold=mut ref p.tail; int n=consume(move p.head); int old=replace_bytes(hold,bytes_from_hex("15")); return n+read(ref p.tail);}}"#),
    ];
    let source=format!("{main_declarations} int example(){example_body} ref Bytes relay(ref Bytes p) from p {{return p;}} {} int main(){{if(example()!=42){{return 1;}} if(loop_move()!=42){{return 2;}} if(flow(true)!=42||flow(false)!=42){{return 3;}} if(right_move()!=42){{return 4;}} if(mutable_sibling()!=42){{return 5;}} return 42;}}",other.join("\n"));
    let path = dir.put(&source);
    let checked = dir.without_tools("check-json", &path);
    assert!(checked.status.success(), "{source}: {checked:?}");
    let run = cli("run", &path).output().unwrap();
    assert!(
        run.status.success(),
        "{}",
        String::from_utf8_lossy(&run.stderr)
    );
    assert_eq!(run.stdout, b"42\n");
    let emitted = durc::next::emit_rust(EXAMPLE).unwrap();
    assert!(
        !emitted.contains("#[derive(Clone, Copy)]\nstruct"),
        "{emitted}"
    );
}

#[test]
fn refuses_missing_path_initialization_and_aliasing_without_rust() {
    let dir = Fixture::new();
    for (body, reason) in [
        ("int n=take(move p.left); return take(move p.left);".into(),"DUR-O001"),
        ("int n=take(move p.left); return read(ref p.left);".into(),"DUR-O001"),
        ("if(true){int n=take(move p.left);} return read(ref p.left);".into(),"DUR-O001"),
        (format!("if(true){{int n=take(move p.left); if(p.tag==0){{p.left={NEW};}}}} return read(ref p.left);"),"DUR-O001"),
        (format!("int n=take(move p.left); p.right={NEW}; return read(ref p.left);"),"DUR-O001"),
        ("int n=take(move p.left); p.left=move p.left; return 0;".into(),"DUR-O001"),
        ("while(true){int n=take(move p.left); continue;} return 0;".into(),"DUR-O001"),
        ("ref Bytes r=relay(ref p.left); int n=take(move p.left); return read(r);".into(),"DUR-O002"),
        (format!("ref Bytes r=ref p.left; p.left={NEW}; return read(r);"),"DUR-O002"),
    ] {
        let path=dir.put(&format!("{PRE} int main(){{{INITIAL}{body}}}"));
        let checked=dir.without_tools("check-json",&path);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(reason) && doc.contains("p.left"),"{body}: {doc}");
        if reason == "DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#),"{doc}");
        }
    }
}

#[test]
fn rejects_implicit_affine_values_and_non_owned_destinations() {
    let dir = Fixture::new();
    for (add, body, reason) in [
        ("", "Packet copy=p; return 0;", "local record initializer"),
        ("", "return read(ref (p));", "expected identifier"),
        ("", "own Bytes copy=p.left; return 0;", "move or an explicit borrow"),
        ("", "int tag=move p.tag; return tag;", "move field"),
        ("", "p.tag=1; return 0;", "field assignment target"),
        ("", "p=Packet{left:move p.left,right:move p.right,tag:1}; return 0;", "cannot assign a record"),
        ("", "return take(move p.left.deep);", "requires a structure"),
        ("int bad(Packet p){return p.tag;}", "return 0;", "cannot accept a whole record"),
        ("Packet bad(){return Packet{left:own_bytes(bytes_from_hex(\"00\")),right:own_bytes(bytes_from_hex(\"00\")),tag:0};}", "return 0;", "cannot return a whole record"),
    ] {
        let path=dir.put(&format!("{PRE}{add} int main(){{{INITIAL}{body}}}"));
        let checked=dir.without_tools("check-json",&path);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(reason),"{body}: {doc}");
    }
    let path = dir.put(&format!(
        "{PRE} int main(){{ {} p.left={NEW}; return 0;}}",
        INITIAL.trim_start_matches("mut ")
    ));
    let out = dir.without_tools("check", &path);
    assert!(
        String::from_utf8_lossy(&out.stderr).contains("field assignment requires a mutable record"),
        "{out:?}"
    );
}

#[test]
fn whole_local_transfers_native_and_control_flow() {
    // Bindings are recreated on loop re-entry. Partial moves plus a complete
    // repair allow a whole transfer; an ended loan is not a permanent ban.
    let dir = Fixture::new();
    let source = format!(
        r#"{PRE}
        int calc(bool a){{
            mut int i=0;
            mut int sum=0;
            while(i<2){{
                {INITIAL}
                if(a){{own Bytes saved=move p.left; p.left=move saved;}}
                ref Bytes last=ref p.right;
                int first=read(last);
                Packet q=move p;
                {{Packet r=move q; sum+=take(move r.left)+first;}}
                i+=1;
            }}
            return sum;
        }}
        int main(){{return calc(true)+calc(false);}}"#
    );
    let path = dir.put(&source);
    let checked = dir.without_tools("check-json", &path);
    assert!(checked.status.success(), "{checked:?}");
    let out = cli("run", &path).output().unwrap();
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"168\n");
}

#[test]
fn whole_local_transfers_reject_every_moved_or_borrowed_path_without_backend() {
    let dir = Fixture::new();
    for (body, reason) in [
        ("Packet q=move p; Packet z=move p; return 0;", "DUR-O001"),
        ("Packet q=move p; return p.tag;", "DUR-O001"),
        ("Packet q=move p; return read(ref p.right);", "DUR-O001"),
        ("Packet q=move p; return take(move p.right);", "DUR-O001"),
        (
            "Packet q=move p; p.right=own_bytes(bytes_from_hex(\"00\")); return 0;",
            "DUR-O001",
        ),
        (
            "int n=take(move p.left); Packet q=move p; return 0;",
            "DUR-O001",
        ),
        (
            "if (true){int n=take(move p.right);} Packet q=move p; return 0;",
            "DUR-O001",
        ),
        ("if (true){Packet q=move p;} return p.tag;", "DUR-O001"),
        (
            "ref Bytes r=ref p.right; Packet q=move p; return read(r);",
            "DUR-O002",
        ),
        (
            "mut ref int r=mut ref p.tag; Packet q=move p; return *r;",
            "DUR-O002",
        ),
        ("Packet q=p; return 0;", "local record initializer"),
        ("int a=1; Packet q=move a; return 0;", "initializer q"),
    ] {
        let path = dir.put(&format!("{PRE} int main(){{{INITIAL}{body}}}"));
        let checked = dir.without_tools("check-json", &path);
        let doc = String::from_utf8_lossy(&checked.stdout);
        assert!(
            checked.status.code() == Some(1) && doc.contains(reason),
            "{body}: {doc}"
        );
        if reason == "DUR-O002" {
            assert!(
                doc.contains(r#""primary":"#) && doc.contains(r#""related":"#),
                "{doc}"
            );
        }
    }
}

#[test]
fn joins_require_each_field_on_every_continuing_path() {
    // Independent finite state model: bits 0/1 indicate moved left/right.
    // 4 × 4 incoming-mask pairs; 4 post-join repair masks.
    fn consume(mask: u8) -> String {
        [(1, "left"), (2, "right")]
            .into_iter()
            .filter(|(bit, _)| mask & bit != 0)
            .map(|(_, f)| format!("own Bytes prev_{f}=move p.{f};"))
            .collect()
    }
    fn repair(mask: u8) -> String {
        [(1, "left"), (2, "right")]
            .into_iter()
            .filter(|(bit, _)| mask & bit != 0)
            .map(|(_, f)| format!("p.{f}={NEW};"))
            .collect()
    }
    for a in 0..4 {
        for b in 0..4 {
            for fix in 0..4 {
                let src=format!("{PRE} int f(bool cond){{{INITIAL} if(cond){{{}}}else{{{}}} {} Packet final_packet=move p; return final_packet.tag;}} int main(){{return f(true);}}",consume(a), consume(b), repair(fix));
                let actual = durc::next::check(&src);
                let ready = (a | b) & !fix == 0;
                assert_eq!(actual.is_ok(), ready, "a={a} b={b} fix={fix}: {actual:?}");
                if let Err(msg) = actual {
                    assert!(msg.contains("DUR-O001"), "{msg}");
                }
            }
        }
    }
}

const NESTED: &str = r#"
struct Bus { Pair data; }
struct Pair { Cell front; Cell back; }
struct Cell { own Bytes octet; int count; }
int read(ref Bytes b){return bytes_get(borrow_bytes(b),0);}
int take(own Bytes b){return read(ref b);}
ref Bytes relay(ref Bytes b) from b { return b; }
"#;
const BUS: &str = r#"mut Bus bus=Bus{data:Pair{front:Cell{octet:own_bytes(bytes_from_hex("15")),count:0}, back:Cell{octet:own_bytes(bytes_from_hex("15")),count:0}}};"#;

#[test]
fn nested_siblings_survive_loans_moves_and_whole_record_transfer() {
    let dir = Fixture::new();
    let source = format!(
        r#"{NESTED}
        int main(){{
            {BUS}
            ref Bytes prior=relay(ref bus.data.back.octet);
            own Bytes next=move bus.data.front.octet;
            bus.data.front.octet=move next;
            int first=read(prior);
            Bus passed=move bus;
            return first+take(move passed.data.front.octet)+passed.data.front.count;
        }}"#
    );
    let path = dir.put(&source);
    let ok = dir.without_tools("check-json", &path);
    assert!(ok.status.success(), "{ok:?}");
    let out = cli("run", &path).output().unwrap();
    assert!(out.status.success(), "{out:?}");
    assert_eq!(out.stdout, b"42\n");
}

#[test]
fn nested_affine_places_reject_partial_initialization_aliases_and_escapes() {
    let dir = Fixture::new();
    for (body, reason) in [
        ("int n=take(move bus.data.front.octet); Bus p=move bus; return 0;", "DUR-O001"),
        ("if (true) {int n=take(move bus.data.front.octet);} return read(ref bus.data.front.octet);", "DUR-O001"),
        ("Bus p=move bus; bus.data.back.octet=own_bytes(bytes_from_hex(\"15\")); return 0;", "DUR-O001"),
        ("Bus p=move bus; return bus.data.front.count;", "DUR-O001"),
        ("ref Bytes prior=relay(ref bus.data.front.octet); return take(move bus.data.front.octet)+read(prior);", "DUR-O002"),
        ("ref Bytes prior=relay(ref bus.data.front.octet); bus.data.front.octet=own_bytes(bytes_from_hex(\"15\")); return read(prior);", "DUR-O002"),
        ("ref int r=ref bus.data.front.count; Bus p=move bus; return *r;", "DUR-O002"),
        ("Cell p=bus.data.front; return 0;", "local record initializer"),
        ("Cell p=move bus.data.front; return 0;", "local record initializer"),
        ("bus.data.front=Cell{octet:move bus.data.back.octet,count:0}; return 0;", "field assignment target"),
        ("return take(move bus.data.front.octet[0]);", "named owned field path"),
        ("return take(move bus.data.a.b.c.d.e.f.g.h);", "record move path exceeds"),
        ("bus.data.a.b.c.d.e.f.g.h=own_bytes(bytes_from_hex(\"15\")); return 0;", "record assignment path exceeds")
    ] {
        let path = dir.put(&format!("{NESTED} int main(){{{BUS}{body}}}"));
        let checked = dir.without_tools("check-json", &path);
        let doc = String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code() == Some(1) && doc.contains(reason), "{body}: {doc}");
        if reason == "DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#), "{doc}");
        }
    }
    let path = dir.put(&format!("{NESTED} ref Bytes bad(ref Bytes caller) from caller {{{BUS} return relay(ref bus.data.front.octet);}} int main(){{return 0;}}"));
    let out = dir.without_tools("check-json", &path);
    assert!(
        out.status.code() == Some(1) && String::from_utf8_lossy(&out.stdout).contains("DUR-O005"),
        "{out:?}"
    );
}
