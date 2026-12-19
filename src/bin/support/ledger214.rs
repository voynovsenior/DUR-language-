//! Explicit file I/O around the pure deterministic ledger reference profile.
use durc::ledger::{self, MAX_BATCH_BYTES, MAX_STATE_BYTES};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Read, Write},
    path::{Path, PathBuf},
};

fn bounded_read(path: &Path, max: usize) -> io::Result<Vec<u8>> {
    let bad_path = || {
        io::Error::new(
            io::ErrorKind::InvalidInput,
            "expected a regular ledger input file",
        )
    };
    if !fs::symlink_metadata(path)?.is_file() {
        return Err(bad_path());
    }
    let file = File::open(path)?;
    if !file.metadata()?.is_file() {
        return Err(bad_path());
    }
    let mut bytes = Vec::new();
    // An extra byte is enough to make an oversized wire input fail with
    // the same code as an oversized library input.
    file.take(max as u64 + 1).read_to_end(&mut bytes)?;
    Ok(bytes)
}

struct Staged(PathBuf);

impl Drop for Staged {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

fn stage(parent: &Path, output_name: &str) -> io::Result<(Staged, File)> {
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    for i in 0..1024_u16 {
        let name = format!(".dur-ledger-{}-{i}.tmp", std::process::id());
        // Also skip direct spellings that normalize to the same filename on
        // case-insensitive filesystems. Callers use a stable directory.
        if name.eq_ignore_ascii_case(output_name.trim_end_matches(['.', ' '])) {
            continue;
        }
        let path = parent.join(name);
        match options.open(&path) {
            Ok(file) => return Ok((Staged(path), file)),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
            Err(e) => return Err(e),
        }
    }
    Err(io::Error::other("could not reserve ledger output staging"))
}

fn publish(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let output_name = path.file_name().ok_or_else(|| {
        io::Error::new(io::ErrorKind::InvalidInput, "expected ledger output file")
    })?;
    // Same-directory staging ensures the final link is on the same filesystem.
    // hard_link fails if the destination already exists. Readers of the explicit
    // destination can see the full old file or the full new snapshot, never a prefix.
    let directory = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let (staged, mut file) = stage(directory, &output_name.to_string_lossy())?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    fs::hard_link(&staged.0, path)
}

pub(super) fn replay(
    state: &str,
    batch: &str,
    output: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let initial = bounded_read(Path::new(state), MAX_STATE_BYTES)?;
    let mut state = ledger::State::decode(&initial)?;
    let operations = bounded_read(Path::new(batch), MAX_BATCH_BYTES)?;
    state.apply_batch(&ledger::Batch::decode(&operations)?)?;
    publish(Path::new(output), &state.encode())?;
    // A disconnected stdout cannot undo a completed publication.
    let _ = io::stdout().lock().write_all(b"OK\n");
    Ok(())
}
