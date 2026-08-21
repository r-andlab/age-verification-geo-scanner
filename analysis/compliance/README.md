# Compliance analysis

`compliance_summary.py` reproduces the compliance results in Section 5.1 of the paper from
`../../data/enforcement_by_state.csv`. Run it from the repo root:

```bash
python analysis/compliance/compliance_summary.py
```

It prints the compliance funnel (948 sites queried, 856 loaded in at least one enforced-law
state, 245 compliant, 55 partial), the per-state compliance rate, and the mechanism share for
enforced-law versus no-law observations. It also writes `per_state_compliance.csv` in this
folder.

Enforced-law states are the 25 states with an AV law minus Missouri and Ohio, whose laws took
effect at the very end of the measurement panel. A site counts as compliant if it presents
`id_verification`, `account_wall`, or `geo_block` in at least 90 percent of the enforced-law
states where it loaded.

The script uses only the Python standard library.
