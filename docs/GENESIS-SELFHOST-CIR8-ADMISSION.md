# CIR8 static CIB8 resource admission
The native DUR adapter reuses complete CIB8 graph/CIB5 bytecode validation,
then computes a sound bound on charged instructions for each helper's
straight-line path or maximum of the two terminal IF/ELSE paths. The actual
CIF8 charging rule includes executed parameter, branch marker and return
opcodes. Both alternatives are considered without executing them, even if a
constant condition or arithmetic trap would make one unreachable. The graph
bound sums three helper maxima. The logical live-slot envelope includes
all caller/prior-result graph slots plus the maximum active callee locals and
operand stack on either branch; the final graph slots are also counted.
Only logical cells are counted, not allocator capacity, copies, host memory,
argument serialization, validation allocations, or an OS CPU/memory guarantee.
CIR8 is exactly seven bytes: ASCII magic, unsigned 16-bit LE fuel cap (0..240),
unsigned 8-bit slot cap (0..47). Any invalid graph or unsupported bytecode
is rejected before admission. If fuel or slot caps are below the conservative
bound no VM instruction executes, even if this particular execution could
be cheap. If admitted, the existing meter executes using the given cap and
reports actual fuel/trap. Runtime invocation validation occurs only for an
admitted graph. Existing CIB8, CIA8, CIF8 and trace adapters are unchanged.
