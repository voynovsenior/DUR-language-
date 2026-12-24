# Genesis Shield: static resource envelope (IR1–IR3)

`dur-genesis shield INPUT.dur --function main --budget 100` validates the
whole module and derives a conservative plan for the selected function.
The budget is refused if the computed upper bound exceeds it.

- `max_fuel`: one unit per executed IR instruction, plus the expanded
  cost of every call site. Both conditional arms contribute to the static
  sum, although at runtime only the selected arm executes. Traps can
  shorten execution. Implicit return and entry argument loading are free.
- `max_call_depth`: entry frame counts as 1, plus longest reachable call chain.
- `max_frame_stack`: maximum operand value count in any single reachable
  frame, including comparison Booleans. Arguments and locals excluded.
- `max_frame_locals`: maximum immutable local slot count in any single
  reachable frame, excluding arguments. Not a byte/native-stack metric.

The graph and its expansion are validated before planning; reachable
callee summaries are memoized. Unused unrelated functions are also
validated but do not inflate the selected entry's bound.
These metrics are not memory quotas, OS process limits, or performance
forecasts. The admitted profile is pure because it contains no external
effect or capability instructions. An empty effect/capability set is
not proof that surrounding native/Python code cannot access the OS.
