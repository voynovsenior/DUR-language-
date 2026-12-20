# ADR 0198: checked narrow integer and floating point conversions

The ordinary source profile admits checked casts between binary32 or
binary64 and the signed or unsigned 8-, 16- and 32-bit integer types.
A floating source truncates toward zero and must then fit the exact
target range. An integer source must be representable without rounding
in the requested binary format. Out-of-range and inexact conversions
return CastError::OutOfRange. No implicit promotion is introduced.

Emission reuses the established signed or unsigned 64-bit conversion
and then checks the target width, or widens the integer exactly before
the floating conversion. The same definition applies to checked AST
and verified IR emission. The deterministic and foreign ABI profiles
do not change.
