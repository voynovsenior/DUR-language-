#![forbid(unsafe_code)]
use durc::next::{check, check_deterministic};
use std::fs;
use std::io::{self, Read, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::process::Command;
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

struct Temp(PathBuf);
impl Temp {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let p = std::env::temp_dir().join(format!("dur-loopback-{}-{nonce}", std::process::id()));
        fs::create_dir(&p).unwrap();
        Self(p)
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

const GOOD: &str = r#"
int main(){
    match(tcp_loopback_cap()){
        Option::None=>{return 8;},
        Option::Some(peer)=>{
            BytesResult result=tcp_exchange_with(peer,bytes_from_utf8("ping"));
            if(!bytes_result_ok(result)){return 9;}
            return bytes_get(bytes_result_or(result,bytes_from_utf8("")),0);
        }
    }
}
"#;

#[test]
fn explicit_loopback_token_reaches_only_the_tested_local_peer() {
    assert!(check(GOOD).is_ok(), "{:?}", check(GOOD));
    assert!(check_deterministic(GOOD).is_err());
    let dir = Temp::new();
    let main = dir.0.join("main.dur");
    let exe = dir.0.join(format!("local{}", std::env::consts::EXE_SUFFIX));
    fs::write(&main, GOOD).unwrap();
    let build = Command::new(env!("CARGO_BIN_EXE_dur-next"))
        .arg("build")
        .arg(&main)
        .arg(&exe)
        .output()
        .unwrap();
    assert!(build.status.success(), "{build:?}");
    let missing = Command::new(&exe)
        .env_remove("DUR_NET_ADDR")
        .output()
        .unwrap();
    assert!(missing.status.success(), "{missing:?}");
    assert_eq!(
        String::from_utf8_lossy(&missing.stdout).replace("\r\n", "\n"),
        "8\n"
    );

    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    listener.set_nonblocking(true).unwrap();
    let worker = thread::spawn(move || {
        let until = Instant::now() + Duration::from_secs(8);
        let mut connection = loop {
            match listener.accept() {
                Ok((connection, _)) => break connection,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock && Instant::now() < until => {
                    thread::sleep(Duration::from_millis(5))
                }
                Err(e) => panic!("local test listener did not receive exchange: {e}"),
            }
        };
        connection.set_nonblocking(false).unwrap();
        connection
            .set_read_timeout(Some(Duration::from_secs(3)))
            .unwrap();
        connection
            .set_write_timeout(Some(Duration::from_secs(3)))
            .unwrap();
        let mut frame = [0u8; 8];
        connection.read_exact(&mut frame).unwrap();
        assert_eq!(&frame, b"\0\0\0\x04ping");
        connection.write_all(b"\0\0\0\x01\x2a").unwrap();
    });
    let enabled = Command::new(&exe)
        .env("DUR_NET_ADDR", address.to_string())
        .output()
        .unwrap();
    worker.join().unwrap();
    assert!(enabled.status.success(), "{enabled:?}");
    assert_eq!(
        String::from_utf8_lossy(&enabled.stdout).replace("\r\n", "\n"),
        "42\n"
    );
    assert!(enabled.stderr.is_empty(), "{enabled:?}");
}

#[test]
fn the_token_cannot_be_forged_and_its_operations_are_effectful() {
    for (input, message) in [
        (
            "int main(){LoopbackTcpCap peer=0;return 0;}",
            "initializer peer",
        ),
        (
            "int main(){BytesResult r=tcp_exchange_with(bytes_from_utf8(\"not a token\"),bytes_from_utf8(\"x\"));return 0;}",
            "tcp_exchange_with argument 1",
        ),
        (
            "pure Option<LoopbackTcpCap> f(){return tcp_loopback_cap();}int main(){return 0;}",
            "loopback TCP authority acquisition",
        ),
        (
            "pure BytesResult f(LoopbackTcpCap cap){return tcp_exchange_with(cap,bytes_from_utf8(\"x\"));}int main(){return 0;}",
            "loopback network I/O",
        ),
    ] {
        let error = check(input).unwrap_err();
        assert!(error.contains(message), "{error:?} lacked {message:?}");
    }
}
