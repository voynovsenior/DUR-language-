# ADR 0247 — deterministic tests of a locked Genesis project

Experimental local project test runner, not general std.testing or package
linking. Reuse the exact single-entry content-lock admission from ADR 0243.
Select canonical sorted signed-int functions whose names begin with `test_`.
Every selected function must be nullary; reject the suite before execution
if any signature is incompatible or if there are zero or over 32 tests.
No automatic invocation of main. Each test executes independently through
the bounded Genesis VM with 65,536 fuel (total bound 2,097,152); return 0
means PASS, nonzero means FAIL, and any trap is FAIL. Preserve observed value
or trap and fuel in a deterministic JSON report. All admitted tests run even
if an earlier test fails; process exits nonzero for any failure. Admission
errors yield no successful report. Do not write, relock, rebuild, or execute
native code; no network or new dependencies. Input safety and concurrent
filesystem limitations remain those of the locked project manager.

This mechanism tests the admitted scalar program, not proof of arbitrary
behavior. Full dependency-aware test discovery and platform integration
remain separate work.
