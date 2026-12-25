# CIF8: deterministic CIB8 execution meter
A separate native DUR adapter consumes the existing CIB8 and CIA8 wires plus
an exactly six-byte fuel.cif8 budget: ASCII CIF8, followed by unsigned little-
endian 16-bit count in 0..240 (3 helpers × 80 maximum instructions).
Every actually executed instruction, including parameter binds, branch markers,
return and trapping arithmetic, costs one unit. Unselected branch instructions
cost zero. Validation, argument parsing, and graph dispatch are not charged
to this VM instruction budget; their independently bounded input sizes still
apply. Budget exhaustion occurs before the next instruction, reporting the
stage and callee PC plus total charged units. A trap in an instruction already
charged reports that trap; no later stage runs. Successful result reports total
actual charged instructions. Program and argument validation precede budget
evaluation. This is a deterministic bytecode execution resource cap, not an
OS CPU timer, memory limit, or general Shield sandbox. The existing unmetered
CIB8 output and wire are unchanged.
