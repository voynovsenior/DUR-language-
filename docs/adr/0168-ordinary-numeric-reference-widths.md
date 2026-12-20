# ADR 0168: named ordinary numeric places

Extend source-bound scalar loans to the remaining ordinary numeric types:
signed and unsigned 8-, 16-, 32- and 128-bit integers, uint256, and binary32.
Byte and uint8 name the same exact referent. Source identity, mutability,
exclusive access, lexical scope and projection rules remain the same.
This does not extend borrowed trait receivers, deterministic execution, or
foreign C interfaces.
