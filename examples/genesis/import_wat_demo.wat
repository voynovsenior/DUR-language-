(module
  (func $bits (export "bits") (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b i64.and
    local.get $a local.get $b i64.or
    i64.xor)
  (func $mix (export "mix") (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b i64.xor)
  (func $nested (export "nested") (param $a i64) (param $b i64) (result i64)
    local.get $a local.get $b call $mix
    local.get $b i64.and)
  (func $invert (export "invert") (param $a i64) (result i64)
    local.get $a i64.const -1 i64.xor)
  (func $ordered (export "ordered") (result i64)
    i64.const -7 i64.const 3 i64.div_s
    i64.const -7 i64.const 3 i64.rem_s
    i64.sub i64.const 43 i64.add)
  (func $minimum (export "minimum") (result i64)
    i64.const -9223372036854775808)
  (func $maximum (export "maximum") (result i64)
    i64.const 9223372036854775807)
  (func $main (export "main") (result i64)
    i64.const 20 i64.const 62 call $mix)
)
