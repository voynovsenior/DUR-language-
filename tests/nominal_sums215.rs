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
            "dur-nominal-sums-{}-{}",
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

    fn cli(&self, command: &str, entry: &Path) -> Command {
        let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cli.arg(command).arg(entry);
        cli
    }

    fn check(&self, entry: &Path) -> Output {
        self.cli("check-json", entry)
            .env("PATH", &self.0)
            .output()
            .unwrap()
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const SOURCE: &str = r#"
struct Packet { own Bytes payload; int tag; }
struct Different { own Bytes payload; int tag; }
int read(ref Bytes b){return bytes_get(borrow_bytes(b),0);}
int take(Packet p){return read(ref p.payload)+p.tag;}
Packet make(){return Packet{payload:own_bytes(bytes_from_hex("2a")),tag:0};}
Option<Packet> pack(){return Option<Packet>::Some(make());}
"#;

#[test]
fn scoped_native_sums_preserve_copy_and_owned_record_values() {
    let dir = Fixture::new();
    dir.put(
        "wire.dur",
        r#"
          module wire;
          pub struct Packet { own Bytes payload; int tag; }
          pub struct Stamp { int code; }
          pub Packet make(){return Packet{payload:own_bytes(bytes_from_hex("2a")),tag:0};}
          pub Option<Packet> wrap(){return Option<Packet>::Some(make());}
          pub Option<Packet> hop(Option<Packet> current){
              Packet p=(move current)?;
              return Option<Packet>::Some(move p);
          }
          pub Result<Stamp,Packet> delayed(bool success){
              if(success){return Result<Stamp,Packet>::Ok(Stamp{code:41});}
              return Result<Stamp,Packet>::Err(make());
          }
          pub Result<Stamp,Packet> pass(bool success){
              Stamp v=delayed(success)?;
              return Result<Stamp,Packet>::Ok(v);
          }
          pub int take(Packet p){return bytes_get(borrow_bytes(ref p.payload),0)+p.tag;}
        "#,
    );
    let entry = dir.put(
        "main.dur",
        r#"
          module app scoped; import wire;
          int receive(bool good) {
              match(wire.pass(good)) {
                  Result::Ok(s)=>{return s.code;},
                  Result::Err(p)=>{return wire.take(move p);}
              }
          }
          int copy_twice(Option<wire.Stamp> v) {
              Option<wire.Stamp> again=v;
              match(v){
                  Option::Some(a)=>{
                      match(again){Option::Some(b)=>{return a.code+b.code;},Option::None=>{return 0;}}
                  },
                  Option::None=>{return 0;}
              }
          }
          int main(){
              mut int i=0;
              while(i<2){
                  Option<wire.Packet> p=wire.wrap();
                  match(wire.hop(move p)){
                      Option::Some(packet)=>{if(wire.take(move packet)!=42){return 1;}},
                      Option::None=>{return 2;}
                  }
                  i+=1;
              }
              if(receive(true)!=41||receive(false)!=42){return 3;}
              return copy_twice(Option<wire.Stamp>::Some(wire.Stamp{code:21}));
          }
        "#,
    );
    let check = dir.check(&entry);
    assert!(check.status.success(), "{check:?}");
    let portable = dir
        .cli("check-deterministic", &entry)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert_eq!(portable.status.code(), Some(1), "{portable:?}");
    for profile in ["debug", "speed"] {
        let exe = dir
            .0
            .join(format!("program-{profile}{}", std::env::consts::EXE_SUFFIX));
        let built = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("build")
            .arg("--profile")
            .arg(profile)
            .arg(&entry)
            .arg(&exe)
            .output()
            .unwrap();
        assert!(built.status.success(), "{built:?}");
        let ran = Command::new(exe).output().unwrap();
        assert!(ran.status.success(), "{ran:?}");
        assert_eq!(ran.stdout, b"42\n");
    }
}

#[test]
fn tools_free_nonescape_no_copy_no_recursive_layout_and_failed_build() {
    let dir = Fixture::new();
    for (extra, body, expected) in [
        ("", "Option<Packet> p=pack();Option<Packet> q=p;return 0;", "requires an explicit move"),
        ("", "Option<Packet> p=Option<Packet>::None;match(move p){Option::Some(x)=>{},Option::None=>{}}Option<Packet> q=move p;return 0;", "DUR-O001"),
        ("", "Option<Packet> p=pack();match(move p){Option::Some(x)=>{int n=take(move x);return take(move x);},Option::None=>{return 0;}}", "DUR-O001"),
        ("", "match(pack()){Option::Some(x)=>{ref Bytes saved=ref x.payload;Option<Packet> y=Option<Packet>::Some(move x);return read(saved);},Option::None=>{return 0;}}", "DUR-O002"),
        ("", "Option<Packet> p=pack();return read(ref p);", "must be an owned or borrowed Bytes binding"),
        ("", "Option<Packet> x=Option<Different>::None;return 0;", "type mismatch"),
        ("", "Option<Packet[2]> x=Option<Packet[2]>::None;return 0;", "invalid Option/Result payload"),
        ("enum No{Payload(Option<Packet>)}", "return 0;", "unsupported payload"),
        ("struct No{Option<Packet> inside;}", "return 0;", "structure field"),
        ("struct Cycle{Option<Cycle> recurse;}", "return 0;", "structure field"),
        ("Option<T> generic<T>(Option<T> x){return x;}", "Option<Packet> a=pack();Option<Packet> b=generic(move a);return 0;", "generic argument T must be"),
        ("ref Bytes escape(ref Bytes caller,Option<Packet> input) from caller {match(move input){Option::Some(owned)=>{return ref owned.payload;},Option::None=>{return caller;}}}", "return 0;", "DUR-O005"),
        ("Result<int,Different> bad(Result<int,Packet> p){int n=(move p)?;return Result<int,Different>::Ok(n);}", "return 0;", "postfix '?' Result error type"),
    ] {
        let entry=dir.put("main.dur",&format!("{SOURCE}\n{extra}\nint main(){{{body}}}"));
        let checked=dir.check(&entry);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(expected), "{body}: {doc}");
        if expected=="DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#), "{doc}");
        }
    }
    let entry=dir.put("main.dur",&format!("{SOURCE}\nint main(){{Option<Packet> p=pack();Option<Packet> q=move p;Option<Packet> r=move p;return 0;}}"));
    let binary = dir.0.join(format!("bad{}", std::env::consts::EXE_SUFFIX));
    let out = dir
        .cli("build", &entry)
        .arg(&binary)
        .env("PATH", &dir.0)
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(
        String::from_utf8_lossy(&out.stderr).contains("DUR-O001"),
        "{out:?}"
    );
    assert!(!binary.exists());
}

#[test]
fn record_leaf_widths_charge_the_complete_result_or_option() {
    let header = "struct Wide {own Bytes bytes; int[64] a; int[64] b; int[64] c; int[62] d;}";
    for (extra, ok) in [("", true), (" bool beyond=true;", false)] {
        let src = format!("{header} int main(){{Option<Wide> first=Option<Wide>::None;Result<int,Wide> second=Result<int,Wide>::Ok(1);{extra}return 0;}}");
        let out = durc::next::check(&src);
        assert_eq!(out.is_ok(), ok, "{out:?}");
        if let Err(why) = out {
            assert!(why.contains("512"), "{why}");
        }
    }
}
