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
        ("int bad(ref Pair p){return measure(mut ref p,mut ref p.left.value);}", "return 0;", "cannot reborrow a shared record parameter exclusively"),
        ("ref Pair bad(ref Pair p){return p;}", "return 0;", "cannot be returned as a whole value"),
        ("struct Other { own Bytes b; } int bad(ref Other p){return 0;}", "return 0;", "requires a declared non-generic record of int/bool leaves"),
        ("", "Pair p=example();ref Pair holder=ref p;return 0;", "scoped parameters, not local binding"),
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
        ("", "mut Pair p=example();mut ref Pair x=mut ref p;return 0;", "scoped parameters"),
        ("mut ref int bad(mut ref Pair p) from p.left.value {return mut ref p.right.value;}", "return 0;", "DUR-O005"),
        ("mut ref int bad(mut ref Pair p,mut ref int x) from p.left.value {return mut ref x;}", "return 0;", "DUR-O005"),
        ("mut ref int bad(mut ref int original) from original {mut Pair local=example();return writable(mut ref local);}", "return 0;", "DUR-O005"),
        ("int bad(mut ref Pair p){mut ref int x=mut ref p.left.value;mut ref int y=mut ref p.right.value;return *x+*y;}", "return 0;", "DUR-O002"),
        ("int bad(ref Pair p){mut ref int x=writable(mut ref p);return *x;}", "return 0;", "cannot reborrow a shared record parameter exclusively"),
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
