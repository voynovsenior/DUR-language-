// Opt-in host capabilities. No ambient file paths or addresses come from DUR.
use super::{make_bytes, read_bytes, read_text, trap, Bytes, Text};
use cap_fs_ext::{FollowSymlinks, OpenOptionsFollowExt};
use cap_std::{
    ambient_authority,
    fs::{Dir, File, Metadata, OpenOptions},
};
use std::io::{self, ErrorKind, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::{
    atomic::{AtomicUsize, Ordering},
    OnceLock,
};
use std::time::{Duration, Instant};

const MAX_PAYLOAD: usize = 1024 * 1024;
const TCP_TIMEOUT: Duration = Duration::from_secs(3);
const STORAGE_CALL_LIMIT: usize = 256;
const TCP_CALL_LIMIT: usize = 64;
static STORAGE_LEFT: AtomicUsize = AtomicUsize::new(STORAGE_CALL_LIMIT);
static TCP_LEFT: AtomicUsize = AtomicUsize::new(TCP_CALL_LIMIT);

// A process-wide monotonically decreasing budget, including unsuccessful and
// already-existing operations. Charge before checking the host's environment.
fn claim(counter: &AtomicUsize, exhausted: &'static str) {
    let mut left = counter.load(Ordering::Relaxed);
    loop {
        let next = left.checked_sub(1).unwrap_or_else(|| trap(exhausted));
        match counter.compare_exchange_weak(left, next, Ordering::Relaxed, Ordering::Relaxed) {
            Ok(_) => return,
            Err(observed) => left = observed,
        }
    }
}

static STORE: OnceLock<Dir> = OnceLock::new();
static TCP_ADDR: OnceLock<SocketAddr> = OnceLock::new();

fn store() -> &'static Dir {
    STORE.get_or_init(|| {
        let path = std::env::var_os("DUR_STORAGE_ROOT")
            .filter(|value| !value.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| trap("storage capability disabled"));
        if !path.is_absolute() {
            trap("DUR_STORAGE_ROOT must name an absolute directory");
        }
        Dir::open_ambient_dir(path, ambient_authority())
            .unwrap_or_else(|_| trap("could not open configured storage directory"))
    })
}

fn valid_key(key: &str) -> bool {
    let edge = |b: u8| b.is_ascii_lowercase() || b.is_ascii_digit();
    let bytes = key.as_bytes();
    if bytes.is_empty()
        || bytes.len() > 64
        || !edge(bytes[0])
        || !edge(bytes[bytes.len() - 1])
        || key.contains("..")
        || !bytes
            .iter()
            .all(|&b| edge(b) || matches!(b, b'_' | b'-' | b'.'))
    {
        return false;
    }
    let stem = key.split('.').next().unwrap_or("");
    !matches!(stem, "con" | "prn" | "aux" | "nul")
        && !(stem.len() == 4
            && (stem.starts_with("com") || stem.starts_with("lpt"))
            && stem.as_bytes()[3].is_ascii_digit())
}

fn key(text: Text) -> String {
    let key = read_text(text);
    if !valid_key(&key) {
        trap("invalid storage key");
    }
    key
}

fn plain_file(meta: &Metadata) -> bool {
    if !meta.is_file() || meta.file_type().is_symlink() {
        return false;
    }
    #[cfg(unix)]
    {
        if cap_fs_ext::MetadataExt::nlink(meta) != 1 {
            return false;
        }
    }
    #[cfg(windows)]
    {
        use cap_std::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
        if meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
            return false;
        }
    }
    true
}

// Only the explicitly opened root is ambient. Files use a single validated
// component relative to that directory. Check before open to avoid opening
// special files unnecessarily, then check the actual open handle before I/O.
fn open_regular(dir: &Dir, name: &str) -> std::io::Result<Option<File>> {
    let reject = || io::Error::new(ErrorKind::InvalidData, "not a regular storage file");
    let meta = match dir.symlink_metadata(name) {
        Ok(meta) => meta,
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e),
    };
    if !plain_file(&meta) {
        return Err(reject());
    }
    let mut options = OpenOptions::new();
    options.read(true).follow(FollowSymlinks::No);
    #[cfg(unix)]
    {
        use cap_std::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NONBLOCK | libc::O_NOCTTY);
    }
    let file = dir.open_with(name, &options)?;
    let meta = file.metadata()?;
    if !plain_file(&meta) {
        return Err(reject());
    }
    // cap-fs-ext supports nlink on Windows from metadata of an *opened file*;
    // Windows directory-entry metadata alone cannot tell us the link count.
    #[cfg(windows)]
    if cap_fs_ext::MetadataExt::nlink(&meta) != 1 {
        return Err(reject());
    }
    Ok(Some(file))
}

fn open_key(text: Text) -> Option<File> {
    let dir = store();
    open_regular(dir, &key(text)).unwrap_or_else(|e| match e.kind() {
        ErrorKind::InvalidData => trap("storage key is not a regular file"),
        _ => trap("could not open storage key"),
    })
}

pub fn store_exists(text: Text) -> bool {
    claim(&STORAGE_LEFT, "storage call limit (256)");
    open_key(text).is_some()
}

pub fn store_read(text: Text) -> Bytes {
    claim(&STORAGE_LEFT, "storage call limit (256)");
    let file = open_key(text).unwrap_or_else(|| trap("storage key not found"));
    let meta = file
        .metadata()
        .unwrap_or_else(|_| trap("could not inspect storage file"));
    if meta.len() > MAX_PAYLOAD as u64 {
        trap("storage read exceeds 1 MiB");
    }
    let mut data = Vec::with_capacity(meta.len() as usize + 1);
    file.take((MAX_PAYLOAD + 1) as u64)
        .read_to_end(&mut data)
        .unwrap_or_else(|_| trap("could not read storage file"));
    if data.len() > MAX_PAYLOAD {
        trap("storage read exceeds 1 MiB");
    }
    make_bytes(data)
}

pub fn store_write_new(text: Text, bytes: Bytes) -> bool {
    claim(&STORAGE_LEFT, "storage call limit (256)");
    let dir = store();
    let name = key(text);
    let data = read_bytes(bytes);
    if data.len() > MAX_PAYLOAD {
        trap("storage write exceeds 1 MiB");
    }
    let mut options = OpenOptions::new();
    options
        .write(true)
        .create_new(true)
        .follow(FollowSymlinks::No);
    #[cfg(unix)]
    {
        use cap_std::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut file = match dir.open_with(&name, &options) {
        Ok(file) => file,
        Err(e) if e.kind() == ErrorKind::AlreadyExists => return false,
        Err(_) => trap("could not create storage file"),
    };
    // Create-only, *not* an atomic transaction. A crash or I/O error can
    // leave an incomplete new file; do not delete by name in a race.
    file.write_all(&data)
        .and_then(|_| file.sync_all())
        .unwrap_or_else(|_| trap("could not write storage file; new file may be incomplete"));
    true
}

fn endpoint() -> SocketAddr {
    *TCP_ADDR.get_or_init(|| {
        let value =
            std::env::var("DUR_NET_ADDR").unwrap_or_else(|_| trap("TCP capability disabled"));
        if value.is_empty() {
            trap("TCP capability disabled");
        }
        let addr = value
            .parse::<SocketAddr>()
            .unwrap_or_else(|_| trap("DUR_NET_ADDR must be a numeric IP address and port"));
        if addr.port() == 0
            || addr.ip().is_unspecified()
            || addr.ip().is_multicast()
            || matches!(addr.ip(), std::net::IpAddr::V4(ip) if ip.is_broadcast())
        {
            trap("DUR_NET_ADDR must be an explicit unicast address and nonzero port");
        }
        addr
    })
}

fn remaining(until: Instant) -> io::Result<Duration> {
    let duration = until.saturating_duration_since(Instant::now());
    if duration.is_zero() {
        Err(io::Error::new(
            ErrorKind::TimedOut,
            "TCP exchange deadline elapsed",
        ))
    } else {
        Ok(duration)
    }
}

fn send(stream: &mut TcpStream, mut data: &[u8], until: Instant) -> io::Result<()> {
    while !data.is_empty() {
        stream.set_write_timeout(Some(remaining(until)?))?;
        match stream.write(data) {
            Ok(0) => return Err(io::Error::from(ErrorKind::WriteZero)),
            Ok(written) => data = &data[written..],
            Err(e) if e.kind() == ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
    Ok(())
}

fn receive(stream: &mut TcpStream, mut data: &mut [u8], until: Instant) -> io::Result<()> {
    while !data.is_empty() {
        stream.set_read_timeout(Some(remaining(until)?))?;
        match stream.read(data) {
            Ok(0) => return Err(io::Error::from(ErrorKind::UnexpectedEof)),
            Ok(n) => data = &mut data[n..],
            Err(e) if e.kind() == ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
    Ok(())
}

fn exchange(addr: SocketAddr, request: &[u8], timeout: Duration) -> io::Result<Vec<u8>> {
    if request.len() > MAX_PAYLOAD {
        return Err(io::Error::new(
            ErrorKind::InvalidInput,
            "TCP request exceeds 1 MiB",
        ));
    }
    let until = Instant::now()
        .checked_add(timeout)
        .ok_or_else(|| io::Error::from(ErrorKind::InvalidInput))?;
    let mut stream = TcpStream::connect_timeout(&addr, remaining(until)?)?;
    let request_len =
        u32::try_from(request.len()).map_err(|_| io::Error::from(ErrorKind::InvalidInput))?;
    send(&mut stream, &request_len.to_be_bytes(), until)?;
    send(&mut stream, request, until)?;
    let mut header = [0; 4];
    receive(&mut stream, &mut header, until)?;
    let len = u32::from_be_bytes(header);
    if len > MAX_PAYLOAD as u32 {
        return Err(io::Error::new(
            ErrorKind::InvalidData,
            "TCP response exceeds 1 MiB",
        ));
    }
    let mut response = vec![0; len as usize];
    receive(&mut stream, &mut response, until)?;
    remaining(until)?;
    Ok(response)
}

pub fn tcp_exchange(bytes: Bytes) -> Bytes {
    claim(&TCP_LEFT, "TCP call limit (64)");
    let addr = endpoint();
    let request = read_bytes(bytes);
    if request.len() > MAX_PAYLOAD {
        trap("TCP request exceeds 1 MiB");
    }
    make_bytes(
        exchange(addr, &request, TCP_TIMEOUT).unwrap_or_else(|e| match e.kind() {
            ErrorKind::InvalidData => trap("TCP response exceeds 1 MiB"),
            ErrorKind::UnexpectedEof => trap("incomplete TCP response frame"),
            ErrorKind::TimedOut | ErrorKind::WouldBlock => trap("TCP exchange timed out"),
            _ => trap("TCP exchange failed"),
        }),
    )
}

#[cfg(test)]
mod io_tests {
    use super::super::text_literal;
    use super::*;
    use std::{
        fs,
        net::TcpListener,
        process::{Command, Output},
        thread,
    };

    fn child(case: &str, root: Option<&std::path::Path>) -> Output {
        let mut cmd = Command::new(std::env::current_exe().unwrap());
        cmd.arg("host_io_child_entry")
            .env("DUR_TEST_IO_CASE", case)
            .env_remove("DUR_STORAGE_ROOT")
            .env_remove("DUR_NET_ADDR");
        if let Some(root) = root {
            cmd.env("DUR_STORAGE_ROOT", root);
        }
        cmd.output().unwrap()
    }

    fn failed(out: Output, expected: &str) {
        let err = String::from_utf8_lossy(&out.stderr);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
        assert!(
            err.contains("DUR runtime error") && err.contains(expected),
            "{err}"
        );
    }

    #[test]
    fn host_io_child_entry() {
        match std::env::var("DUR_TEST_IO_CASE").as_deref() {
            Ok("store") => {
                let key = text_literal("round-trip.bin");
                assert!(!store_exists(key));
                assert!(store_write_new(key, make_bytes(vec![0, 255, 42])));
                assert!(!store_write_new(key, make_bytes(vec![6])));
                assert!(store_exists(key));
                assert_eq!(read_bytes(store_read(key)), [0, 255, 42]);
            }
            Ok("store-budget") => {
                let name = text_literal("unused");
                for _ in 0..STORAGE_CALL_LIMIT {
                    assert!(!store_exists(name));
                }
                store_read(name);
            }
            Ok("store-disabled") => {
                store_exists(text_literal("unused"));
            }
            Ok("net-disabled") => {
                tcp_exchange(make_bytes(Vec::new()));
            }
            Ok("nonregular") => {
                store_read(text_literal("entry"));
            }
            Ok("hard-exists") => {
                store_exists(text_literal("twonames"));
            }
            Ok("big") => {
                store_read(text_literal("large"));
            }
            Ok("net-budget") => {
                let (addr, listener) = listener();
                TCP_ADDR.set(addr).unwrap();
                thread::spawn(move || {
                    for _ in 0..TCP_CALL_LIMIT {
                        let (mut socket, _) = listener.accept().unwrap();
                        let mut header = [9; 4];
                        socket.read_exact(&mut header).unwrap();
                        assert_eq!(header, [0; 4]);
                        socket.write_all(&[0; 4]).unwrap();
                    }
                });
                let empty = make_bytes(Vec::new());
                for _ in 0..TCP_CALL_LIMIT {
                    assert!(read_bytes(tcp_exchange(empty)).is_empty());
                }
                tcp_exchange(empty);
            }
            _ => {}
        }
    }

    struct Temp(PathBuf);
    impl Temp {
        fn new() -> Temp {
            use std::time::{SystemTime, UNIX_EPOCH};
            for i in 0..10 {
                let t = SystemTime::now()
                    .duration_since(UNIX_EPOCH)
                    .unwrap()
                    .as_nanos();
                let dir = std::env::temp_dir()
                    .join(format!("dur-host-tests-{}-{t}-{i}", std::process::id()));
                match fs::create_dir(&dir) {
                    Ok(()) => return Temp(dir),
                    Err(e) if e.kind() == ErrorKind::AlreadyExists => continue,
                    Err(e) => panic!("temporary directory: {e}"),
                }
            }
            panic!("could not create a temporary directory");
        }
    }
    impl Drop for Temp {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn storage_roundtrip_quota_and_regular_files() {
        let temporary = Temp::new();
        let store = temporary.0.join("store");
        fs::create_dir(&store).unwrap();
        let out = child("store", Some(&store));
        assert!(out.status.success(), "{out:?}");
        assert_eq!(
            fs::read(store.join("round-trip.bin")).unwrap(),
            [0, 255, 42]
        );
        failed(
            child("store-budget", Some(&store)),
            "storage call limit (256)",
        );
        fs::File::create(store.join("large"))
            .unwrap()
            .set_len(MAX_PAYLOAD as u64 + 1)
            .unwrap();
        failed(child("big", Some(&store)), "exceeds 1 MiB");
        fs::create_dir(store.join("entry")).unwrap();
        failed(child("nonregular", Some(&store)), "not a regular file");
        let sample = temporary.0.join("sample");
        fs::write(&sample, b"test").unwrap();
        fs::hard_link(&sample, store.join("twonames")).unwrap();
        failed(child("hard-exists", Some(&store)), "not a regular file");
        #[cfg(unix)]
        {
            fs::remove_dir(store.join("entry")).unwrap();
            std::os::unix::fs::symlink(&sample, store.join("entry")).unwrap();
            failed(child("nonregular", Some(&store)), "not a regular file");
        }
    }

    #[test]
    fn capabilities_are_opt_in_and_keys_are_portable() {
        failed(child("store-disabled", None), "storage capability disabled");
        failed(child("net-disabled", None), "TCP capability disabled");
        for name in [
            "", ".", "../item", "a/b", "a\\b", "con.txt", "nul", "COM1", "a..b", "a.", "L",
        ] {
            assert!(!valid_key(name), "{name}");
        }
        assert!(valid_key("ledger-04.2_a"));
        assert!(valid_key(&"x".repeat(64)));
        assert!(!valid_key(&"x".repeat(65)));
    }

    fn listener() -> (SocketAddr, TcpListener) {
        let listener = TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, 0)).unwrap();
        (listener.local_addr().unwrap(), listener)
    }

    fn reply(frame: Vec<u8>, request: &[u8]) -> io::Result<Vec<u8>> {
        let (addr, listener) = listener();
        let expected = request.to_vec();
        let peer = thread::spawn(move || {
            let (mut socket, _) = listener.accept().unwrap();
            socket.set_read_timeout(Some(TCP_TIMEOUT)).unwrap();
            let mut header = [0; 4];
            socket.read_exact(&mut header).unwrap();
            assert_eq!(u32::from_be_bytes(header) as usize, expected.len());
            let mut data = vec![0; expected.len()];
            socket.read_exact(&mut data).unwrap();
            assert_eq!(data, expected);
            socket.write_all(&frame).unwrap();
        });
        let answer = exchange(addr, request, TCP_TIMEOUT);
        peer.join().unwrap();
        answer
    }

    #[test]
    fn loopback_binary_frame_and_error_bounds() {
        assert_eq!(reply(vec![0, 0, 0, 2, 255, 0], b"\0DUR").unwrap(), [255, 0]);
        assert_eq!(reply(vec![0; 4], b"").unwrap(), Vec::<u8>::new());
        assert_eq!(
            reply(((MAX_PAYLOAD + 1) as u32).to_be_bytes().to_vec(), b"")
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
        assert_eq!(
            reply(vec![0, 0, 0, 2, 1], b"").unwrap_err().kind(),
            ErrorKind::UnexpectedEof
        );
        assert_eq!(
            remaining(Instant::now()).unwrap_err().kind(),
            ErrorKind::TimedOut
        );
        // Request size is checked before any connection attempt.
        assert_eq!(
            exchange(
                SocketAddr::from(([127, 0, 0, 1], 1)),
                &vec![0; MAX_PAYLOAD + 1],
                TCP_TIMEOUT
            )
            .unwrap_err()
            .kind(),
            ErrorKind::InvalidInput
        );
    }

    #[test]
    fn exchange_times_out_on_partial_frame() {
        let (addr, listener) = listener();
        let peer = thread::spawn(move || {
            let (mut socket, _) = listener.accept().unwrap();
            // Every piece is separated by less than the exchange timeout, but
            // the complete reply takes longer than the one shared deadline.
            let mut request = [0; 4];
            socket.set_read_timeout(Some(TCP_TIMEOUT)).unwrap();
            socket.read_exact(&mut request).unwrap();
            let _ = socket.write_all(&[0, 0, 0, 4]);
            for b in 0..4 {
                thread::sleep(Duration::from_millis(40));
                if socket.write_all(&[b]).is_err() {
                    break;
                }
            }
        });
        let result = exchange(addr, b"", Duration::from_millis(105));
        peer.join().unwrap();
        let kind = result.unwrap_err().kind();
        assert!(
            matches!(kind, ErrorKind::TimedOut | ErrorKind::WouldBlock),
            "{kind}"
        );
    }

    #[test]
    fn tcp_quota_is_enforced_after_64_actual_requests() {
        failed(child("net-budget", None), "TCP call limit (64)");
    }
}
