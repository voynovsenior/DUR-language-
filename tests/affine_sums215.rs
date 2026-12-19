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
            "dur-affine-sums-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn put(&self, source: &str) -> PathBuf {
        let entry = self.0.join("main.dur");
        fs::write(&entry, source).unwrap();
        entry
    }
    fn check(&self, entry: &Path) -> Output {
        Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .arg("check-json")
            .arg(entry)
            .env("PATH", &self.0)
            .output()
            .unwrap()
    }
    fn build(&self, entry: &Path, profile: &str, host_tools: bool) -> (PathBuf, Output) {
        let executable = self.0.join(format!(
            "compiled-{profile}{}",
            std::env::consts::EXE_SUFFIX
        ));
        let mut cli = Command::new(env!("CARGO_BIN_EXE_dur-next"));
        cli.arg("build")
            .arg("--profile")
            .arg(profile)
            .arg(entry)
            .arg(&executable);
        if !host_tools {
            cli.env("PATH", &self.0);
        }
        let output = cli.output().unwrap();
        (executable, output)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const HELPERS: &str = r#"
int read(ref Bytes b){return bytes_get(borrow_bytes(b),0);}
int take(own Bytes b){return read(ref b);}
own Bytes make(){return own_bytes(bytes_from_hex("2a"));}
Option<own Bytes> pick(bool yes){
    if(yes){return Option<own Bytes>::Some(make());}
    return Option<own Bytes>::None;
}
Result<own Bytes,int> forward(Result<own Bytes,int> x){return move x;}
"#;

#[test]
fn native_affine_sums_transfer_and_propagate_in_both_profiles() {
    let dir = Fixture::new();
    let src = format!(
        r#"{HELPERS}
        Option<own Bytes> pass_option(Option<own Bytes> x){{
            own Bytes item=(move x)?;
            return Option<own Bytes>::Some(move item);
        }}
        Result<int,own Bytes> parse(bool good){{
            if (good) {{return Result<int,own Bytes>::Ok(41);}}
            return Result<int,own Bytes>::Err(make());
        }}
        Result<int,own Bytes> pass(bool good){{
            int n=(parse(good))?;
            return Result<int,own Bytes>::Ok(n);
        }}
        int pack(bool good){{
            match(pass(good)){{
                Result::Ok(n)=>{{return n;}},
                Result::Err(e)=>{{return take(move e);}}
            }}
        }}
        int check_option(Option<own Bytes> x){{
            match(pass_option(move x)){{
                Option::Some(b)=>{{return take(move b);}},
                Option::None=>{{return 0;}}
            }}
        }}
        int main(){{
            mut Result<own Bytes,int> capsule=Result<own Bytes,int>::Err(7);
            mut int i=0;
            while(i<2){{
                match(move capsule){{
                    Result::Ok(b)=>{{
                        if(take(move b)!=42){{return 1;}}
                    }},
                    Result::Err(e)=>{{if(e!=7){{return 2;}}}}
                }}
                i+=1;
                capsule=Result<own Bytes,int>::Ok(make());
            }}
            Result<own Bytes,int> delivered=forward(move capsule);
            match(move delivered){{
                Result::Ok(b)=>{{
                    if(read(ref b)!=42){{return 3;}}
                }},
                Result::Err(e)=>{{return e;}}
            }}
            if(check_option(pick(true))!=42||check_option(pick(false))!=0){{return 4;}}
            if(pack(false)!=42||pack(true)!=41){{return 5;}}
            Result<own Bytes,own Bytes> pair=Result<own Bytes,own Bytes>::Err(make());
            match(move pair){{
                Result::Ok(b)=>{{return take(move b);}},
                Result::Err(b)=>{{return take(move b);}}
            }}
        }}"#
    );
    let entry = dir.put(&src);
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
        let (exe, built) = dir.build(&entry, profile, true);
        assert!(built.status.success(), "{built:?}");
        let ran = Command::new(exe).output().unwrap();
        assert!(ran.status.success(), "{ran:?}");
        assert_eq!(ran.stdout, b"42\n");
    }
}

#[test]
fn toolchain_free_check_rejects_reuse_lifetime_escape_and_non_affine_contexts() {
    let dir = Fixture::new();
    for (extra, body, expected) in [
        ("", "Option<own Bytes> p=pick(true); Option<own Bytes> q=p; return 0;", "requires an explicit move"),
        ("", "Option<own Bytes> p=pick(true); match(p){Option::Some(x)=>{return 0;},Option::None=>{return 0;}}", "requires an explicit move"),
        ("", "Option<own Bytes> p=pick(false); match(move p){Option::Some(x)=>{},Option::None=>{}} Option<own Bytes> q=move p; return 0;", "DUR-O001"),
        ("", "Option<own Bytes> p=pick(true); match(move p){Option::Some(x)=>{int n=take(move x);return take(move x);},Option::None=>{return 0;}}", "DUR-O001"),
        ("", "match(pick(true)){Option::Some(x)=>{ref Bytes loan=ref x;int n=take(move x);return read(loan);},Option::None=>{return 0;}}", "DUR-O002"),
        ("", "mut Option<own Bytes> p=pick(true); if(true){Option<own Bytes> q=move p;} Option<own Bytes> r=move p; return 0;", "DUR-O001"),
        ("", "Option<Option<own Bytes>> p=Option<Option<own Bytes>>::None; return 0;", "invalid Option/Result payload"),
        ("", "Option<own Bytes> p=pick(true); return read(ref p);", "must be an owned or borrowed Bytes binding"),
        ("struct No { Option<own Bytes> payload; }", "return 0;", "must be scalar"),
        ("enum No { Value(Option<own Bytes>) }", "return 0;", "unsupported payload"),
        ("T generic<T>(Option<T> x){match(x){Option::Some(y)=>{return y;},Option::None=>{return generic(x);}}}", "own Bytes y=generic(pick(true)); return take(move y);", "generic argument T must be"),
        ("ref Bytes bad(ref Bytes caller) from caller {match(pick(true)){Option::Some(owner)=>{return ref owner;},Option::None=>{return caller;}}}", "return 0;", "DUR-O005"),
    ] {
        let entry=dir.put(&format!("{HELPERS}\n{extra}\nint main(){{{body}}}"));
        let checked=dir.check(&entry);
        let doc=String::from_utf8_lossy(&checked.stdout);
        assert!(checked.status.code()==Some(1) && doc.contains(expected), "{body}: {doc}");
        if expected=="DUR-O002" {
            assert!(doc.contains(r#""primary":"#) && doc.contains(r#""related":"#), "{doc}");
        }
    }

    let entry=dir.put(&format!("{HELPERS}\nint main(){{Option<own Bytes> p=pick(false); Option<own Bytes> q=move p; Option<own Bytes> r=move p; return 0;}}"));
    let (exe, rejected) = dir.build(&entry, "debug", false);
    assert_eq!(rejected.status.code(), Some(1), "{rejected:?}");
    assert!(
        String::from_utf8_lossy(&rejected.stderr).contains("DUR-O001"),
        "{rejected:?}"
    );
    assert!(!exe.exists());
}
