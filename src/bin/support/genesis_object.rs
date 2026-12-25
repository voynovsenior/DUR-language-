//! Explicit, pinned LLVM object emission. The supplied compiler is caller-trusted.
//! Neither the object nor any generated code is executed.
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc,
    },
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
const MAX_TOOL: u64 = 256 * 1024 * 1024;
const MAX_IR: usize = 16 * 1024 * 1024;
const MAX_OBJECT: usize = 32 * 1024 * 1024;
const MAX_DIAGNOSTIC: u64 = 64 * 1024;
static SEQ: AtomicU64 = AtomicU64::new(0);
struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}
fn scratch() -> Result<Scratch, String> {
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_nanos();
    for _ in 0..32 {
        let path = std::env::temp_dir().join(format!(
            "dur-object-{}-{}-{}",
            std::process::id(),
            stamp,
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        let builder = fs::DirBuilder::new();
        #[cfg(unix)]
        let builder = {
            use std::os::unix::fs::DirBuilderExt;
            let mut builder = builder;
            builder.mode(0o700);
            builder
        };
        match builder.create(&path) {
            Ok(()) => return Ok(Scratch(path)),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e.to_string()),
        }
    }
    Err("Turbo object: cannot allocate private scratch directory".into())
}
fn pin_valid(pin: &str) -> bool {
    pin.len() == 64
        && pin
            .bytes()
            .all(|b| b.is_ascii_digit() || matches!(b, b'a'..=b'f'))
}
fn tool_snapshot(src: &Path, dest: &Path, pin: &str) -> Result<(), String> {
    if !src.is_absolute() {
        return Err("Turbo object: --llc requires absolute trusted executable path".into());
    }
    if !pin_valid(pin) {
        return Err("Turbo object: exact lowercase SHA256 required".into());
    }
    let mut input = fs::File::open(src).map_err(|e| e.to_string())?;
    let meta = input.metadata().map_err(|e| e.to_string())?;
    if !meta.is_file() || meta.len() == 0 || meta.len() > MAX_TOOL {
        return Err("Turbo object: bounded regular LLC executable required".into());
    }
    let mut output = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(dest)
        .map_err(|e| e.to_string())?;
    let mut digest = Sha256::new();
    let mut total = 0u64;
    let mut buf = [0u8; 65536];
    loop {
        let n = input.read(&mut buf).map_err(|e| e.to_string())?;
        if n == 0 {
            break;
        }
        total = total
            .checked_add(n as u64)
            .ok_or("Turbo object: tool length overflow")?;
        if total > MAX_TOOL {
            return Err("Turbo object: tool growth exceeds bound".into());
        }
        digest.update(&buf[..n]);
        output.write_all(&buf[..n]).map_err(|e| e.to_string())?;
    }
    if total != meta.len() || format!("{:x}", digest.finalize()) != pin {
        return Err("Turbo object: pinned LLC SHA256 mismatch".into());
    }
    drop(output);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(dest, fs::Permissions::from_mode(0o500)).map_err(|e| e.to_string())?;
    }
    Ok(())
}
fn image_ok(bytes: &[u8], target: &str) -> bool {
    fn word(b: &[u8], i: usize) -> Option<u32> {
        Some(u32::from_le_bytes(b.get(i..i + 4)?.try_into().ok()?))
    }
    fn half(b: &[u8], i: usize) -> Option<u16> {
        Some(u16::from_le_bytes(b.get(i..i + 2)?.try_into().ok()?))
    }
    match target {
        "x86_64-linux" | "arm64-linux" => {
            bytes.len() >= 64
                && bytes.get(..4) == Some(b"\x7fELF")
                && bytes.get(4..7) == Some(&[2, 1, 1])
                && half(bytes, 16) == Some(1)
                && half(bytes, 18) == Some(if target == "x86_64-linux" { 62 } else { 183 })
                && word(bytes, 20) == Some(1)
        }
        "arm64-macos" => {
            bytes.len() >= 32
                && word(bytes, 0) == Some(0xfeedfacf)
                && word(bytes, 4) == Some(0x0100000c)
                && word(bytes, 12) == Some(1)
        }
        _ => false,
    }
}
fn bounded_child(exe: &Path, ir: &Path, obj: &Path, work: &Path) -> Result<(), String> {
    let mut child = Command::new(exe)
        .arg("-filetype=obj")
        .arg("-O=2")
        .arg("-o")
        .arg(obj)
        .arg(ir)
        .current_dir(work)
        .env_clear()
        .env("LANG", "C")
        .env("LC_ALL", "C")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("Turbo object: cannot launch pinned LLC: {e}"))?;
    let err = child
        .stderr
        .take()
        .ok_or("Turbo object: missing diagnostic pipe")?;
    let (send, receive) = mpsc::sync_channel(1);
    thread::spawn(move || {
        let mut b = Vec::new();
        let result = err.take(MAX_DIAGNOSTIC + 1).read_to_end(&mut b).map(|_| b);
        let _ = send.send(result);
    });
    let start = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break Ok(s),
            Ok(None) if start.elapsed() < Duration::from_secs(30) => {
                thread::sleep(Duration::from_millis(10))
            }
            Ok(None) => {
                let _ = child.kill();
                let _ = child.wait();
                break Err("Turbo object: LLC deadline exceeded".to_owned());
            }
            Err(e) => {
                let _ = child.kill();
                let _ = child.wait();
                break Err(e.to_string());
            }
        }
    };
    let status = status?;
    // Never block on an inherited pipe after the direct child has exited.
    // This is a deadline on our reader, not process-tree containment.
    let diagnostic = receive
        .recv_timeout(Duration::from_secs(2))
        .map_err(|_| "Turbo object: LLVM diagnostic reader deadline exceeded")?
        .map_err(|e| e.to_string())?;
    if diagnostic.len() as u64 > MAX_DIAGNOSTIC {
        return Err("Turbo object: LLVM diagnostic exceeds bound".into());
    }
    if !status.success() {
        return Err(format!(
            "Turbo object: LLC failed: {}",
            String::from_utf8_lossy(&diagnostic)
        ));
    }
    Ok(())
}
/// Emit from validated compiler IR, run only the explicitly pinned tool snapshot, and
/// publish one new relocatable object after architecture/framing check.
pub fn emit(ir: &str, target: &str, llc: &Path, pin: &str, out: &Path) -> Result<String, String> {
    if ir.len() > MAX_IR {
        return Err("Turbo object: LLVM IR exceeds bound".into());
    }
    if out.extension().and_then(|s| s.to_str()) != Some("o") {
        return Err("Turbo object: output must end in .o".into());
    }
    if out.exists() || fs::symlink_metadata(out).is_ok() {
        return Err("Turbo object: output already exists".into());
    }
    let scratch = scratch()?;
    let root = fs::canonicalize(&scratch.0).map_err(|e| e.to_string())?;
    let exe = root.join(if cfg!(windows) { "llc.exe" } else { "llc" });
    let input = root.join("input.ll");
    let obj = root.join("artifact.o");
    tool_snapshot(llc, &exe, pin)?;
    fs::write(&input, ir).map_err(|e| e.to_string())?;
    bounded_child(&exe, &input, &obj, &root)?;
    let meta = fs::symlink_metadata(&obj).map_err(|e| e.to_string())?;
    if !meta.file_type().is_file() || meta.len() == 0 || meta.len() > MAX_OBJECT as u64 {
        return Err("Turbo object: bounded regular object required".into());
    }
    let mut bytes = Vec::new();
    fs::File::open(&obj)
        .map_err(|e| e.to_string())?
        .take((MAX_OBJECT + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > MAX_OBJECT || bytes.len() as u64 != meta.len() || !image_ok(&bytes, target) {
        return Err("Turbo object: wrong object format/architecture or size".into());
    }
    let mut file = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(out)
        .map_err(|e| e.to_string())?;
    file.write_all(&bytes).map_err(|e| e.to_string())?;
    file.sync_all().map_err(|e| e.to_string())?;
    Ok(format!(
        r#"{{"profile":"genesis-typed-native-object-v1","target":"{target}","llc_sha256":"{pin}","ir_sha256":"{:x}","object_sha256":"{:x}","object_bytes":{},"executed":false,"certified":false}}"#,
        Sha256::digest(ir),
        Sha256::digest(&bytes),
        bytes.len()
    ) + "\n")
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn headers_require_relocatable_and_exact_machine() {
        let mut elf = vec![0; 64];
        elf[..7].copy_from_slice(b"\x7fELF\x02\x01\x01");
        elf[16] = 1;
        elf[18] = 62;
        elf[20] = 1;
        assert!(image_ok(&elf, "x86_64-linux"));
        assert!(!image_ok(&elf, "arm64-linux"));
        elf[18] = 183;
        assert!(image_ok(&elf, "arm64-linux"));
        elf[16] = 2;
        assert!(!image_ok(&elf, "arm64-linux"));
        let mut m = vec![0; 32];
        m[..4].copy_from_slice(&0xfeedfacfu32.to_le_bytes());
        m[4..8].copy_from_slice(&0x0100000cu32.to_le_bytes());
        m[12] = 1;
        assert!(image_ok(&m, "arm64-macos"));
        m[12] = 2;
        assert!(!image_ok(&m, "arm64-macos"));
    }
}
