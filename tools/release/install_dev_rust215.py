"""Install the candidate's exact Rust pin for dev reproducibility, retrying DNS only."""
import subprocess
import sys
import time

from repro214 import PIN


def install(rustup=("rustup",), sleep=time.sleep):
    # Keep certificate, integrity, local setup and unavailable-version failures final.
    command = [*rustup, "toolchain", "install", PIN, "--profile", "minimal"]
    for delay in (2, 4, None):
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace", timeout=240)
        print(result.stdout, end="", flush=True)
        if result.returncode == 0:
            return 0
        lines = result.stdout.lower().splitlines()
        dns_error = any(line.startswith("error:") and "could not download file" in line
                        and "dns error: failed to lookup address information" in line for line in lines)
        if not dns_error or delay is None:
            return result.returncode
        print(f"Rust download DNS failure; retrying the same pin in {delay}s.", flush=True)
        sleep(delay)


if __name__ == "__main__":
    try:
        sys.exit(install())
    except (OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"Rust installation failed: {exc}")
