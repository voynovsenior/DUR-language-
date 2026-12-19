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
            "dur-projected-lifetimes-{}-{}",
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
            "projected-{profile}{}",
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

const SOURCE: &str = r#"
struct Entry { int value; bool flag; }
struct Pair { Entry left; Entry right; }
Pair example(){return Pair{left:Entry{value:21,flag:true},right:Entry{value:20,flag:false}};}
ref int pick(ref Pair input) from input.left.value {return ref input.left.value;}
ref int direct(ref int input) from input {return input;}
int measure(ref Pair left, mut ref int right){return left.left.value+*right;}
"#;

#[test]
fn scoped_native_shared_paths_preserve_input_identity_effects_and_last_use() {
    let dir = Fixture::new();
    dir.put("logic.dur",r#"
        module logic;
        pub struct Entry { int value; bool flag; }
        pub struct Pair { Entry left; Entry right; }
        pub Pair example(){return Pair{left:Entry{value:21,flag:true},right:Entry{value:20,flag:false}};}
        ref int bump(ref Pair record, mut ref int counter) from record.left.value {
            *counter=*counter+1;
            return ref record.left.value;
        }
        ref int identity(ref int value) from value {return value;}
        pub ref int pick(ref Pair record, mut ref int counter) from record.left.value {
            mut int i=0;
            while(i<2){
                ref int value=identity(ref record.left.value);
                if(*value==21){return bump(ref record,mut ref counter);}
                i+=1;
            }
            return ref record.left.value;
        }
        pub ref bool flag(ref Pair record) from record.left.flag {return ref record.left.flag;}
    "#);
    let entry = dir.put(
        "main.dur",
        r#"
        module app scoped; import logic;
        int main(){
            mut logic.Pair p=logic.example();
            mut int counter=0;
            ref int selected=logic.pick(ref p,mut ref counter);
            counter+=1;
            int n=*selected;
            if(counter!=2){return 1;}
            mut ref int other=mut ref p.right.value;
            *other=21;
            ref bool flag=logic.flag(ref p);
            if(!*flag){return 2;}
            return n+p.right.value;
        }
    "#,
    );
    let check = dir.check(&entry);
    assert!(check.status.success(), "{check:?}");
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
fn checker_rejects_wrong_path_and_unsound_caller_reborrows_without_backend() {
    let dir = Fixture::new();
    for (extra,body,expected) in [
        ("ref int bad(ref Pair p) from p.left.value {return ref p.right.value;}", "return 0;", "DUR-O005"),
        ("ref int bad(ref Pair p,ref Pair q) from p.left.value {return pick(ref q);}", "return 0;", "DUR-O005"),
        ("ref int bad(ref Pair p) from p.left.value {{Pair p=example();return ref p.left.value;}}", "return 0;", "DUR-O005"),
        ("ref int bad(ref int p) from p {Pair q=example();return direct(pick(ref q));}", "return 0;", "DUR-O005"),
        ("ref int bad(ref Pair p) from p.left.flag {return ref p.left.value;}", "return 0;", "projected return origin field"),
        ("ref int bad(Pair p) from p.left.value {return ref p.left.value;}", "return 0;", "must name a borrowed record parameter"),
        ("ref int bad(ref Pair p) from p {return ref p.left.value;}", "return 0;", "must name a borrowed int parameter"),
        ("mut ref int bad(ref Pair p) from p.left.value {return mut ref p.left.value;}", "return 0;", "exclusive projected result requires an exclusive record parameter"),
        ("int bad(ref Pair p){mut ref int x=mut ref p.left.value;return *x;}", "return 0;", "cannot borrow a field mutably"),
        ("int bad(ref Pair p){return measure(mut ref p,mut ref p.left.value);}", "return 0;", "cannot reborrow a shared record reference exclusively"),
        ("ref Pair bad(ref Pair p){return p;}", "return 0;", "returning a record reference requires"),
        ("struct Other { own Bytes b; } int bad(ref Other p){return 0;}", "return 0;", "requires a declared record or concrete generic record of borrowable scalar leaves"),
        ("", "mut Pair p=example();ref int x=pick(ref p);mut ref int r=mut ref p.right.value;*r=1;return *x;", "DUR-O002"),
        ("", "mut Pair p=example();ref int x=direct(pick(ref p));p=example();return *x;", "DUR-O002"),
        ("", "mut Pair p=example();return measure(ref p,mut ref p.right.value);", "DUR-O002"),
    ] {
        let entry=dir.put("main.dur",&format!("{SOURCE}\n{extra}\nint main(){{{body}}}"));
        let checked=dir.check(&entry);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(expected),"{extra} {body}: {doc}");
        if expected=="DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#),"{doc}");
        }
    }
    let entry=dir.put("main.dur",&format!("{SOURCE}\nint main(){{mut Pair p=example();ref int x=pick(ref p);p=example();return *x;}}"));
    let (binary, built) = dir.build(&entry, "debug", false);
    assert_eq!(built.status.code(), Some(1), "{built:?}");
    assert!(
        String::from_utf8_lossy(&built.stderr).contains("DUR-O002"),
        "{built:?}"
    );
    assert!(!binary.exists());
}

#[test]
fn projected_calls_do_not_narrow_the_whole_input_or_widen_direct_field_loans() {
    let dir = Fixture::new();
    let entry=dir.put("main.dur",&format!(
        "{SOURCE}\nint main(){{mut Pair p=example();ref int x=ref p.left.value;mut ref int y=mut ref p.right.value;*y=21;return *x+*y;}}"
    ));
    let checked = dir.check(&entry);
    assert!(checked.status.success(), "{checked:?}");

    dir.put(
        "hidden.dur",
        "module hidden; struct Secret { int x; } pub int f(ref Secret source){return source.x;}",
    );
    let entry = dir.put(
        "main.dur",
        "module app scoped; import hidden; int main(){return 0;}",
    );
    let checked = dir.check(&entry);
    assert_eq!(checked.status.code(), Some(1), "{checked:?}");
    assert!(
        String::from_utf8_lossy(&checked.stdout).contains("exposes private"),
        "{checked:?}"
    );
}

#[test]
fn scoped_exclusive_projections_mutate_exact_cells_and_retain_shared_guards() {
    let dir = Fixture::new();
    dir.put(
        "logic.dur",
        r#"
          module logic;
          pub struct Entry { int value; bool flag; }
          pub struct Pair { Entry left; Entry right; }
          pub Pair example(){return Pair{left:Entry{value:20,flag:true},right:Entry{value:19,flag:false}};}
          mut ref int relay(mut ref int leaf) from leaf {return mut ref leaf;}
          mut ref int bump(mut ref Pair input,mut ref int audit) from input.left.value {
              mut ref int cell=mut ref input.left.value;
              *cell=*cell+1;
              *audit=*audit+1;
              return relay(mut ref cell);
          }
          pub mut ref int project(mut ref Pair input,mut ref int audit) from input.left.value {
              if(*audit==0){return bump(mut ref input,mut ref audit);}
              return mut ref input.left.value;
          }
          pub ref int observe(mut ref Pair input) from input.right.value {
              mut ref int cell=mut ref input.right.value;
              *cell=*cell+1;
              return ref cell;
          }
          pub mut ref bool flag(mut ref Pair input) from input.right.flag {
              return mut ref input.right.flag;
          }
        "#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
          module app scoped; import logic;
          int main(){
              mut logic.Pair p=logic.example();
              mut int audit=0;
              mut ref int slot=logic.project(mut ref p,mut ref audit);
              audit+=1;
              if(audit!=2||*slot!=21){return 1;}
              *slot=*slot+1;
              int left=p.left.value;
              ref int right=logic.observe(mut ref p);
              int right_value=*right;
              mut ref bool flag=logic.flag(mut ref p);
              *flag=true;
              if(!p.right.flag||p.right.value!=20){return 2;}
              return left+right_value;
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
fn tools_free_exclusive_loan_checks_keep_origins_and_aggressive_alias_guards() {
    let dir = Fixture::new();
    let pre = r#"
mut ref int writable(mut ref Pair input) from input.left.value {return mut ref input.left.value;}
ref int observe(mut ref Pair input) from input.left.value {return ref input.left.value;}
int aliased(mut ref Pair input,ref int cell){return input.left.value+*cell;}
"#;
    for (extra,body,expected) in [
        ("", "Pair p=example();mut ref int x=writable(mut ref p);return *x;", "requires a mutable record binding"),
        ("", "mut Pair p=example();return aliased(mut ref p,ref p.right.value);", "DUR-O002"),
        ("", "mut Pair p=example();return aliased(mut ref p,pick(ref p));", "DUR-O002"),
        ("", "mut Pair p=example();ref int x=observe(mut ref p);return p.right.value+*x;", "DUR-O002"),
        ("", "mut Pair p=example();mut ref int x=writable(mut ref p);ref int y=pick(ref p);return *y+*x;", "DUR-O002"),
        ("mut ref int bad(mut ref Pair p) from p.left.value {return mut ref p.right.value;}", "return 0;", "DUR-O005"),
        ("mut ref int bad(mut ref Pair p,mut ref int x) from p.left.value {return mut ref x;}", "return 0;", "DUR-O005"),
        ("mut ref int bad(mut ref int original) from original {mut Pair local=example();return writable(mut ref local);}", "return 0;", "DUR-O005"),
        ("int bad(mut ref Pair p){mut ref int x=mut ref p.left.value;mut ref int y=mut ref p.right.value;return *x+*y;}", "return 0;", "DUR-O002"),
        ("int bad(ref Pair p){mut ref int x=writable(mut ref p);return *x;}", "return 0;", "cannot reborrow a shared record reference exclusively"),
    ] {
        let entry=dir.put("main.dur",&format!("{SOURCE}\n{pre}\n{extra}\nint main(){{{body}}}"));
        let checked=dir.check(&entry);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(expected), "{extra} {body}: {doc}");
        if expected=="DUR-O002" && !extra.starts_with("int bad") {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#), "{doc}");
        }
    }
    let entry=dir.put("main.dur",&format!("{SOURCE}\n{pre}\nint main(){{mut Pair p=example();ref int x=observe(mut ref p);return p.right.value+*x;}}"));
    let (binary, built) = dir.build(&entry, "debug", false);
    assert_eq!(built.status.code(), Some(1), "{built:?}");
    assert!(
        String::from_utf8_lossy(&built.stderr).contains("DUR-O002"),
        "{built:?}"
    );
    assert!(!binary.exists());
}

#[test]
fn scoped_generic_record_loans_keep_exact_instances_in_both_native_modes() {
    let dir = Fixture::new();
    dir.put(
        "wire.dur",
        r#"
          module wire;
          pub struct Slot<A,B> { A item; B flag; }
          pub struct Cabinet { Slot<int,bool> child; }
          pub ref int observe(ref Slot<int64,bool> p) from p.item {return ref p.item;}
          mut ref int change(mut ref Slot<int,bool> p,mut ref int audit) from p.item {
              mut ref int child=mut ref p.item;
              *child=*child+1;
              *audit=*audit+1;
              return mut ref child;
          }
          pub mut ref int open(mut ref Slot<int64,bool> p,mut ref int audit) from p.item {
              return change(mut ref p,mut ref audit);
          }
          pub mut ref bool switch(mut ref Slot<int,bool> p) from p.flag {return mut ref p.flag;}
          pub ref bool witness(ref Cabinet p) from p.child.flag {return ref p.child.flag;}
        "#,
    );
    dir.put(
        "other.dur",
        r#"
          module other;
          pub struct Slot<A,B> { A item; B flag; }
          pub ref int observe(ref Slot<int,bool> p) from p.item {return ref p.item;}
        "#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
          module app scoped; import wire; import other;
          int main(){
              mut wire.Slot<int,bool> p=wire.Slot<int64,bool>{item:19,flag:false};
              other.Slot<int,bool> other_p=other.Slot<int,bool>{item:21,flag:true};
              ref int before=wire.observe(ref p);
              if(*before!=19){return 1;}
              mut int audit=0;
              mut ref int cell=wire.open(mut ref p,mut ref audit);
              audit+=1;
              if(*cell!=20||audit!=2){return 2;}
              *cell=21;
              mut ref bool flag=wire.switch(mut ref p);
              *flag=true;
              wire.Cabinet cabinet=wire.Cabinet{child:p};
              ref bool valid=wire.witness(ref cabinet);
              if(!*valid){return 3;}
              ref int other_value=other.observe(ref other_p);
              return p.item+*other_value;
          }
        "#,
    );
    let checker = dir.check(&entry);
    assert!(checker.status.success(), "{checker:?}");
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
        assert_eq!(
            ran.stdout,
            b"42
"
        );
    }
}

#[test]
fn generic_record_loan_checks_reject_mismatch_escape_and_non_scalar_layout() {
    let dir = Fixture::new();
    let pre = r#"
struct Slot<A,B>{A item;B flag;}
struct Twins<T>{T left;T right;}
ref int observe(ref Slot<int,bool> p) from p.item {return ref p.item;}
mut ref int change(mut ref Slot<int,bool> p) from p.item {return mut ref p.item;}
ref int observe_exclusive(mut ref Slot<int,bool> p) from p.item {return ref p.item;}
"#;
    for (extra,body,expected) in [
        ("", "Slot<bool,int> p=Slot<bool,int>{item:true,flag:42};ref int x=observe(ref p);return *x;", "type mismatch"),
        ("struct WithText{int item; string flag;} int no(ref WithText input){return input.item;}", "return 0;", "of borrowable scalar leaves"),
        ("int no(ref Slot input){return 0;}", "return 0;", "concrete generic record"),
        ("enum Domain<T>{Some(T)} int no(ref Domain<int> input){return 0;}", "return 0;", "concrete generic record"),
        ("struct Wrapped<T>{T item;Option<bool> extra;} int no(ref Wrapped<int> input){return input.item;}", "return 0;", "of borrowable scalar leaves"),
        ("ref int bad(ref Twins<int> p) from p.left {return ref p.right;}", "return 0;", "DUR-O005"),
        ("ref int bad(ref int caller) from caller {Slot<int,bool> p=Slot<int,bool>{item:42,flag:false};return observe(ref p);}", "return 0;", "DUR-O005"),
        ("", "mut Slot<int,bool> p=Slot<int,bool>{item:42,flag:false};ref int x=observe_exclusive(mut ref p);if(p.flag){return 0;}return *x;", "DUR-O002"),
        ("", "mut Slot<int,bool> p=Slot<int,bool>{item:42,flag:false};mut ref int x=change(mut ref p);p.flag=true;return *x;", "DUR-O002"),
        ("int naive<T>(ref Slot<T,int> p,T marker){return 0;}", "return 0;", "generic type arguments must be"),
    ] {
        let entry=dir.put("main.dur",&format!("{pre}
{extra}
int main(){{{body}}}"));
        let checked=dir.check(&entry);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(expected), "{extra} {body}: {doc}");
        if expected=="DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#), "{doc}");
        }
    }

    dir.put("first.dur","module first;pub struct Box<T>{T payload;}pub ref int get(ref Box<int> p) from p.payload {return ref p.payload;}");
    dir.put("second.dur", "module second;pub struct Box<T>{T payload;}");
    let entry=dir.put("main.dur",
        "module app scoped;import first;import second;int main(){second.Box<int> p=second.Box<int>{payload:42};ref int r=first.get(ref p);return *r;}");
    let checked = dir.check(&entry);
    assert_eq!(checked.status.code(), Some(1), "{checked:?}");
    assert!(
        String::from_utf8_lossy(&checked.stdout).contains("type mismatch"),
        "{checked:?}"
    );

    dir.put("hidden.dur","module hidden;struct Box<T>{T payload;}pub ref int get(ref Box<int> p) from p.payload {return ref p.payload;}");
    let entry = dir.put(
        "main.dur",
        "module app scoped;import hidden;int main(){return 0;}",
    );
    let checked = dir.check(&entry);
    assert_eq!(checked.status.code(), Some(1), "{checked:?}");
    assert!(
        String::from_utf8_lossy(&checked.stdout).contains("exposes private"),
        "{checked:?}"
    );
}

#[test]
fn scoped_record_aliases_reborrow_by_name_and_preserve_projected_returns() {
    let dir = Fixture::new();
    dir.put(
        "wire.dur",
        r#"
        module wire;
        pub struct Slot<A,B> { A item; B flag; }
        pub mut ref int pick(mut ref Slot<int64,bool> p) from p.item {
            mut ref Slot<int,bool> child=p;
            {
                ref Slot<int,bool> snapshot=ref child;
                if(!snapshot.flag){return mut ref child.item;}
            }
            return mut ref p.item;
        }
        pub ref int observe(ref Slot<int64,bool> p) from p.item {
            ref Slot<int,bool> alias=p;
            if(alias.flag){return ref alias.item;}
            return ref p.item;
        }
        "#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
        module app scoped;import wire;
        struct Local { int value; bool flag; }
        int main(){
            mut wire.Slot<int,bool> p=wire.Slot<int,bool>{item:20,flag:true};
            mut Local local=Local{value:20,flag:true};
            mut int i=0;
            while(i<2){
                mut ref Local parent=mut ref local;
                {
                    mut ref Local child=parent;
                    mut ref int value=mut ref child.value;
                    *value=*value+1;
                }
                ref Local read=ref parent;
                if(!read.flag){return 1;}
                i+=1;
            }
            {
                mut ref wire.Slot<int,bool> alias=mut ref p;
                mut ref int field=wire.pick(alias);
                *field=*field+1;
                ref int read=ref alias.item;
                if(*read!=21){return 2;}
            }
            ref wire.Slot<int,bool> alias=ref p;
            ref int selected=wire.observe(alias);
            int n=*selected;
            p.item=0;
            ref Local read=ref local;
            return n+read.value-1;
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
fn tools_free_record_alias_checks_keep_lexical_origins_and_conflict_footprints() {
    let dir = Fixture::new();
    for (extra, body, expected) in [
        (
            "",
            "mut Pair p=example();ref Pair alias=ref p;ref int leaf=pick(alias);p.right.value=0;return *leaf;",
            "DUR-O002",
        ),
        (
            "",
            "mut Pair p=example();mut ref Pair parent=mut ref p;ref Pair alias=ref parent;return p.right.value+alias.left.value;",
            "DUR-O002",
        ),
        (
            "",
            "mut Pair p=example();mut ref Pair parent=mut ref p;mut ref Pair child=parent;return parent.right.value+child.left.value;",
            "DUR-O002",
        ),
        (
            "",
            "mut Pair p=example();ref Pair alias=ref p;ref int leaf=pick(alias);if(p.left.flag){p.right.value=0;}return *leaf;",
            "DUR-O002",
        ),
        (
            "",
            "mut Pair p=example();ref Pair alias=ref p;mut ref Pair bad=mut ref alias;return bad.left.value;",
            "cannot reborrow a shared record reference exclusively",
        ),
        (
            "",
            "mut Pair p=example();ref Pair alias=ref p;mut ref int bad=mut ref alias.left.value;return *bad;",
            "cannot borrow a field mutably through a shared record reference",
        ),
        (
            "",
            "mut Pair p=example();mut mut ref Pair alias=mut ref p;return alias.left.value;",
            "record reference bindings cannot be mutable",
        ),
        (
            "",
            "Pair p=example();ref Pair alias=ref p;alias=ref p;return alias.left.value;",
            "assignment to immutable binding",
        ),
        (
            "",
            "Pair p=example();{ref Pair alias=ref p;}return alias.left.value;",
            "unknown variable: alias",
        ),
        (
            "",
            "mut Pair p=example();mut ref Pair alias=mut ref p;alias.left.value=0;return 0;",
            "field assignment requires a mutable record",
        ),
        (
            "ref int bad(ref Pair p) from p.left.value {Pair local=example();ref Pair alias=ref local;return pick(alias);}",
            "return 0;",
            "DUR-O005",
        ),
        (
            "ref int bad(ref Pair p) from p.left.value {{Pair p=example();ref Pair alias=ref p;return pick(alias);}}",
            "return 0;",
            "DUR-O005",
        ),
        (
            "ref int bad(ref Pair p) from p.left.value {ref Pair alias=p;return ref alias.right.value;}",
            "return 0;",
            "DUR-O005",
        ),
        (
            "ref Pair bad(ref Pair p){ref Pair alias=p;return alias;}",
            "return 0;",
            "returning a record reference requires",
        ),
    ] {
        let entry = dir.put(
            "main.dur",
            &format!("{SOURCE}\n{extra}\nint main(){{{body}}}"),
        );
        let checked = dir.check(&entry);
        let doc = String::from_utf8_lossy(&checked.stdout);
        assert!(
            checked.status.code() == Some(1) && doc.contains(expected),
            "{extra} {body}: {doc}"
        );
        if expected == "DUR-O002" {
            assert!(
                doc.contains(r#""primary":"#) && doc.contains(r#""related":"#),
                "{doc}"
            );
            let (binary, built) = dir.build(&entry, "debug", false);
            assert_eq!(built.status.code(), Some(1), "{built:?}");
            assert!(String::from_utf8_lossy(&built.stderr).contains(expected));
            assert!(!binary.exists());
        }
    }
}

#[test]
fn scoped_native_whole_record_returns_compose_with_fields_and_exactly_once_effects() {
    let dir = Fixture::new();
    dir.put(
        "wire.dur",
        r#"
        module wire;
        pub struct Slot<A,B> { A item; B flag; }
        mut ref Slot<int64,bool> edit(mut ref Slot<int,bool> p,mut ref int audit) from p {
            *audit=*audit+1;
            mut ref Slot<int,bool> child=p;
            if(child.flag){return child;}
            return mut ref p;
        }
        pub mut ref Slot<int,bool> relay(mut ref Slot<int64,bool> p,mut ref int audit) from p {
            return edit(p,mut ref audit);
        }
        pub ref Slot<int,bool> read(ref Slot<int64,bool> p) from p {return p;}
        pub ref Slot<int,bool> observe(mut ref Slot<int,bool> p,ref Slot<int,bool> other) from p {
            ref Slot<int,bool> view=ref p;
            if(other.flag){return read(view);}
            return view;
        }
        pub ref int project(ref Slot<int,bool> p) from p.item {
            ref Slot<int,bool> result=read(p);
            return ref result.item;
        }
        "#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
        module app scoped;import wire;
        int main(){
            mut wire.Slot<int,bool> p=wire.Slot<int,bool>{item:20,flag:true};
            mut wire.Slot<int,bool> independent=wire.Slot<int,bool>{item:20,flag:false};
            mut int audit=0;
            mut ref wire.Slot<int,bool> alias=wire.relay(mut ref p,mut ref audit);
            audit+=1;
            mut ref int cell=mut ref alias.item;
            *cell=*cell+1;
            if(audit!=2){return 1;}
            ref wire.Slot<int,bool> snapshot=wire.observe(mut ref alias,ref independent);
            independent.item=21;
            if(wire.read(snapshot).item!=21){return 2;}
            ref int selected=wire.project(snapshot);
            int n=*selected;
            p.item=0;
            return n+independent.item+p.item;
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
fn tools_free_whole_record_loans_reject_wrong_identity_escape_upgrade_and_live_conflicts() {
    let dir = Fixture::new();
    let pre = r#"
ref Pair first(ref Pair p) from p {return ref p;}
ref Pair second(ref Pair p,ref Pair q) from q {return q;}
mut ref Pair loan(mut ref Pair p) from p {return p;}
ref Pair observe(mut ref Pair p) from p {return ref p;}
"#;
    for (extra,body,expected) in [
        ("ref Pair no(ref Pair p,ref Pair q) from p {return second(p,q);}", "return 0;", "DUR-O005"),
        ("ref Pair no(ref Pair p) from p {Pair local=example();return first(ref local);}", "return 0;", "DUR-O005"),
        ("ref Pair no(ref Pair p) from p {{Pair p=example();return first(ref p);}}", "return 0;", "DUR-O005"),
        ("ref Pair no(ref Pair p,ref Pair q) from p {if(p.left.flag){return first(p);}return first(q);}", "return 0;", "DUR-O005"),
        ("ref Pair no(ref Pair p) from p.left {return first(p);}", "return 0;", "requires an unprojected"),
        ("ref Pair no(Pair p) from p {return first(ref p);}", "return 0;", "must name a borrowed record parameter"),
        ("ref Pair no(ref Pair p) from missing {return p;}", "return 0;", "must name a borrowed record parameter"),
        ("mut ref Pair no(ref Pair p) from p {return mut ref p;}", "return 0;", "requires an exclusive record parameter"),
        ("ref Pair no(mut ref Pair p) from p {return p;}", "return 0;", "type mismatch in return"),
        ("struct Other{Entry left;Entry right;} ref Pair no(ref Other p) from p {return p;}", "return 0;", "same nominal record type"),
        ("struct Slot<T>{T item;} ref Slot<int> no(ref Slot<bool> p) from p {return p;}", "return 0;", "same nominal record type"),
        ("struct W{int[2] a;} ref W no(ref W p) from p {return p;}", "return 0;", "requires a declared record or concrete generic record of borrowable scalar leaves"),
        ("pure mut ref Pair no(mut ref Pair p) from p {return p;}", "return 0;", "exclusive reference parameter"),
        ("", "mut Pair p=example();ref Pair alias=first(ref p);p.right.value=0;return alias.left.value;", "DUR-O002"),
        ("", "mut Pair p=example();ref Pair alias=observe(mut ref p);return p.right.value+alias.left.value;", "DUR-O002"),
        ("", "mut Pair p=example();mut ref Pair alias=loan(mut ref p);mut ref int cell=mut ref alias.left.value;p=example();return *cell;", "DUR-O002"),
    ] {
        let entry=dir.put("main.dur",&format!("{SOURCE}\n{pre}\n{extra}\nint main(){{{body}}}"));
        let checked=dir.check(&entry);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(expected), "{extra} {body}: {doc}");
        if expected=="DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#), "{doc}");
            let (binary,built)=dir.build(&entry,"debug",false);
            assert_eq!(built.status.code(),Some(1),"{built:?}");
            assert!(String::from_utf8_lossy(&built.stderr).contains(expected));
            assert!(!binary.exists());
        }
    }

    dir.put("a.dur", "module a;pub struct Box<T>{T item;}");
    dir.put("b.dur", "module b;pub struct Box<T>{T item;}");
    let entry=dir.put("main.dur","module app scoped;import a;import b;ref a.Box<int> bad(ref b.Box<int> p) from p{return p;}int main(){return 0;}");
    let checked = dir.check(&entry);
    assert_eq!(checked.status.code(), Some(1), "{checked:?}");
    assert!(
        String::from_utf8_lossy(&checked.stdout).contains("same nominal record type"),
        "{checked:?}"
    );
}
