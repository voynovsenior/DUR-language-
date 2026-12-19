//! Generate the isolated scalar C ABI boundary. The consumer crate itself
//! remains safe Rust and sees only bounded typed Rust wrapper calls.
use super::{Signature, Ty};
use crate::next::c_abi;
use std::fmt::Write as _;

const PREAMBLE: &str = r#"#![deny(unsafe_code)]
#![cfg(all(target_endian = "little", any(
    all(target_os = "linux", any(target_arch = "x86_64", target_arch = "aarch64"), target_env = "gnu"),
    all(target_os = "macos", any(target_arch = "aarch64", target_arch = "x86_64")),
    all(target_os = "windows", target_arch = "x86_64", target_env = "msvc")
)))]
#[allow(unsafe_code)]
mod boundary {
    #[repr(C)]
    struct ProviderResult { value: i64, status: i64 }
"#;

pub(super) fn start() -> String {
    use c_abi::{RESULT_ALIGN, RESULT_SIZE, STATUS_OFFSET, VALUE_OFFSET};
    let mut rust = PREAMBLE.to_owned();
    writeln!(rust, "    const _: () = {{\n        assert!(core::mem::size_of::<ProviderResult>() == {RESULT_SIZE});\n        assert!(core::mem::align_of::<ProviderResult>() == {RESULT_ALIGN});\n        assert!(core::mem::offset_of!(ProviderResult, value) == {VALUE_OFFSET});\n        assert!(core::mem::offset_of!(ProviderResult, status) == {STATUS_OFFSET});\n    }};").unwrap();
    rust
}

pub(super) fn finish(mut bridge: String) -> String {
    bridge.push_str("}\npub use boundary::*;\n");
    bridge
}

fn ty(kind: Ty, wire: bool) -> &'static str {
    match kind {
        Ty::Int => "i64",
        Ty::Bool if wire => "u8",
        Ty::Bool => "bool",
        _ => unreachable!("provider ABI supports verified scalar signatures only"),
    }
}

fn params(sig: &Signature, wire: bool) -> String {
    sig.params
        .iter()
        .enumerate()
        .map(|(i, &kind)| format!("arg{i}: {}", ty(kind, wire)))
        .collect::<Vec<_>>()
        .join(", ")
}

pub(super) fn function(
    consumer: &mut String,
    bridge: &mut String,
    id: usize,
    symbol: &str,
    sig: &Signature,
    name: &str,
) {
    let wire = params(sig, true);
    let safe = params(sig, false);
    let return_ty = ty(sig.ret, false);
    let local_args = (0..sig.params.len())
        .map(|i| format!("arg{i}"))
        .collect::<Vec<_>>()
        .join(", ");
    let wire_args = sig
        .params
        .iter()
        .enumerate()
        .map(|(i, &kind)| {
            if kind == Ty::Bool {
                format!("u8::from(arg{i})")
            } else {
                format!("arg{i}")
            }
        })
        .collect::<Vec<_>>()
        .join(", ");
    writeln!(bridge,
        "    unsafe extern \"C\" {{\n        #[link_name = \"{symbol}\"]\n        fn raw_{id}({wire}) -> ProviderResult;\n    }}\n    pub fn call_{id}({safe}) -> Result<{return_ty}, i64> {{\n        // SAFETY: the link driver verifies the exact pinned ELF and encoded ABI symbols.\n        // Only i64 values and canonical byte booleans cross this boundary, never addresses.\n        let reply = unsafe {{ raw_{id}({wire_args}) }};"
    ).unwrap();
    bridge.push_str("        match (reply.status, reply.value) {\n");
    match sig.ret {
        Ty::Int => bridge.push_str("            (0, n) => Ok(n),\n"),
        Ty::Bool => {
            bridge.push_str("            (0, 0) => Ok(false),\n            (0, 1) => Ok(true),\n")
        }
        _ => unreachable!("scalar provider result"),
    }
    for (_, status) in c_abi::STATUS_CODES.into_iter().skip(1) {
        writeln!(
            bridge,
            "            ({status}, {}) => Err({status}),",
            c_abi::FAILURE_VALUE
        )
        .unwrap();
    }
    bridge.push_str("            _ => Err(-1),\n        }\n    }\n");
    writeln!(consumer, "fn {name}({safe}) -> {return_ty} {{\n    match dur_provider_bridge::call_{id}({local_args}) {{\n        Ok(value) => value,\n        Err(status) => {{\n            let kind = match status {{").unwrap();
    for (label, status) in c_abi::STATUS_CODES.into_iter().skip(1) {
        writeln!(
            consumer,
            "                {status} => \"{}\",",
            label.to_ascii_lowercase()
        )
        .unwrap();
    }
    consumer.push_str("                _ => \"invalid ABI result\",\n            };\n            eprintln!(\"DUR: provider trap: {kind}\");\n            std::process::exit(1)\n        }\n    }\n}\n");
}
