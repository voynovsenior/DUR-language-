use std::{
    env, fs,
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const DEMO: &str = include_str!("../examples/scalar-borrows214.dur");
static SEQUENCE: AtomicUsize = AtomicUsize::new(0);

struct Fixture(PathBuf);
impl Fixture {
    fn new() -> Self {
        let path = env::temp_dir().join(format!(
            "dur-scalar-loans-{}-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
            SEQUENCE.fetch_add(1, Ordering::Relaxed),
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn put(&self, name: &str, body: &str) -> PathBuf {
        let path = self.0.join(name);
        fs::write(&path, body).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(verb: &str, entry: &Path) -> Command {
    let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
    cli.arg(verb).arg(entry);
    cli
}

#[test]
fn cli_checks_without_cargo_and_runs_scalar_only_without_host_library() {
    let dir = Fixture::new();
    let entry = dir.put("main.dur", DEMO);
    let checked = cli("check-json", &entry)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let native = cli("run", &entry).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");

    let generated = durc::next::emit_rust(DEMO).unwrap();
    assert!(generated.contains("-> &'dur_origin mut i64"));
    assert!(generated.contains("-> &'dur_origin bool"));
    assert!(!generated.contains("mod dur_host"));
}

#[test]
fn permits_pattern_places_scalar_parameter_reads_and_last_use_across_modules() {
    let dir = Fixture::new();
    dir.put(
        "loans.dur",
        r#"
module loans;
pub mut ref bool relay(mut ref bool source) from source { return source; }
pub int add(int value) {
    match (Option<int>::Some(value)) {
        Option::Some(n) => {
            ref int alias = ref n;
            return *alias + n;
        },
        Option::None => {},
    }
    ref int argument = ref value;
    return *argument;
}
"#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
module app scoped;
import loans;
int main() {
    mut bool flag = false;
    mut ref bool returned = loans.relay(mut ref flag);
    *returned = true;
    if (flag) { return loans.add(21); }
    return 0;
}
"#,
    );
    let native = cli("run", &entry).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");
}

#[test]
fn rejects_borrowing_invalid_types_nonexclusive_writes_rebinding_and_escape() {
    for (source, reason) in [
        ("int main(){ int x=1; mut ref int p=mut ref x; return *p; }","requires a mutable scalar binding"),
        ("int main(){ float64 x=1.0; ref int p=ref x; return *p; }","type mismatch in initializer p"),
        ("int main(){ int x=1; ref int p=ref x; *p=2; return 0; }","mutable scalar reference"),
        ("int main(){ mut bool x=true; mut ref bool p=mut ref x; *p=2; return 0; }","type mismatch in dereference assignment"),
        ("int main(){ int x=1; ref int p=ref x; mut ref int q=mut ref p; return *q; }","shared scalar reference"),
        ("int main(){ int x=1; return *x; }","dereference requires a named scalar reference"),
        ("int main(){ mut int x=1; mut ref int p=mut ref x; *p+=2; return *p; }","expected '='"),
        ("int main(){ mut int x=1; mut int y=2; mut mut ref int p=mut ref x; p=mut ref y; return *p; }","DUR-O003"),
        ("ref int escape(ref int p){return p;} int main(){return 0;}","requires 'from PARAMETER'"),
        ("ref int escape(int p) from p{return ref p;} int main(){return 0;}","borrowed int parameter"),
        ("ref int escape(ref bool p) from p{return p;} int main(){return 0;}","borrowed int parameter"),
        ("mut ref bool escape(ref bool p) from p{return p;} int main(){return 0;}","mut ref bool parameter"),
        ("ref int escape(ref int p) from p{int local=1;return ref local;} int main(){return 0;}","DUR-O005"),
        ("mut ref int escape(mut ref int p, mut ref int other) from p{return mut ref other;} int main(){return 0;}","DUR-O005"),
        ("struct R{ref int item;} int main(){return 0;}","cannot store scalar references"),
        ("int main(){int x=1; Option<ref int> v=Option<ref int>::None;return 0;}","invalid Option/Result payload"),
    ] {
        let error = durc::next::check(source).unwrap_err();
        assert!(error.contains(reason), "{source}: {error}");
    }
}

#[test]
fn direct_access_and_reference_only_arguments_cannot_bypass_live_loans() {
    for (setup, body) in [
        (
            "int both(mut ref int a, mut ref int b){return *a + *b;}",
            "return both(mut ref word, mut ref word);",
        ),
        (
            "int both(mut ref int a,int b){return *a+b;}",
            "return both(mut ref word, word);",
        ),
        ("", "ref int shared=ref word; word=42; return *shared;"),
        (
            "",
            "mut ref int loan=mut ref word; int read=word; return *loan + read;",
        ),
        (
            "mut ref int view(mut ref int n) from n{return mut ref n;}",
            "mut ref int p=view(mut ref word); ref int q=ref p; *p=42; return *q;",
        ),
        (
            "mut ref int view(mut ref int n) from n{return mut ref n;}",
            "mut ref int p=view(mut ref word); ref int q=ref p; word=42; return *q;",
        ),
    ] {
        let source = format!("{setup}\nint main(){{mut int word=21; {body}}}");
        let error = durc::next::check(&source).unwrap_err();
        assert!(error.contains("DUR-O002"), "{source}: {error}");
    }
    durc::next::check("int main(){int input=21; ref int shared=ref input;return input + *shared;}")
        .unwrap();
}

#[test]
fn cli_field_borrows_and_source_bound_calls_operate_on_distinct_real_fields() {
    let dir = Fixture::new();
    let entry = dir.put(
        "main.dur",
        include_str!("../examples/record-field-loans214.dur"),
    );
    let checked = cli("check-json", &entry)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let native = cli("run", &entry).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");
}

#[test]
fn projected_places_preserve_lexical_identity_and_whole_value_copy_rules() {
    let dir = Fixture::new();
    let entry = dir.put(
        "main.dur",
        r#"
struct Pair { int left; int right; }
int read(Pair input){ref int r=ref input.left; return *r+input.left;}
int main(){
    mut Pair x=Pair{left:10,right:3};
    Pair copy=x;
    mut ref int p=mut ref x.left;
    { mut Pair x=Pair{left:1,right:2}; mut ref int p=mut ref x.left; *p=x.right; }
    mut int i=0;
    while(i<2){*p=*p+x.right; i+=1;}
    int old=*p;
    ref int shared=ref x.right;
    int second=*shared+x.right;
    x=Pair{left:0,right:0};
    return read(copy)+old+second;
}"#,
    );
    let native = cli("run", &entry).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");
}

#[test]
fn check_json_rejects_field_aliases_overlap_escapes_and_invalid_projections_without_rust() {
    let dir = Fixture::new();
    let head="struct Pair{int left;int right;float64 ratio;} int inspect(Pair p){return p.left;} int both(mut ref int x,mut ref int y){return *x+*y;} mut ref int relay(mut ref int p) from p{return p;}";
    let initial = "mut Pair p=Pair{left:1,right:2,ratio:0.0};";
    for (body, reason) in [
        ("mut ref int w=mut ref p.left; int n=p.left; return n+*w;", "DUR-O002"),
        ("mut ref int w=mut ref p.left; Pair copy=p; return copy.left+*w;", "DUR-O002"),
        ("mut ref int w=mut ref p.left; int whole=inspect(p); return whole+*w;", "DUR-O002"),
        ("ref int r=ref p.left; p=Pair{left:2,right:3,ratio:0.0}; return *r;", "DUR-O002"),
        ("return both(mut ref p.left,mut ref p.left);", "DUR-O002"),
        ("mut ref int w=relay(mut ref p.left); ref int r=ref p.left; return *r+*w;", "DUR-O002"),
        ("ref int r=ref p.left; mut int i=0; while(i<2){int a=*r; p=Pair{left:2,right:a,ratio:0.0}; i+=1;} return i;", "DUR-O002"),
        ("mut ref int w=mut ref p.left; if(p.right==2){Pair copy=p;}return *w;", "DUR-O002"),
        ("Pair copy=p; mut ref int w=mut ref copy.left; return *w;", "mutable field borrow requires a mutable record"),
        ("ref int b=ref p.ratio; return *b;", "type mismatch in initializer b"),
        ("ref bool b=ref p.left; return 0;", "type mismatch"),
        ("ref int b=ref p.missing; return *b;", "unknown field"),
        ("int n=3;ref int b=ref n.left;return *b;", "requires a structure"),
        ("ref int b=ref p.left.deep; return *b;", "requires a structure"),
        ("ref int b=ref p.left[0]; return *b;", "named record field path"),
    ] {
        let entry=dir.put("main.dur",&format!("{head} int main(){{{initial}{body}}}"));
        let result=cli("check-json",&entry).env("PATH",&dir.0).output().unwrap();
        let actual=String::from_utf8_lossy(&result.stdout);
        assert!(!result.status.success() && actual.contains(reason),"{body}: {actual}");
    }
    for source in [
        "struct Pair{int left;} ref int bad(ref int root,Pair value) from root{return ref value.left;} int main(){return 0;}",
        "struct Pair{int left;} mut ref int relay(mut ref int root) from root{return root;} mut ref int bad(mut ref int root) from root {mut Pair value=Pair{left:0};return relay(mut ref value.left);} int main(){return 0;}",
    ] {
        assert!(durc::next::check(source).unwrap_err().contains("DUR-O005"));
    }
}

#[test]
fn same_or_disjoint_field_arguments_follow_the_complete_access_kind_matrix() {
    let dir = Fixture::new();
    for a in ["ref", "mut ref"] {
        for b in ["ref", "mut ref"] {
            for target in ["left", "right"] {
                let src=format!("struct Pair{{int left;int right;}} int add({a} int a,{b} int b){{return *a+*b;}} int main(){{mut Pair rec=Pair{{left:18,right:24}};return add({a} rec.left,{b} rec.{target});}}");
                let path = dir.put("main.dur", &src);
                let check = cli("check-json", &path)
                    .env("PATH", &dir.0)
                    .output()
                    .unwrap();
                if target == "left" && (a == "mut ref" || b == "mut ref") {
                    let msg = String::from_utf8_lossy(&check.stdout);
                    assert!(
                        !check.status.success()
                            && msg.contains("DUR-O002")
                            && msg.contains("rec.left"),
                        "{src}: {msg}"
                    );
                } else {
                    assert!(
                        check.status.success(),
                        "{src}: {}",
                        String::from_utf8_lossy(&check.stdout)
                    );
                    let run = cli("run", &path).output().unwrap();
                    assert!(
                        run.status.success(),
                        "{src}: {}",
                        String::from_utf8_lossy(&run.stderr)
                    );
                    assert_eq!(
                        String::from_utf8_lossy(&run.stdout),
                        if target == "left" { "36\n" } else { "42\n" }
                    );
                }
            }
        }
    }
}

#[test]
fn nested_named_fields_use_the_full_path_with_native_rust_places() {
    let dir = Fixture::new();
    let main = dir.put(
        "main.dur",
        include_str!("../examples/nested-record-loans214.dur"),
    );
    let checked = cli("check-json", &main)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert!(
        checked.status.success(),
        "{}",
        String::from_utf8_lossy(&checked.stdout)
    );
    let native = cli("run", &main).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");

    dir.put(
        "model.dur",
        r#"
module model;
pub struct Top { Leaf inside; }
pub struct Leaf { int count; int retries; }
pub Top make() { return Top { inside: Leaf { count: 40, retries: 2 } }; }
"#,
    );
    let main = dir.put(
        "main.dur",
        r#"
module app scoped;
import model;
int main() {
    mut model.Top job = model.make();
    mut ref int changed = mut ref job.inside.count;
    *changed = *changed + (job.inside).retries;
    return job.inside.count;
}
"#,
    );
    let native = cli("run", &main).output().unwrap();
    assert!(
        native.status.success(),
        "{}",
        String::from_utf8_lossy(&native.stderr)
    );
    assert_eq!(native.stdout, b"42\n");

    dir.put(
        "model.dur",
        r#"
module model;
pub struct Top { Leaf inside; }
struct Leaf { int count; int retries; }
pub Top make() { return Top { inside: Leaf { count: 40, retries: 2 } }; }
"#,
    );
    let checked = cli("check-json", &main)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    let why = String::from_utf8_lossy(&checked.stdout);
    assert!(
        !checked.status.success() && why.contains("private") && why.contains("inside"),
        "{why}"
    );
}

#[test]
fn nested_places_only_overlap_on_the_same_root_with_a_common_prefix_path() {
    let dir = Fixture::new();
    const DECL: &str = r#"
struct Job{State left;State right;}
struct State{int count;int other;}
mut ref int relay(mut ref int source) from source {return source;}
int inspect(State v){return v.other;}
int sum(mut ref int l,mut ref int r){return *l + *r;}
"#;
    const INITIAL: &str =
        "mut Job job=Job{left:State{count:17,other:2},right:State{count:20,other:3}};";
    for (body, expected) in [
        ("mut ref int l=mut ref job.left.count; State r=job.right; return *l+r.count+r.other+job.left.other;", "42\n"),
        ("return sum(mut ref job.left.count,mut ref job.right.count)+job.left.other+job.right.other;", "42\n"),
        ("mut ref int l=relay(mut ref job.left.count); if(job.left.other==2){return *l+job.right.count+job.right.other+job.left.other;} return 0;", "42\n"),
        ("ref int l=ref job.left.count; State copy=job.left; return *l+copy.count+copy.other+6;", "42\n"),
        ("mut ref int l=mut ref job.left.count; return inspect(job.left)+*l;", "DUR-O002"),
        ("mut ref int l=mut ref job.left.count; Job copy=job; return copy.right.count+*l;", "DUR-O002"),
        ("mut ref int l=mut ref job.left.count; int n=job.left.count; return n+*l;", "DUR-O002"),
        ("ref int l=ref job.left.count; job=Job{left:State{count:0,other:0},right:State{count:0,other:0}}; return *l;", "DUR-O002"),
        ("return sum(mut ref job.left.count,mut ref job.left.count);", "DUR-O002"),
        ("mut ref int m=relay(mut ref job.left.count); ref int s=ref job.left.count; return *m+*s;", "DUR-O002"),
        ("ref int l=ref job.left.count; mut int i=0; while(i<2){int n=*l; job=Job{left:State{count:n,other:0},right:State{count:0,other:0}}; i+=1;} return i;", "DUR-O002"),
        ("ref int l=ref job.left; return *l;", "must have type int or bool"),
        ("ref int l=ref job.left.count.more; return *l;", "requires a structure"),
        ("ref int l=ref job.left.count[0]; return *l;", "named record field path"),
    ] {
        let main=dir.put("main.dur", &format!("{DECL} int main(){{{INITIAL}{body}}}"));
        let checked=cli("check-json",&main).env("PATH",&dir.0).output().unwrap();
        let why=String::from_utf8_lossy(&checked.stdout);
        if expected.ends_with('\n') {
            assert!(checked.status.success(), "{body}: {why}");
            let native=cli("run",&main).output().unwrap();
            assert!(native.status.success(), "{body}: {}", String::from_utf8_lossy(&native.stderr));
            assert_eq!(native.stdout,expected.as_bytes(),"{body}");
        } else {
            assert!(!checked.status.success() && why.contains(expected), "{body}: {why}");
        }
    }
    let source=format!("{DECL} ref int bad(ref int n, Job job) from n {{return ref job.left.count;}} int main(){{return 0;}}");
    assert!(durc::next::check(&source).unwrap_err().contains("DUR-O005"));
}

#[test]
fn validates_nested_layouts_even_when_unused_and_charges_the_full_frame_size() {
    for (types, reason) in [
        ("struct A{A a;}", "cyclic record containment"),
        ("struct B{A item;} struct A{B item;}", "cyclic record containment"),
        ("struct A{Unknown item;}", "requires a declared record type"),
        ("enum Tiny{Unit} struct A{Tiny item;}", "requires a declared record type"),
        ("struct leaf{ref int item;} struct A{leaf item;}", "cannot store scalar references"),
        ("struct Block{int[64] words;} struct Big{Block a;Block b;Block c;Block d;bool overflow;}", "256 transitive scalar cells"),
    ] {
        let error=durc::next::check(&format!("{types} int main(){{return 0;}}")).unwrap_err();
        assert!(error.contains(reason), "{types}: {error}");
    }
    // Visit the deepest type first and last, to test fresh DFS and memoized depths.
    for (count, success) in [(8usize, true), (9, false)] {
        for reverse in [false, true] {
            let mut types = Vec::new();
            for level in 0..count {
                let name = if reverse { level } else { count - 1 - level };
                let inside = if reverse {
                    name + 1
                } else {
                    name.saturating_sub(1)
                };
                types.push(if level == count - 1 {
                    format!("struct T{name}{{int value;}}")
                } else {
                    format!("struct T{name}{{T{inside} next;}}")
                });
            }
            let src = format!("{} int main(){{return 0;}}", types.join(" "));
            let checked = durc::next::check(&src);
            if success {
                assert!(checked.is_ok(), "{src}: {checked:?}");
            } else {
                let reason = checked.unwrap_err();
                assert!(reason.contains("8 record levels"), "{src}: {reason}");
            }
        }
    }
    assert!(durc::next::check(
        "int main(){ int x=0; ref int r=ref x.a.b.c.d.e.f.g.h.i; return *r; }"
    )
    .unwrap_err()
    .contains("8-field limit"));

    let types = "struct Block{int[64] entries;} struct Big{Block a;Block b;Block c;Block d;}";
    let exact = format!("{types} int size(Big a, Big b){{return 0;}} int main(){{return 0;}}");
    durc::next::check(&exact).unwrap();
    let over =
        format!("{types} int size(Big a, Big b){{int x=0; return x;}} int main(){{return 0;}}");
    assert!(durc::next::check(&over)
        .unwrap_err()
        .contains("512 scalar cells"));
}
