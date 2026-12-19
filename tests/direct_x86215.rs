#![forbid(unsafe_code)]
use durc::next::emit_direct_x86_64_linux_file;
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
        let p = std::env::temp_dir().join(format!("dur-direct-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn direct_assembly_is_toolchain_free_and_fails_closed_outside_its_profile() {
    let dir = Temp::new();
    let source = dir.0.join("main.dur");
    fs::write(&source, "int main(){return 42;}").unwrap();
    let result = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .env("PATH", dir.0.join("no-tools"))
        .arg("emit-asm-x86_64-linux")
        .arg(&source)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert!(result.stderr.is_empty(), "{result:?}");
    let rendered = String::from_utf8(result.stdout).unwrap();
    assert!(rendered.contains("movabsq $42, %rax"));
    assert!(rendered.contains(".note.GNU-stack"));
    for (program, expected) in [
        (
            "int f(int a,int b,int c,int d,int e,int f,int g){return a;}int main(){return 0;}",
            "at most six arguments",
        ),
        (
            "int main(){return print_text(\"not executed\");}",
            "host/runtime call",
        ),
        ("int main(){float64 f=1.5;return 0;}", "binding type"),
    ] {
        fs::write(&source, program).unwrap();
        let error = emit_direct_x86_64_linux_file(&source).unwrap_err();
        assert!(error.contains(expected), "{error:?} lacked {expected:?}");
    }
}

#[cfg(all(target_os = "linux", target_arch = "x86_64", target_env = "gnu"))]
#[test]
fn direct_elf_matches_native_reference_for_results_first_trap_and_limits() {
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let cases = [
        (
            "int six(int a,bool b,int c,int d,int e,int f){if(b){return a+c*2+d*3+e*5+f*7;}return 0;}int main(){return six(3,true,2,2,3,2);}",
            Some(42),
            "",
        ),
        (
            "int main(){mut int n=0; for(int i in 0..10){if(i==2){continue;}n+=i;}return n-1;}",
            Some(42),
            "",
        ),
        (
            "int main(){if(false&&1/0==0||true&&-3>>1==-2){return wrapping_add(40,2);}return 0;}",
            Some(42),
            "",
        ),
        (
            "int main(){if(wrapping_add(9223372036854775807,1)==-9223372036854775808&&-1<<63==-0x8000000000000000){return 42;}return 0;}",
            Some(42),
            "",
        ),
        (
            "int main(){if(-17/5==-3&&-17%5==-2&&17%-5==2&&(0b0101<<3|2)==42){return 42;}return 0;}",
            Some(42),
            "",
        ),
        (
            "int main(){return 9223372036854775807+1;}",
            None,
            "addition overflow",
        ),
        (
            "int main(){return -9223372036854775808-1;}",
            None,
            "subtraction overflow",
        ),
        (
            "int main(){return -9223372036854775808 * -1;}",
            None,
            "multiplication overflow",
        ),
        (
            "int main(){int m=-9223372036854775808;return -m;}",
            None,
            "negation overflow",
        ),
        (
            "int main(){return -9223372036854775808 / -1;}",
            None,
            "division overflow",
        ),
        (
            "int main(){return -9223372036854775808 % -1;}",
            None,
            "remainder overflow",
        ),
        ("int main(){return 1%0;}", None, "remainder by zero"),
        (
            "int main(){return 1 >> -1;}",
            None,
            "shift count out of range",
        ),
        ("int main(){return 1 << 63;}", None, "left shift overflow"),
        (
            "int main(){return 9223372036854775807 + (1/0);}",
            None,
            "division by zero",
        ),
        (
            "int recurse(int n){if(n==1000){return n;}return recurse(n+1);}int main(){return recurse(0);}",
            None,
            "call depth exceeded",
        ),
        (
            "int main(){loop {}}",
            None,
            "statement and loop budget exhausted",
        ),
    ];
    for (i, (program, expected, trap)) in cases.into_iter().enumerate() {
        let exe = dir.0.join(format!("direct-{i}"));
        fs::write(&main, program).unwrap();
        let built = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .env("RUSTC", dir.0.join("nonexistent-rustc"))
            .env("CARGO", dir.0.join("nonexistent-cargo"))
            .arg("build-direct")
            .arg(&main)
            .arg(&exe)
            .output()
            .unwrap();
        assert!(built.status.success(), "{program} {built:?}");
        assert_eq!(&fs::read(&exe).unwrap()[..4], b"\x7fELF");
        let direct = Command::new(&exe).output().unwrap();
        let reference = Command::new(env!("CARGO_BIN_EXE_dur-next"))
            .args(["run-deterministic", "--profile", "speed"])
            .arg(&main)
            .output()
            .unwrap();
        if let Some(value) = expected {
            assert!(reference.status.success(), "{program} {reference:?}");
            assert!(direct.status.success(), "{program} {direct:?}");
            assert_eq!(direct.stdout, format!("{value}\n").as_bytes(), "{program}");
            assert_eq!(direct.stdout, reference.stdout);
        } else {
            assert_eq!(direct.status.code(), Some(1), "{program} {direct:?}");
            assert_eq!(reference.status.code(), Some(1), "{program} {reference:?}");
            assert!(reference.stdout.is_empty() && direct.stdout.is_empty());
            let left = String::from_utf8_lossy(&direct.stderr);
            let right = String::from_utf8_lossy(&reference.stderr);
            assert!(left.contains(trap), "{program} {left}");
            assert_eq!(left.lines().find(|line| line.starts_with("DUR: ")), right.lines().find(|line| line.starts_with("DUR: ")), "{program}");
        }
    }
}
