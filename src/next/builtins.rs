use super::ast::{Type, WideInt};
use Type::{
    Bool, Bytes, BytesResult, Float, Int, IntResult, IntMap, IntVec, Json, MutRefBytes, OwnBytes, RefBytes,
    Text,
};

pub struct Builtin {
    pub external_effect: Option<&'static str>,
    pub rust: &'static str,
    pub args: &'static [Type],
    pub out: Type,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum WrappingOp {
    Add,
    Sub,
    Mul,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct Wrapping {
    pub(super) op: WrappingOp,
    pub(super) unsigned: bool,
}

impl Wrapping {
    pub(super) fn for_name(name: &str) -> Option<Self> {
        use WrappingOp::*;
        let (op, unsigned) = match name {
            "wrapping_add" => (Add, false),
            "wrapping_sub" => (Sub, false),
            "wrapping_mul" => (Mul, false),
            "u64_wrapping_add" => (Add, true),
            "u64_wrapping_sub" => (Sub, true),
            "u64_wrapping_mul" => (Mul, true),
            _ => return None,
        };
        Some(Self { op, unsigned })
    }

    pub(super) fn target(self) -> &'static str {
        use WrappingOp::*;
        match (self.op, self.unsigned) {
            (Add, false) => "i64::wrapping_add",
            (Sub, false) => "i64::wrapping_sub",
            (Mul, false) => "i64::wrapping_mul",
            (Add, true) => "u64::wrapping_add",
            (Sub, true) => "u64::wrapping_sub",
            (Mul, true) => "u64::wrapping_mul",
        }
    }
}

pub fn resolve(name: &str) -> Option<Builtin> {
    type Signature = (Option<&'static str>, &'static str, &'static [Type], Type);
    if let Some(operation) = Wrapping::for_name(name) {
        let (args, out): (&'static [Type], Type) = if operation.unsigned {
            (&[Type::UInt, Type::UInt], Type::UInt)
        } else {
            (&[Int, Int], Int)
        };
        return Some(Builtin {
            external_effect: None,
            rust: operation.target(),
            args,
            out,
        });
    }
    let (external_effect, rust, args, out): Signature = match name {
        "own_bytes" => (None, "dur_host::ownership::own_bytes", &[Bytes], OwnBytes),
        "borrow_bytes" => (
            None,
            "dur_host::ownership::borrow_bytes",
            &[RefBytes],
            Bytes,
        ),
        "replace_bytes" => (
            Some("exclusive reference write (replace_bytes)"),
            "dur_host::ownership::replace_bytes",
            &[MutRefBytes, Bytes],
            Int,
        ),
        "try_float_to_int" => (
            None,
            "dur_host::results::try_float_to_int",
            &[Float],
            IntResult,
        ),
        "try_i64_from_be" => (
            None,
            "dur_host::results::try_i64_from_be",
            &[Bytes],
            IntResult,
        ),
        "try_i64_from_le" => (
            None,
            "dur_host::results::try_i64_from_le",
            &[Bytes],
            IntResult,
        ),
        "try_bytes_from_hex" => (
            None,
            "dur_host::results::try_bytes_from_hex",
            &[Text],
            BytesResult,
        ),
        "int_result_ok" => (None, "dur_host::results::int_result_ok", &[IntResult], Bool),
        "int_result_code" => (
            None,
            "dur_host::results::int_result_code",
            &[IntResult],
            Int,
        ),
        "int_result_or" => (
            None,
            "dur_host::results::int_result_or",
            &[IntResult, Int],
            Int,
        ),
        "bytes_result_ok" => (
            None,
            "dur_host::results::bytes_result_ok",
            &[BytesResult],
            Bool,
        ),
        "bytes_result_code" => (
            None,
            "dur_host::results::bytes_result_code",
            &[BytesResult],
            Int,
        ),
        "bytes_result_or" => (
            None,
            "dur_host::results::bytes_result_or",
            &[BytesResult, Bytes],
            Bytes,
        ),
        "storage_read_cap" => (
            Some("storage authority acquisition (storage_read_cap)"),
            "dur_host::cap_io::storage_read_cap",
            &[],
            Type::Option(Box::new(Type::StorageReadCap)),
        ),
        "storage_read_with" => (
            Some("storage read (storage_read_with)"),
            "dur_host::cap_io::storage_read_with",
            &[Type::StorageReadCap, Text],
            BytesResult,
        ),
        "storage_len_with" => (
            Some("storage metadata (storage_len_with)"),
            "dur_host::cap_io::storage_len_with",
            &[Type::StorageReadCap, Text],
            IntResult,
        ),
        "try_store_read" => (
            Some("storage read (try_store_read)"),
            "dur_host::cap_io::try_store_read",
            &[Text],
            BytesResult,
        ),
        "tcp_loopback_cap" => (
            Some("loopback TCP authority acquisition (tcp_loopback_cap)"),
            "dur_host::cap_io::tcp_loopback_cap",
            &[],
            Type::Option(Box::new(Type::LoopbackTcpCap)),
        ),
        "tcp_exchange_with" => (
            Some("loopback network I/O (tcp_exchange_with)"),
            "dur_host::cap_io::tcp_exchange_with",
            &[Type::LoopbackTcpCap, Bytes],
            BytesResult,
        ),
        "try_tcp_exchange" => (
            Some("network I/O (try_tcp_exchange)"),
            "dur_host::cap_io::try_tcp_exchange",
            &[Bytes],
            BytesResult,
        ),
        "int_map_new" => (None, "dur_host::collections::int_map_new", &[], IntMap),
        "int_map_len" => (None, "dur_host::collections::int_map_len", &[IntMap], Int),
        "int_map_get" => (None, "dur_host::collections::int_map_get", &[IntMap, Int], Type::Option(Box::new(Int))),
        "int_map_set" => (None, "dur_host::collections::int_map_set", &[IntMap, Int, Int], IntMap),
        "int_map_remove" => (None, "dur_host::collections::int_map_remove", &[IntMap, Int], IntMap),
        "vec_new" => (None, "dur_host::collections::vec_new", &[], IntVec),
        "vec_len" => (None, "dur_host::collections::vec_len", &[IntVec], Int),
        "vec_get" => (None, "dur_host::collections::vec_get", &[IntVec, Int], Int),
        "try_vec_get" => (
            None, "dur_host::collections::try_vec_get", &[IntVec, Int], Type::Option(Box::new(Int)),
        ),
        "vec_push" => (
            None,
            "dur_host::collections::vec_push",
            &[IntVec, Int],
            IntVec,
        ),
        "vec_set" => (
            None,
            "dur_host::collections::vec_set",
            &[IntVec, Int, Int],
            IntVec,
        ),
        "i64_to_be" => (None, "dur_host::collections::i64_to_be", &[Int], Bytes),
        "i64_from_be" => (None, "dur_host::collections::i64_from_be", &[Bytes], Int),
        "u64_to_uleb128" => (None, "dur_host::u64_to_uleb128", &[Type::UInt], Bytes),
        "try_u64_from_uleb128" => (
            None, "dur_host::try_u64_from_uleb128", &[Bytes], Type::Option(Box::new(Type::UInt)),
        ),
        "i64_to_le" => (None, "dur_host::i64_to_le", &[Int], Bytes),
        "i64_from_le" => (None, "dur_host::collections::i64_from_le", &[Bytes], Int),
        "u64_to_be" => (None, "dur_host::u64_to_be", &[Type::UInt], Bytes),
        "u64_to_le" => (None, "dur_host::u64_to_le", &[Type::UInt], Bytes),
        "try_u64_from_be" => (
            None, "dur_host::try_u64_from_be", &[Bytes], Type::Option(Box::new(Type::UInt)),
        ),
        "try_u64_from_le" => (
            None, "dur_host::try_u64_from_le", &[Bytes], Type::Option(Box::new(Type::UInt)),
        ),
        "int_to_float" => (None, "dur_host::collections::int_to_float", &[Int], Float),
        "float_to_int" => (None, "dur_host::collections::float_to_int", &[Float], Int),
        "bytes_len" => (None, "dur_host::bytes_len", &[Bytes], Int),
        "bytes_get" => (None, "dur_host::bytes_get", &[Bytes, Int], Int),
        "bytes_slice" => (None, "dur_host::bytes_slice", &[Bytes, Int, Int], Bytes),
        "try_bytes_get" => (
            None,
            "dur_host::results::try_bytes_get",
            &[Bytes, Int],
            IntResult,
        ),
        "try_bytes_slice" => (
            None,
            "dur_host::results::try_bytes_slice",
            &[Bytes, Int, Int],
            BytesResult,
        ),
        "bytes_eq" => (None, "dur_host::bytes_eq", &[Bytes, Bytes], Bool),
        "bytes_starts_with" => (None, "dur_host::bytes_starts_with", &[Bytes, Bytes], Bool),
        "bytes_ends_with" => (None, "dur_host::bytes_ends_with", &[Bytes, Bytes], Bool),
        "bytes_find" => (
            None, "dur_host::bytes_find", &[Bytes, Bytes], Type::Option(Box::new(Int)),
        ),
        "bytes_concat" => (None, "dur_host::bytes_concat", &[Bytes, Bytes], Bytes),
        "bytes_from_hex" => (None, "dur_host::bytes_from_hex", &[Text], Bytes),
        "bytes_to_hex" => (None, "dur_host::bytes_to_hex", &[Bytes], Text),
        "bytes_from_utf8" => (None, "dur_host::bytes_from_utf8", &[Text], Bytes),
        "bytes_is_utf8" => (None, "dur_host::bytes_is_utf8", &[Bytes], Bool),
        "bytes_to_utf8" => (None, "dur_host::bytes_to_utf8", &[Bytes], Text),
        "try_bytes_to_utf8" => (
            None,
            "dur_host::try_bytes_to_utf8",
            &[Bytes],
            Type::Option(Box::new(Text)),
        ),
        "try_code_point_to_text" => (
            None,
            "dur_host::try_code_point_to_text",
            &[Int],
            Type::Option(Box::new(Text)),
        ),
        "int_to_decimal_text" => (None, "dur_host::int_to_decimal_text", &[Int], Text),
        "uint64_to_decimal_text" => (None, "dur_host::uint64_to_decimal_text", &[Type::UInt], Text),
        "try_decimal_text_to_uint64" => (
            None, "dur_host::try_decimal_text_to_uint64", &[Text], Type::Option(Box::new(Type::UInt)),
        ),
        "int128_to_decimal_text" => (
            None, "dur_host::int128_to_decimal_text", &[Type::Wide(WideInt::I128)], Text,
        ),
        "uint128_to_decimal_text" => (
            None, "dur_host::uint128_to_decimal_text", &[Type::Wide(WideInt::U128)], Text,
        ),
        "uint256_to_decimal_text" => (
            None, "dur_host::uint256_to_decimal_text", &[Type::Uint256], Text,
        ),
        "try_decimal_text_to_int128" => (
            None, "dur_host::try_decimal_text_to_int128", &[Text],
            Type::Option(Box::new(Type::Wide(WideInt::I128))),
        ),
        "try_decimal_text_to_uint128" => (
            None, "dur_host::try_decimal_text_to_uint128", &[Text],
            Type::Option(Box::new(Type::Wide(WideInt::U128))),
        ),
        "try_decimal_text_to_uint256" => (
            None, "dur_host::try_decimal_text_to_uint256", &[Text],
            Type::Option(Box::new(Type::Uint256)),
        ),
        "try_decimal_text_to_int" => (
            None,
            "dur_host::results::try_decimal_text_to_int",
            &[Text],
            IntResult,
        ),
        "text_len" => (None, "dur_host::text_len", &[Text], Int),
        "text_scalar_count" => (None, "dur_host::text_scalar_count", &[Text], Int),
        "try_text_scalar_at" => (
            None,
            "dur_host::results::try_text_scalar_at",
            &[Text, Int],
            IntResult,
        ),
        "try_text_scalar_slice_utf8" => (
            None,
            "dur_host::results::try_text_scalar_slice_utf8",
            &[Text, Int, Int],
            BytesResult,
        ),
        "try_text_char_at" => (
            None,
            "dur_host::try_text_char_at",
            &[Text, Int],
            Type::Option(Box::new(Type::Char)),
        ),
        "try_text_scalar_slice" => (
            None,
            "dur_host::try_text_scalar_slice",
            &[Text, Int, Int],
            Type::Option(Box::new(Text)),
        ),
        "text_eq" => (None, "dur_host::text_eq", &[Text, Text], Bool),
        "text_concat" => (None, "dur_host::text_concat", &[Text, Text], Text),
        "text_find" => (None, "dur_host::text_find", &[Text, Text], Type::Option(Box::new(Int))),
        "text_starts_with" => (None, "dur_host::text_starts_with", &[Text, Text], Bool),
        "text_ends_with" => (None, "dur_host::text_ends_with", &[Text, Text], Bool),
        "portable_path_valid" => (None, "dur_host::portable_path_valid", &[Text], Bool),
        "try_portable_path_join" => (
            None,
            "dur_host::try_portable_path_join",
            &[Text, Text],
            Type::Option(Box::new(Text)),
        ),
        "try_portable_path_parent" => (
            None,
            "dur_host::try_portable_path_parent",
            &[Text],
            Type::Option(Box::new(Text)),
        ),
        "try_portable_path_leaf" => (
            None,
            "dur_host::try_portable_path_leaf",
            &[Text],
            Type::Option(Box::new(Text)),
        ),
        "arg_count" => (
            Some("process arguments (arg_count)"),
            "dur_host::cap_io::arg_count",
            &[],
            Type::Option(Box::new(Int)),
        ),
        "arg_text" => (
            Some("process arguments (arg_text)"),
            "dur_host::cap_io::arg_text",
            &[Int],
            Type::Option(Box::new(Text)),
        ),
        "print_text" => (
            Some("console output (print_text)"),
            "dur_host::print_text",
            &[Text],
            Int,
        ),
        "json_object" => (None, "dur_host::json_object", &[], Json),
        "json_set_int" => (None, "dur_host::json_set_int", &[Json, Text, Int], Json),
        "json_set_text" => (None, "dur_host::json_set_text", &[Json, Text, Text], Json),
        "json_get_int" => (None, "dur_host::json_get_int", &[Json, Text], Int),
        "json_get_text" => (None, "dur_host::json_get_text", &[Json, Text], Text),
        "json_encode" => (None, "dur_host::json_encode", &[Json], Text),
        "json_decode" => (None, "dur_host::json_decode", &[Text], Json),
        "try_json_decode" => (
            None, "dur_host::try_json_decode", &[Text], Type::Option(Box::new(Json)),
        ),
        "try_json_get_int" => (
            None, "dur_host::try_json_get_int", &[Json, Text], Type::Option(Box::new(Int)),
        ),
        "try_json_get_text" => (
            None, "dur_host::try_json_get_text", &[Json, Text], Type::Option(Box::new(Text)),
        ),
        "sha256" => (None, "dur_host::sha256", &[Bytes], Bytes),
        "ed25519_verify" => (
            None,
            "dur_host::ed25519_verify",
            &[Bytes, Bytes, Bytes],
            Bool,
        ),
        "store_exists" => (
            Some("storage inspection (store_exists)"),
            "dur_host::cap_io::store_exists",
            &[Text],
            Bool,
        ),
        "store_read" => (
            Some("storage read (store_read)"),
            "dur_host::cap_io::store_read",
            &[Text],
            Bytes,
        ),
        "store_write_new" => (
            Some("storage write (store_write_new)"),
            "dur_host::cap_io::store_write_new",
            &[Text, Bytes],
            Bool,
        ),
        "tcp_exchange" => (
            Some("network I/O (tcp_exchange)"),
            "dur_host::cap_io::tcp_exchange",
            &[Bytes],
            Bytes,
        ),
        _ => return None,
    };
    Some(Builtin {
        external_effect,
        rust,
        args,
        out,
    })
}
