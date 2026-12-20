#![forbid(unsafe_code)]
use durc::next::emit_direct_c11_file;
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        Self::at(&std::env::temp_dir(), nonce)
    }

    fn at(root: &std::path::Path, nonce: u128) -> Self {
        use std::sync::atomic::{AtomicUsize, Ordering};
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        // Parallel tests can see the same clock reading on macOS. The
        // monotonic sequence separates them, and mkdir reserves each name.
        for _ in 0..32 {
            let serial = NEXT.fetch_add(1, Ordering::Relaxed);
            let dir = root.join(format!("dur-direct-c11-{}-{nonce}-{serial}", std::process::id()));
            match fs::create_dir(&dir) {
                Ok(()) => return Self(dir),
                Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(err) => panic!("could not reserve C11 test directory: {err}"),
            }
        }
        panic!("could not reserve a unique C11 test directory");
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn workspaces_are_distinct_even_with_identical_clock_values() {
    let parent = Temp::new();
    let left = Temp::at(&parent.0, 0);
    let right = Temp::at(&parent.0, 0);
    assert_ne!(left.0, right.0);
    assert!(left.0.is_dir() && right.0.is_dir());
}

#[test]
fn emits_portable_c11_without_a_host_toolchain_and_rejects_host_calls() {
    let dir = Temp::new();
    let source = dir.0.join("main.dur");
    fs::write(&source, "int main(){return -9223372036854775808;}").unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .env("PATH", dir.0.join("empty"))
        .arg("emit-direct-c11")
        .arg(&source)
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    let rendered = String::from_utf8(output.stdout).unwrap();
    assert!(rendered.contains("UINT64_C(9223372036854775808)"));
    assert!(rendered.contains("DUR: arithmetic trap"));
    assert!(!rendered.contains("rust"));
    fs::write(&source, "int main(){return print_text(\"x\");}").unwrap();
    assert!(
        emit_direct_c11_file(&source)
            .unwrap_err()
            .contains("host/runtime call")
    );
}

#[test]
#[cfg_attr(target_os = "windows", ignore = "run in an x64 MSVC developer shell")]
fn portable_c11_matches_native_for_full_width_values_traps_and_temporaries() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    for (i,(source,value,trap)) in [
        ("int eight(int a,bool b,int c,int d,int e,int f,int g,int h){if(b){return a+c+d+e+f+g+h;}return 0;}int main(){return eight(2,true,3,4,5,6,7,15);}",Some(42),""),
        ("int main(){if(-1<<63==-0x8000000000000000&&-3>>1==-2&&-17%5==-2&&17/-5==-3){return wrapping_add(41,1);}return 0;}",Some(42),""),
        ("int main(){return -9223372036854775808;}",Some(i64::MIN),""),
        ("int main(){return 9223372036854775807;}",Some(i64::MAX),""),
        ("int main(){return -9223372036854775808*-1;}",None,"multiplication overflow"),
        ("int main(){return -9223372036854775808/-1;}",None,"division overflow"),
        ("int main(){return -9223372036854775808%-1;}",None,"remainder overflow"),
        ("int main(){return 1<<63;}",None,"left shift overflow"),
        ("int main(){return 0>>64;}",None,"shift count out of range"),
        ("int main(){return 9223372036854775807+(1/0);}",None,"division by zero"),
        ("int f(int n){if(n==1000){return n;}return f(n+1);}int main(){return f(0);}",None,"call depth exceeded"),
        ("int main(){loop {}}",None,"statement and loop budget exhausted"),
    ].into_iter().enumerate(){
        fs::write(&main,source).unwrap();
        let output=dir.0.join(format!("direct-{i}{}",std::env::consts::EXE_SUFFIX));
        let built=Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .env("RUSTC",dir.0.join("no-rustc")).env("CARGO",dir.0.join("no-cargo"))
            .arg("build-direct-c11").arg(&main).arg(&output).output().unwrap();
        assert!(built.status.success(),"{source} {built:?}");
        let c=Command::new(output).output().unwrap();
        let rust=Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(["run-deterministic","--profile","speed"]).arg(&main).output().unwrap();
        let stdout=String::from_utf8_lossy(&c.stdout).replace("\r\n","\n");
        assert_eq!(stdout,String::from_utf8_lossy(&rust.stdout).replace("\r\n","\n"),"{source}");
        if let Some(value)=value {
            assert!(c.status.success()&&rust.status.success(),"{source} {c:?} {rust:?}");
            assert_eq!(stdout,format!("{value}\n"));
        } else {
            assert_eq!(c.status.code(),Some(1),"{source} {c:?}");
            assert_eq!(rust.status.code(),Some(1),"{source} {rust:?}");
            assert!(stdout.is_empty());
            let left=String::from_utf8_lossy(&c.stderr);
            let right=String::from_utf8_lossy(&rust.stderr);
            assert!(left.contains(trap),"{source} {left}");
            assert_eq!(left.lines().find(|line|line.starts_with("DUR: ")),
                       right.lines().find(|line|line.starts_with("DUR: ")),"{source}");
        }
    }
}
