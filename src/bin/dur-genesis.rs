#![forbid(unsafe_code)]
#[path = "support/genesis_cli.rs"]
mod genesis_cli;
fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if let Err(e) = genesis_cli::run(&args) {
        eprintln!("DUR Genesis: {e}");
        std::process::exit(1);
    }
}
