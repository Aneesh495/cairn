# Additive lower bounds for recovery media selection

For each recoverable object i, let A_i be its bitmask of good media and k_i its required number of shards. A feasible selection S obeys |S ∩ A_i| ≥ k_i for every object. Each volume v has a nonnegative cost c_v; the objective is minimum sum of selected costs, with the planner's existing minimum-cardinality and bitmask tie break.

At a search state, selected media S are fixed and remaining media R may still be chosen. Deficit d_i = max(0, k_i − |S ∩ A_i|). If |R ∩ A_i| < d_i, the branch cannot be completed. Otherwise let l_i be the sum of the d_i cheapest costs in R ∩ A_i. Every feasible completion must spend at least l_i on these media, so max_i l_i is admissible.

A stronger bound is possible when constraints use disjoint residual media. For any family J such that (R ∩ A_i) ∩ (R ∩ A_j) = ∅ for distinct i,j in J, the costs required by these deficits do not overlap. Every feasible completion T ⊆ R satisfies

    cost(T) ≥ Σ_{i∈J} cost(T ∩ A_i) ≥ Σ_{i∈J} l_i.

The first inequality follows from nonnegative costs and pairwise disjoint sets; it does not require the original masks or already-selected media to be disjoint. In `src/cairn/planner.nim`, `cheapestBound` builds a deterministic greedy family during the same traversal that computes individual bounds. It skips zero-cost constraints from the packing, inserts a positive-cost mask only if it does not intersect the packed mask, and returns the maximum of the packed sum and the original individual maximum. It never sums overlapping bounds or claims that greedy packing is maximum. The additional per-constraint work is one intersection and bitmask update, with O(1) auxiliary state; the existing cost scan remains O(number of constraints × number of volumes). Costs and volume limits keep sums within int64.

The bound is used only to reject when it exceeds the remaining incumbent cost budget. Equality remains searchable so the existing tie-breaking rule is preserved. Root lower bounds remain valid when the state budget is exhausted; a feasible incumbent is not thereby proved optimal.

Run the usual native planner test suite. The four disjoint pairs in the regression test require costs 1, 2, 3, and 4 independently: the individual maximum is 4 and the additive lower bound is 10. The overlapping fixture checks that sharing a cheap volume cannot cause the lower bound to exceed the exhaustive subset oracle. The existing 300 generated small cases independently enumerate all candidate subsets and verify optimal costs and feasibility. These are finite synthetic controls; no wall-time speedup or global pruning factor is implied.
