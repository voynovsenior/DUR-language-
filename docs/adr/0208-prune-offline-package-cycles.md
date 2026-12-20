# ADR 0208: reject a closed offline package cycle as soon as its edges are fixed

A branch of the pinned offline resolver fixes one version per package.
Once the dependencies of those specific versions close a directed cycle,
no later version choice for an unselected package can break that cycle.
Reject the branch before trying the remaining packages. A pending package
has no known selected outgoing edges yet, so an edge to it alone is not
a cycle. An alternate version of a package may still be acyclic.

When choosing a package, search from its dependencies through only
already selected edges and detect a return to the new package. The
root and final selected source snapshot still undergo existing graph
checks. Selection order, preferred version, pinned metadata validation,
search budgets and workspace/lock formats do not change. This preserves
successful deterministic resolutions and avoids spending search states
on unrelated combinations once a cycle is known.

The regression fixture has a cyclic preferred release and ten independent
packages with two versions each. On that exact graph, the resolver visits
13 states instead of 2,060 and produces the same workspace configuration.
A separate exhaustive small-graph test compares selected versions and
no-solution results. The fixture count is not a general timing baseline.
