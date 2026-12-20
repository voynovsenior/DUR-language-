#![forbid(unsafe_code)]
// The dur-next CLI replaces this file in a private build directory.
#[allow(dead_code)]
mod collections;
#[allow(dead_code)]
mod core;
#[allow(dead_code)]
mod io;
#[allow(dead_code)]
mod ownership;
#[allow(dead_code)]
mod results;
pub(crate) use core::{
    bytes_get_raw, bytes_slice_raw, decimal_text_to_int_raw, make_bytes, make_text,
    portable_key_component, read_bytes, read_bytes_exact_8, read_text, text_scalar_at_raw,
    text_scalar_slice_raw, trap, with_text, Bytes, Text,
};
#[cfg(test)]
pub(crate) use core::{int_to_decimal_text, text_literal};
fn main() {}
