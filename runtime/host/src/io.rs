// Opt-in host capabilities. No ambient file paths or addresses come from DUR.
use super::results::{
    bytes_fail, bytes_succeed, int_result_from_io, BytesResult, IntResult, DENIED, INVALID_INPUT, IO, LIMIT,
    NOT_FOUND, TIMEOUT,
};
use super::{make_bytes, make_text, read_bytes, trap, with_text, Bytes, Text};
use cap_fs_ext::{FollowSymlinks, OpenOptionsFollowExt};
use cap_std::{
    ambient_authority,
    fs::{Dir, File, Metadata, OpenOptions},
};
use std::cell::{OnceCell, RefCell};
use std::ffi::OsString;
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

const ARG_COUNT_LIMIT: usize = 64;
const ARG_BYTES_LIMIT: usize = 4096;
const TOTAL_ARG_BYTES_LIMIT: usize = 65_536;

struct Argument {
    value: String,
    handle: Option<Text>,
}

fn capture_arguments(args: impl IntoIterator<Item = OsString>) -> Option<Vec<Argument>> {
    let mut total = 0usize;
    let mut result = Vec::new();
    for arg in args {
        if result.len() == ARG_COUNT_LIMIT || arg.len() > ARG_BYTES_LIMIT {
            return None;
        }
        let value = arg.into_string().ok()?;
        total += value.len();
        if total > TOTAL_ARG_BYTES_LIMIT {
            return None;
        }
        result.push(Argument { value, handle: None });
    }
    Some(result)
}

thread_local! {
    static ARGUMENTS: OnceCell<Option<RefCell<Vec<Argument>>>> = const { OnceCell::new() };
}

fn with_arguments<T>(f: impl FnOnce(&RefCell<Vec<Argument>>) -> Option<T>) -> Option<T> {
    ARGUMENTS.with(|snapshot| {
        let args = snapshot
            .get_or_init(|| capture_arguments(std::env::args_os().skip(1)).map(RefCell::new));
        f(args.as_ref()?)
    })
}

pub fn arg_count() -> Option<i64> {
    with_arguments(|args| Some(args.borrow().len() as i64))
}

pub fn arg_text(index: i64) -> Option<Text> {
    let index = usize::try_from(index).ok()?;
    with_arguments(|args| {
        let mut args = args.borrow_mut();
        let arg = args.get_mut(index)?;
        let handle = *arg.handle.get_or_insert_with(|| make_text(std::mem::take(&mut arg.value)));
        Some(handle)
    })
}

#[derive(Clone, Copy, Debug)]
struct IoFailure {
    code: i64,
    diagnostic: &'static str,
}

const fn failure(code: i64, diagnostic: &'static str) -> IoFailure {
    IoFailure { code, diagnostic }
}

fn legacy<T>(result: Result<T, IoFailure>) -> T {
    result.unwrap_or_else(|error| trap(error.diagnostic))
}

fn recover_bytes(result: Result<Vec<u8>, IoFailure>) -> BytesResult {
    match result {
        // The shared Bytes arena still traps if its global allocation quota
        // is exhausted, even when the I/O itself succeeded.
        Ok(data) => bytes_succeed(make_bytes(data)),
        Err(error) => bytes_fail(error.code),
    }
}

// A process-wide monotonically decreasing budget, including unsuccessful and
// already-existing operations. Charge before checking the host's environment.
fn claim(counter: &AtomicUsize, exhausted: &'static str) -> Result<(), IoFailure> {
    let mut left = counter.load(Ordering::Relaxed);
    loop {
        let next = left
            .checked_sub(1)
            .ok_or_else(|| failure(LIMIT, exhausted))?;
        match counter.compare_exchange_weak(left, next, Ordering::Relaxed, Ordering::Relaxed) {
            Ok(_) => return Ok(()),
            Err(observed) => left = observed,
        }
    }
}

static STORE: OnceLock<Result<Dir, IoFailure>> = OnceLock::new();
static TCP_ADDR: OnceLock<Result<SocketAddr, IoFailure>> = OnceLock::new();

fn store() -> Result<&'static Dir, IoFailure> {
    STORE
        .get_or_init(|| {
            let path = std::env::var_os("DUR_STORAGE_ROOT")
                .filter(|value| !value.is_empty())
                .map(PathBuf::from)
                .ok_or_else(|| failure(DENIED, "storage capability disabled"))?;
            if !path.is_absolute() {
                return Err(failure(
                    DENIED,
                    "DUR_STORAGE_ROOT must name an absolute directory",
                ));
            }
            Dir::open_ambient_dir(path, ambient_authority())
                .map_err(|e| fs_error(e, "could not open configured storage directory", IO))
        })
        .as_ref()
        .map_err(|&e| e)
}

fn fs_error(e: io::Error, text: &'static str, missing_code: i64) -> IoFailure {
    let code = match e.kind() {
        ErrorKind::PermissionDenied => DENIED,
        ErrorKind::NotFound => missing_code,
        _ => IO,
    };
    failure(code, text)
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

fn key(text: Text) -> Result<String, IoFailure> {
    with_text(text, |name| {
        if !valid_key(name) {
            return Err(failure(INVALID_INPUT, "invalid storage key"));
        }
        Ok(name.to_owned())
    })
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

fn open_key_in(dir: &Dir, text: Text) -> Result<Option<File>, IoFailure> {
    open_regular(dir, &key(text)?).map_err(|e| match e.kind() {
        ErrorKind::InvalidData => failure(DENIED, "storage key is not a regular file"),
        _ => fs_error(e, "could not open storage key", NOT_FOUND),
    })
}

pub fn store_exists(text: Text) -> bool {
    legacy(claim(&STORAGE_LEFT, "storage call limit (256)"));
    legacy(store().and_then(|dir| open_key_in(dir, text))).is_some()
}

fn read_storage(text: Text) -> Result<Vec<u8>, IoFailure> {
    claim(&STORAGE_LEFT, "storage call limit (256)")?;
    read_storage_in(store()?, text)
}

fn opened_storage_file(dir: &Dir, text: Text) -> Result<File, IoFailure> {
    open_key_in(dir, text)?.ok_or_else(|| failure(NOT_FOUND, "storage key not found"))
}

fn bounded_storage_len(file: &File) -> Result<usize, IoFailure> {
    let len = file
        .metadata()
        .map_err(|e| fs_error(e, "could not inspect storage file", NOT_FOUND))?
        .len();
    if len > MAX_PAYLOAD as u64 {
        return Err(failure(LIMIT, "storage read exceeds 1 MiB"));
    }
    Ok(len as usize)
}

fn read_storage_in(dir: &Dir, text: Text) -> Result<Vec<u8>, IoFailure> {
    let file = opened_storage_file(dir, text)?;
    let len = bounded_storage_len(&file)?;
    let mut data = Vec::with_capacity(len + 1);
    file.take((MAX_PAYLOAD + 1) as u64)
        .read_to_end(&mut data)
        .map_err(|e| fs_error(e, "could not read storage file", NOT_FOUND))?;
    if data.len() > MAX_PAYLOAD {
        return Err(failure(LIMIT, "storage read exceeds 1 MiB"));
    }
    Ok(data)
}

pub fn store_read(text: Text) -> Bytes {
    make_bytes(legacy(read_storage(text)))
}

pub fn try_store_read(text: Text) -> BytesResult {
    recover_bytes(read_storage(text))
}

/// Opaque read-only authority branded by the host. A program cannot choose
/// the directory, construct a token, or use one for a storage write.
#[derive(Clone, Copy)]
pub struct StorageReadCap {
    directory: &'static Dir,
    _thread: std::marker::PhantomData<std::rc::Rc<()>>,
}

pub fn storage_read_cap() -> Option<StorageReadCap> {
    store().ok().map(|directory| StorageReadCap {
        directory,
        _thread: std::marker::PhantomData,
    })
}

pub fn storage_read_with(capability: StorageReadCap, text: Text) -> BytesResult {
    recover_bytes(
        claim(&STORAGE_LEFT, "storage call limit (256)")
            .and_then(|()| read_storage_in(capability.directory, text)),
    )
}

pub fn storage_len_with(capability: StorageReadCap, text: Text) -> IntResult {
    int_result_from_io(
        claim(&STORAGE_LEFT, "storage call limit (256)")
            .and_then(|()| opened_storage_file(capability.directory, text))
            .and_then(|file| bounded_storage_len(&file))
            .map(|len| len as i64)
            .map_err(|failure| failure.code),
    )
}

pub fn store_write_new(text: Text, bytes: Bytes) -> bool {
    legacy(claim(&STORAGE_LEFT, "storage call limit (256)"));
    let dir = legacy(store());
    let name = legacy(key(text));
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

fn endpoint() -> Result<SocketAddr, IoFailure> {
    *TCP_ADDR.get_or_init(|| {
        let disabled = || failure(DENIED, "TCP capability disabled");
        let value = std::env::var("DUR_NET_ADDR").map_err(|_| disabled())?;
        if value.is_empty() {
            return Err(disabled());
        }
        let addr = value
            .parse::<SocketAddr>()
            .map_err(|_| failure(DENIED, "DUR_NET_ADDR must be a numeric IP address and port"))?;
        if addr.port() == 0
            || addr.ip().is_unspecified()
            || addr.ip().is_multicast()
            || matches!(addr.ip(), std::net::IpAddr::V4(ip) if ip.is_broadcast())
        {
            return Err(failure(
                DENIED,
                "DUR_NET_ADDR must be an explicit unicast address and nonzero port",
            ));
        }
        Ok(addr)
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

fn tcp_error(e: io::Error) -> IoFailure {
    match e.kind() {
        ErrorKind::InvalidData => failure(LIMIT, "TCP response exceeds 1 MiB"),
        ErrorKind::UnexpectedEof => failure(IO, "incomplete TCP response frame"),
        ErrorKind::TimedOut | ErrorKind::WouldBlock => failure(TIMEOUT, "TCP exchange timed out"),
        ErrorKind::PermissionDenied => failure(DENIED, "TCP exchange failed"),
        _ => failure(IO, "TCP exchange failed"),
    }
}

fn send_receive(bytes: Bytes) -> Result<Vec<u8>, IoFailure> {
    claim(&TCP_LEFT, "TCP call limit (64)")?;
    send_receive_at(endpoint()?, bytes)
}

fn send_receive_at(addr: SocketAddr, bytes: Bytes) -> Result<Vec<u8>, IoFailure> {
    let request = read_bytes(bytes);
    if request.len() > MAX_PAYLOAD {
        return Err(failure(LIMIT, "TCP request exceeds 1 MiB"));
    }
    exchange(addr, &request, TCP_TIMEOUT).map_err(tcp_error)
}

/// Opaque thread-local authority to the configured actual loopback peer only.
#[derive(Clone, Copy)]
pub struct LoopbackTcpCap {
    peer: SocketAddr,
    _thread: std::marker::PhantomData<std::rc::Rc<()>>,
}

fn loopback_authority(peer: SocketAddr) -> Option<LoopbackTcpCap> {
    (peer.port() != 0 && peer.ip().is_loopback()).then_some(LoopbackTcpCap {
        peer,
        _thread: std::marker::PhantomData,
    })
}

pub fn tcp_loopback_cap() -> Option<LoopbackTcpCap> {
    endpoint().ok().and_then(loopback_authority)
}

pub fn tcp_exchange_with(capability: LoopbackTcpCap, bytes: Bytes) -> BytesResult {
    recover_bytes(
        claim(&TCP_LEFT, "TCP call limit (64)")
            .and_then(|()| send_receive_at(capability.peer, bytes)),
    )
}

pub fn tcp_exchange(bytes: Bytes) -> Bytes {
    make_bytes(legacy(send_receive(bytes)))
}

pub fn try_tcp_exchange(bytes: Bytes) -> BytesResult {
    recover_bytes(send_receive(bytes))
}

#[cfg(test)]
mod io_tests {
    use super::super::results::{bytes_result_code, bytes_result_ok, bytes_result_or};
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
    fn loopback_authority_denies_other_addresses_without_opening_a_socket() {
        for addr in ["127.0.0.1:42", "[::1]:42"] {
            assert!(loopback_authority(addr.parse().unwrap()).is_some(), "{addr}");
        }
        for addr in ["192.0.2.1:42", "0.0.0.0:42", "127.0.0.1:0", "[::ffff:127.0.0.1]:42"] {
            assert!(loopback_authority(addr.parse().unwrap()).is_none(), "{addr}");
        }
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
            Ok("recover-disabled") => {
                let key = text_literal("unused");
                let empty = make_bytes(Vec::new());
                assert_eq!(bytes_result_code(try_store_read(key)), DENIED);
                assert_eq!(bytes_result_code(try_tcp_exchange(empty)), DENIED);
                for _ in 1..TCP_CALL_LIMIT {
                    assert_eq!(bytes_result_code(try_tcp_exchange(empty)), DENIED);
                }
                assert_eq!(bytes_result_code(try_tcp_exchange(empty)), LIMIT);
            }
            Ok("recover-storage") => {
                let expect = |name, code| {
                    let result = try_store_read(text_literal(name));
                    assert_eq!(bytes_result_code(result), code);
                    assert_eq!(bytes_result_ok(result), code == 0);
                    result
                };
                let fallback = make_bytes(vec![9]);
                assert_eq!(
                    read_bytes(bytes_result_or(expect("round-trip.bin", 0), fallback)),
                    [0, 255, 42]
                );
                let missing = expect("missing", NOT_FOUND);
                assert_eq!(bytes_result_or(missing, fallback), fallback);
                expect("../entry", INVALID_INPUT);
                expect("large", LIMIT);
                expect("entry", DENIED);
                for _ in 5..STORAGE_CALL_LIMIT {
                    expect("missing", NOT_FOUND);
                }
                expect("missing", LIMIT);
            }
            Ok("recover-tcp") => {
                let (addr, listener) = listener();
                TCP_ADDR.set(Ok(addr)).unwrap();
                let peer = thread::spawn(move || {
                    for response in [
                        vec![0, 0, 0, 2, 255, 42],
                        ((MAX_PAYLOAD + 1) as u32).to_be_bytes().to_vec(),
                        vec![0, 0, 0, 2, 1],
                    ] {
                        let (mut socket, _) = listener.accept().unwrap();
                        socket.set_read_timeout(Some(TCP_TIMEOUT)).unwrap();
                        let mut header = [9; 4];
                        socket.read_exact(&mut header).unwrap();
                        assert_eq!(header, [0; 4]);
                        socket.write_all(&response).unwrap();
                    }
                });
                let empty = make_bytes(Vec::new());
                let good = try_tcp_exchange(empty);
                assert!(bytes_result_ok(good));
                assert_eq!(read_bytes(bytes_result_or(good, empty)), [255, 42]);
                assert_eq!(bytes_result_code(try_tcp_exchange(empty)), LIMIT);
                assert_eq!(bytes_result_code(try_tcp_exchange(empty)), IO);
                peer.join().unwrap();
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
                TCP_ADDR.set(Ok(addr)).unwrap();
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
    fn recoverable_io_returns_codes_and_respects_capability_budgets() {
        let temp = Temp::new();
        fs::write(temp.0.join("round-trip.bin"), [0, 255, 42]).unwrap();
        fs::create_dir(temp.0.join("entry")).unwrap();
        fs::File::create(temp.0.join("large"))
            .unwrap()
            .set_len(MAX_PAYLOAD as u64 + 1)
            .unwrap();

        for (case, root) in [
            ("recover-storage", Some(temp.0.as_path())),
            ("recover-disabled", None),
            ("recover-tcp", None),
        ] {
            let out = child(case, root);
            assert!(out.status.success(), "{out:?}");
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
        let err = result.unwrap_err();
        let kind = err.kind();
        assert_eq!(tcp_error(err).code, TIMEOUT);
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
