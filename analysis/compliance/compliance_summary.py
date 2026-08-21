"""Reproduce the compliance results in Section 5.1 from data/enforcement_by_state.csv.

Enforced-law states are the 25 states with an AV law minus Missouri and Ohio, whose laws
took effect at the very end of the measurement panel. A site counts as compliant if it
presents id_verification, account_wall, or geo_block in at least 90 percent of the
enforced-law states where it loaded.

Run from the repo root:
    python analysis/compliance/compliance_summary.py
"""

import csv
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data" / "enforcement_by_state.csv"
OUT = Path(__file__).resolve().parent / "per_state_compliance.csv"

LATE_EFFECTIVE = {"MO", "OH"}
COMPLIANT_MECHANISMS = {"id_verification", "account_wall", "geo_block"}
COMPLIANCE_THRESHOLD = 0.9


def load_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def main():
    rows = load_rows(DATA)

    law_states = {r["state"] for r in rows if r["state_has_av_law"] == "True"}
    enforced = law_states - LATE_EFFECTIVE
    no_law = {r["state"] for r in rows if r["state_has_av_law"] == "False"}
    sites = {r["website"] for r in rows}

    loaded = defaultdict(int)
    mechanism = defaultdict(int)
    for r in rows:
        if r["state"] in enforced and r["success"] == "True":
            loaded[r["website"]] += 1
            if r["enforcement"] in COMPLIANT_MECHANISMS:
                mechanism[r["website"]] += 1

    loaded_sites = [s for s in sites if loaded[s] >= 1]
    compliant = {s for s in loaded_sites if mechanism[s] >= COMPLIANCE_THRESHOLD * loaded[s]}
    partial = [s for s in loaded_sites if s not in compliant and mechanism[s] >= 1]

    print("Compliance summary (Section 5.1)")
    print("=" * 52)
    print(f"enforced-law states:              {len(enforced)}  (25 with a law minus MO, OH)")
    print(f"no-law states:                    {len(no_law)}")
    print(f"sites queried:                    {len(sites)}")
    print(f"loaded in >=1 enforced-law state:  {len(loaded_sites)}")
    print(f"compliant:                        {len(compliant)} ({100 * len(compliant) / len(loaded_sites):.0f}%)")
    print(f"partial:                          {len(partial)}")

    per_state = []
    for st in enforced:
        here = [r for r in rows if r["state"] == st and r["success"] == "True"]
        loaded_here = {r["website"] for r in here}
        comp_here = {r["website"] for r in here if r["enforcement"] in COMPLIANT_MECHANISMS}
        rate = 100 * len(comp_here) / len(loaded_here) if loaded_here else 0.0
        per_state.append((st, len(comp_here), len(loaded_here), rate))

    print()
    print("Per-state compliance (mechanism present / loaded), lowest to highest:")
    for st, c, l, rate in sorted(per_state, key=lambda x: x[3]):
        print(f"  {st}  {c:4}/{l:<4}  {rate:5.1f}%")

    print()
    print("Mechanism share of observations, enforced-law vs no-law:")
    print(f"  {'':16} {'enforced':>9} {'no-law':>9}")
    for mech in ("id_verification", "geo_block", "click_through"):
        e = share(rows, enforced, mech)
        n = share(rows, no_law, mech)
        print(f"  {mech:16} {e:8.1f}% {n:8.1f}%")

    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["state", "compliant_sites", "loaded_sites", "compliance_rate_pct"])
        for st, c, l, rate in sorted(per_state):
            w.writerow([st, c, l, f"{rate:.1f}"])
    print()
    print(f"wrote {OUT}")


def share(rows, states, label):
    obs = [r for r in rows if r["state"] in states and r["success"] == "True"]
    return 100 * sum(1 for r in obs if r["enforcement"] == label) / len(obs)


if __name__ == "__main__":
    main()
