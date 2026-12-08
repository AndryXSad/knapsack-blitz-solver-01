"""Exact 0/1 knapsack solver for a batch of cases.

Reads one batch from a file and writes one answer line per case.

Input file: first integer T, then per case N and W, then N lines of
weight and value.  Answer per case: the largest total value of a set of
items, each taken at most once, whose total weight is at most W.

The entry is run once per test: it reads the batch from /input/<id>.in
(the only file in /input) and writes its answers to /output/<id>.out.
Standard input is closed and standard output is not read, so the program
never touches either; for local runs an input path and an output path
may be given as the first two arguments instead.

Method choice, per case (n = usable items, those of weight at most W
and value above 0; S = their total weight; V = their total value):

- no usable item, or every usable item fits (S <= W): trivial answer;
- otherwise the cheapest exact method under the case's bound wins:
  a dynamic program over capacities (n * W cells), a dynamic program
  over values (n * V cells, storing the lightest weight per value), or
  meet in the middle (n <= 34, both halves reduced to their Pareto
  frontiers of subset sums and combined with a single sweep).  A Pareto
  frontier over the whole item list is kept as a last resort for a case
  that meets none of the three cost bounds, so the answer stays exact.

Only the standard library is used, and no network is touched.
"""

import os
import sys
from itertools import accumulate
from operator import itemgetter

# A case is only run through a table method while its table stays at or
# under this many cells; the brief guarantees every case meets a bound
# with a table of at most 2,000,000 cells, or has n <= 30, or all fits.
MAX_CELLS = 2_000_000
# Meet in the middle stays cheap while each half has at most this many
# items; the brief guarantees n <= 30 for its cases of that kind.
MAX_MITM_N = 34


def solve_capacity(items, W):
    """Max value with a table over capacities 0..W (exact).

    items all weigh at most W and are worth more than 0.  Small tables
    go through a plain index loop, which beats slice allocation there;
    large tables go through two list comprehensions per item, which run
    their inner work at C speed.
    """
    dp = [0] * (W + 1)
    if W <= 256:
        for w, v in items:
            old = dp[:W + 1 - w]
            base = w
            for i, b in enumerate(old):
                nv = b + v
                if nv > dp[i + base]:
                    dp[i + base] = nv
    else:
        for w, v in items:
            dp[w:] = [
                a if a >= b else b
                for a, b in zip(dp[w:], [x + v for x in dp[:W + 1 - w]])
            ]
    return dp[W]


def solve_value(items, V, W):
    """Max value with a table over values 0..V (exact).

    The table holds the lightest weight reaching each value, or a
    sentinel when the value is unreachable.  Same two shapes as the
    capacity table, with min in place of max.
    """
    INF = 1 << 62
    dp = [INF] * (V + 1)
    dp[0] = 0
    if V <= 256:
        for w, v in items:
            old = dp[:V + 1 - v]
            base = v
            for i, b in enumerate(old):
                nw = b + w
                if nw < dp[i + base]:
                    dp[i + base] = nw
    else:
        for w, v in items:
            dp[v:] = [
                a if a <= b else b
                for a, b in zip(dp[v:], [x + w for x in dp[:V + 1 - v]])
            ]
    # Largest value whose lightest weight still fits; the answer is
    # usually near V, so scan down from there, and fall back to a full
    # scan when the walk runs long.
    ans = V
    steps = 0
    while ans > 0 and dp[ans] > W:
        ans -= 1
        steps += 1
        if steps > 4096:
            ans = max(i for i, d in enumerate(dp) if d <= W)
            break
    return ans


def pareto_frontier(items, W):
    """Nondominated (weight, value) subset sums, weights at most W.

    The list is sorted by weight, values strictly increasing; a pair is
    kept only when its value beats every lighter pair's, which drops
    same-weight pairs but the heaviest-valued one and every pair
    another one beats on both axes.  A pair heavier than W can never
    belong to a fitting set, so it is dropped as it is built.  Each
    round merges two already-sorted runs, so the sort costs a linear
    pass in C.
    """
    frontier = [(0, 0)]
    for w, v in items:
        new = [(a + w, b + v) for a, b in frontier if a + w <= W]
        if not new:
            continue
        merged = sorted(frontier + new)
        last = len(merged) - 1
        # One pair per weight: within a weight group the pairs arrive
        # value-ascending, so the last of the group holds its best
        # value.  A pair is then kept only when its value beats every
        # lighter pair's, which is what makes the kept values strictly
        # increasing with weight.
        uniq = [
            p for i, p in enumerate(merged)
            if i == last or merged[i][0] != merged[i + 1][0]
        ]
        vals = [b for _, b in uniq]
        run = list(accumulate(vals, max))
        frontier = [
            p for i, p in enumerate(uniq)
            if vals[i] > (run[i - 1] if i else -1)
        ]
    return frontier


def solve_mitm(items, W):
    """Exact answer by meet in the middle (exact, n <= 34).

    Each half is reduced to its Pareto frontier of subset sums, then
    every pair of the smaller frontier is matched with the best pair
    of the larger one that still fits.
    """
    half = len(items) // 2
    left = pareto_frontier(items[:half], W)
    right = pareto_frontier(items[half:], W)
    if len(left) > len(right):
        left, right = right, left
    right_w = [p[0] for p in right]
    right_v = [p[1] for p in right]
    # Both frontiers are weight-sorted with values strictly increasing,
    # and left is walked in weight order, so the room left for a right
    # pair only shrinks: one pointer sweeping down the right frontier
    # finds every match, with no search per pair.
    ans = 0
    j = len(right) - 1
    for w, v in left:
        if w > W:
            continue
        room = W - w
        while right_w[j] > room:
            j -= 1
        t = v + right_v[j]
        if t > ans:
            ans = t
    return ans


def solve_case(items, W):
    """Exact optimum for one case; items are raw (weight, value) pairs."""
    usable = [(w, v) for w, v in items if w <= W and v > 0]
    if not usable:
        return 0
    total_w = sum(map(itemgetter(0), usable))
    total_v = sum(map(itemgetter(1), usable))
    if total_w <= W:
        return total_v
    n = len(usable)
    cap_cells = n * W
    val_cells = n * total_v
    cap_ok = cap_cells <= MAX_CELLS
    val_ok = val_cells <= MAX_CELLS
    mitm_ok = n <= MAX_MITM_N
    # Cost of each method in roughly table-cell units; meet in the
    # middle costs about one unit per subset of a half.
    best = None
    best_cost = None
    if cap_ok:
        best, best_cost = "cap", cap_cells
    if val_ok and (best_cost is None or val_cells < best_cost):
        best, best_cost = "val", val_cells
    if mitm_ok:
        mitm_cost = 1 << (n // 2)
        if best_cost is None or mitm_cost < best_cost:
            best, best_cost = "mitm", mitm_cost
    if best == "cap":
        return solve_capacity(usable, W)
    if best == "val":
        return solve_value(usable, total_v, W)
    if best == "mitm":
        return solve_mitm(usable, W)
    # No table or split is cheap enough: fall back to the Pareto
    # frontier over the whole list, which stays exact.
    frontier = pareto_frontier(usable, W)
    return frontier[-1][1] if frontier else 0


def find_paths(argv):
    """Return (input_path, output_path) for this run.

    Explicit arguments win (local runs); otherwise the single .in file
    in /input decides, and its answer goes to /output/<id>.out.
    """
    if len(argv) > 1:
        out = argv[2] if len(argv) > 2 else None
        return argv[1], out
    try:
        names = os.listdir("/input")
    except OSError:
        names = []
    ins = [nm for nm in names if nm.endswith(".in")]
    if ins:
        case_id = ins[0][:-3]
        return "/input/" + ins[0], "/output/" + case_id + ".out"
    return None, None


def main(argv):
    in_path, out_path = find_paths(argv)
    if in_path is None:
        data = sys.stdin.buffer.read()
    else:
        with open(in_path, "rb") as fh:
            data = fh.read()
    nums = list(map(int, data.split())) if data else []
    if not nums:
        if out_path is not None:
            _write(out_path, "")
        return 0
    t = nums[0]
    idx = 1
    out_lines = []
    for _ in range(t):
        n = nums[idx]
        W = nums[idx + 1]
        idx += 2
        seg = nums[idx:idx + 2 * n]
        idx += 2 * n
        items = list(zip(seg[0::2], seg[1::2]))
        out_lines.append(str(solve_case(items, W)))
    text = "\n".join(out_lines)
    if text:
        text += "\n"
    if out_path is None:
        sys.stdout.write(text)
    else:
        _write(out_path, text)
    return 0


def _write(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="ascii") as fh:
        fh.write(text)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
