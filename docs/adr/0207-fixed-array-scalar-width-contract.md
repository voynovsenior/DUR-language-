# ADR 0207: document the exact fixed-array item types

The ordinary frontend and verified array IR already admit all ordinary
integer widths, `float32`, `float64`, `bool` and `char`, while the array
diagnostics and draft text still named only the originally implemented
subset. Align the public diagnostic messages and draft rules with the
existing checker and IR, explicitly testing the supported integer limits.

Element type and array width remain exact, including for whole-array
copies. A signed `int` index controls both trapping reads and
`array_get` recovery; the latter returns the original scalar type inside
`Option`. Neither operation implicitly converts array elements.
Compilation in the deterministic profile and external ABI admission
are unchanged. The fixed-array projection budget is unchanged.
