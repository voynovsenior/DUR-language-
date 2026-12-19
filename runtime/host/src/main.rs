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
#[cfg(test)]
pub(crate) use core::text_literal;
pub(crate) use core::{
    make_bytes, read_bytes, read_text, text_scalar_at_raw, text_scalar_slice_raw, trap, Bytes, Text,
};
fn main() {}
