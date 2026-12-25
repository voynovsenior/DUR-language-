# CIB3 wire execution
This DUR-written, bounded bytecode interpreter reads CIB3 directly using its
wire decoder and returns only the final typed result or exact checked-overflow
instruction index. It does not import the source inspector or source frontend.
Instruction-pointer jumps skip the unselected arm entirely. The whole program
(including the skipped arm) is structurally and statically validated before
execution. Arithmetic and dynamic values/types are separately implemented.
Storage is read-only and scoped to program.cib3. No new method changes CIB2.
There is no general VM, native code execution, nested branch support or proof
of mathematical equivalence. Python independently calculates expected results
from source and encodes the portable bytecode. Invalid bytes are tested too.
