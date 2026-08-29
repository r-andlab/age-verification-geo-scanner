"""Reproduce the paper results covered by the analysis notebook.

Run from any directory with:

    python av_paper_reproduction.py

The script reads only from ``input/``, writes final figures and tables to
``output/``, and prints the main results to the console. It does not cache
models, write intermediate data, or depend on notebook state.
"""

from pathlib import Path
import logging
import re
import time
import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib as mpl
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np
import pandas as pd
from scipy import stats
from scipy.spatial.distance import cdist
import pyfixest as pf

warnings.filterwarnings(
    "ignore",
    message="The `demeaner_backend`, `fixef_tol`, and `fixef_maxiter` arguments are deprecated.*",
    category=DeprecationWarning,
)
warnings.filterwarnings(
    "ignore",
    message="invalid value encountered in.*",
    category=RuntimeWarning,
    module=r"pyfixest\..*",
)
logging.getLogger("fontTools").setLevel(logging.WARNING)

try:
    from tqdm.auto import tqdm
except ImportError:
    def tqdm(items, **kwargs):
        return items


# =============================================================================
# PARAMETERS
# =============================================================================

ROOT = Path(__file__).resolve().parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
FIGURE_DIR = OUTPUT_DIR / "figures"
TABLE_DIR = OUTPUT_DIR / "tables"

# Generic input placeholders. Replace these names with the locations of the
# corresponding private data extracts before running the script.
ACTIVITY_PANEL_PATH = INPUT_DIR / "activity_panel"
COMPLIANCE_PANEL_PATH = INPUT_DIR / "compliance_panel.parquet"
ENCOUNTER_PANEL_PATH = INPUT_DIR / "encounter_panel"
DOMAIN_PANEL_PATH = INPUT_DIR / "domain_panel"
PLATFORM_PANEL_PATH = INPUT_DIR / "platform_panel.parquet"

EPOCH = pd.Timestamp("2023-01-02", tz="UTC")
ADULT_OUTCOME = "xxx_consumption_total_w"
TOTAL_DURATION = "total_duration_w"
VPN_OUTCOME = "vpn_app_activations"
DEMOGRAPHICS = [
    "age", "gender", "children_present", "state", "hh_income", "hh_size"
]

COMPLIANCE_OUTCOMES = {
    "compliant_xxx_consumption": 0,
    "noncompliant_xxx_consumption": 1,
}
COMPLIANCE_COLUMNS = [
    "compliant_xxx_consumption",
    "noncompliant_xxx_consumption",
    "uncategorized_xxx_consumption",
    "total_xxx_consumption",
]

LAW_DATES = {
    "AL": ("2024-10-01", True),  "AZ": ("2025-09-26", True),
    "AR": ("2023-07-31", True),  "GA": ("2025-07-01", True),
    "ID": ("2024-07-01", True),  "KS": ("2024-07-01", True),
    "KY": ("2024-07-15", True),  "LA": ("2023-01-01", True),
    "MS": ("2023-07-01", True),  "MO": ("2025-11-30", False),
    "IN": ("2024-06-28", True),  "FL": ("2025-01-01", True),
    "WY": ("2025-07-01", True),  "MT": ("2024-01-01", True),
    "NE": ("2024-07-18", True),  "NC": ("2024-01-01", True),
    "ND": ("2025-08-01", True),  "OH": ("2025-09-30", True),
    "OK": ("2024-11-01", True),  "SC": ("2025-01-01", True),
    "SD": ("2025-07-01", True),  "TN": ("2025-01-14", True),
    "TX": ("2024-03-14", True),  "UT": ("2023-05-03", True),
    "VA": ("2023-07-01", True),
}
LAW_WEEK = {
    state: int((pd.Timestamp(date, tz="UTC") - EPOCH).days // 7)
    for state, (date, enforced) in LAW_DATES.items() if enforced
}
EXCLUDED_STATES = {
    state for state, (_, enforced) in LAW_DATES.items() if not enforced
}

# Study 1
S1_PRE_WEEKS = 16
S1_POST_WEEKS = 8
S1_PRE_BUFFER = 2
S1_POST_BUFFER = 2
S1_MIN_PRE_OBSERVATIONS = 1
S1_MIN_POST_OBSERVATIONS = 1
S1_REFERENCE_WEEK = -4
S1_ALTERNATE_REFERENCE_WEEKS = (-12, -8, -1)
S1_EVENT_WEEKS = tuple(range(-S1_PRE_WEEKS, S1_POST_WEEKS + 1))
S1_POST_AVERAGE_WEEKS = tuple(range(0, S1_POST_WEEKS + 1))
S1_CONTROL_SAMPLE_SIZE = None
RANDOM_SEED = 42

# Study 1 VPN specification
VPN_USE_SYMMETRIC_WINDOW = True
VPN_REQUIRE_BALANCED_PANEL = False

# Study 2
S2_PRE_WEEKS = 6
S2_POST_WEEKS = 3
S2_PRE_BUFFER = 1
S2_POST_BUFFER = 1
S2_REFERENCE_WEEK = -1
S2_ALTERNATE_REFERENCE_WEEKS = (-6, -4)
S2_EVENT_WEEKS = tuple(range(-S2_PRE_WEEKS, S2_POST_WEEKS + 1))
S2_POST_AVERAGE_WEEKS = (1, 2, 3)
S2_ARMS = ("age_gate", "geo_block")
S2_ARM_PRIORITY = ("geo_block", "age_gate")
S2_LAW_FILTER_ARMS = ("age_gate",)
S2_REQUIRE_TRUE_FIRST_ENCOUNTER = True

# Study 2 matching
S2_CONTROL_POOL_MIN_QUANTILE = 0.30
S2_MATCH_WEEKS = np.array([-6, -5, -4, -3, -2, -1])
S2_MATCH_METRICS = (ADULT_OUTCOME, TOTAL_DURATION)
S2_DISTANCE = "mahalanobis"
S2_DISTANCE_SPACE = "log1p"
S2_MATCHES_PER_TREATED = 10
S2_MIN_CANDIDATES = 5
S2_CALIPER = 0.40
S2_DOMAIN_WEIGHT = 0.05
S2_DOMAIN_MONTH_OFFSET = -1

# Estimation and output
FE_TOLERANCE = 1e-6
FE_MAX_ITERATIONS = 100_000
FE_SEPARATION_CHECKS = ["fe", "ir"]
RUN_LEAVE_ONE_OUT = True
RUN_ALTERNATE_REFERENCE_PERIODS = True
BASE_FONT = 8
ONE_COLUMN_WIDTH = 3.35
TWO_COLUMN_WIDTH = 6.90
COLOR_TREATED = "#E41A1B"
COLOR_CONTROL = "#2496BE"
COLOR_NEUTRAL = "#222222"
S1_INTERACTION_Y_LIMITS = (-50, 120)
S2_Y_LIMITS = (-60, 210)


# =============================================================================
# SHARED HELPERS
# =============================================================================

def week_index(dates):
    return ((pd.to_datetime(dates, utc=True) - EPOCH).dt.days // 7).astype(np.int32)


def income_ordinal(value):
    if not isinstance(value, str):
        return np.nan
    match = re.search(r"([\d,]+)", value)
    if not match:
        return np.nan
    number = float(match.group(1).replace(",", ""))
    return number - 1 if re.search(r"less than|under|below", value, re.I) else number


def household_size_ordinal(value):
    if not isinstance(value, str):
        return np.nan
    match = re.search(r"(\d+)", value)
    return float(match.group(1)) if match else np.nan


def standardized_difference(treated, control):
    treated = np.asarray(treated, dtype=float)
    control = np.asarray(control, dtype=float)
    denominator = np.sqrt(
        (np.nanvar(treated, ddof=1) + np.nanvar(control, ddof=1)) / 2
    )
    if denominator == 0 or np.isnan(denominator):
        return np.nan
    return (np.nanmean(treated) - np.nanmean(control)) / denominator


def add_demo_features(frame, id_column, demo_lookup, machine_stats, platform_lookup):
    out = frame.copy()
    out["demo|age"] = pd.to_numeric(out[id_column].map(demo_lookup["age"]), errors="coerce")
    out["demo|male"] = (out[id_column].map(demo_lookup["gender"]) == "Male").astype(float)
    children = out[id_column].map(demo_lookup["children_present"]).astype(str)
    out["demo|children"] = children.str.contains("Yes", case=False).astype(float)
    out["demo|hh_income_ord"] = out[id_column].map(demo_lookup["hh_income"]).map(income_ordinal)
    out["demo|hh_size_ord"] = out[id_column].map(demo_lookup["hh_size"]).map(household_size_ordinal)
    out["demo|platform"] = (
        out[id_column].map(platform_lookup["platform_group"]) == "iOS"
    ).astype(float)
    out["pre|vpn_ever"] = out[id_column].map(machine_stats["vpn_ever"]).astype(float)
    out["pre|tenure"] = out[id_column].map(machine_stats["tenure"]).astype(float)
    return out


def event_dummy_name(arm, event_week, series):
    week_tag = f"m{abs(event_week)}" if event_week < 0 else f"p{event_week}"
    return f"t__{week_tag}__{series}" if arm is None else f"t__{arm}__{week_tag}__{series}"


def add_event_dummies(frame, event_weeks, reference_week, series, arms=(None,), arm_column=None):
    columns = []
    treated = frame["treated_group"].to_numpy(float)
    event = frame["e"].to_numpy()
    for series_name, multiplier_column in series:
        multiplier = (
            np.ones(len(frame)) if multiplier_column is None
            else frame[multiplier_column].to_numpy(float)
        )
        for arm in arms:
            in_arm = (
                np.ones(len(frame)) if arm is None
                else (frame[arm_column] == arm).to_numpy(float)
            )
            for event_week in event_weeks:
                if event_week == reference_week:
                    continue
                name = event_dummy_name(arm, event_week, series_name)
                frame[name] = treated * in_arm * (event == event_week) * multiplier
                columns.append({
                    "name": name, "arm": arm, "e": event_week, "series": series_name
                })
    return columns


def fit_ppml(frame, treatment_columns, fixed_effects, cluster, label, offset=None, quiet=False):
    data = frame.copy()
    rows_before = len(data)
    while True:
        previous_rows = len(data)
        for fixed_effect in fixed_effects:
            data = data[data.groupby(fixed_effect)["value"].transform("sum") > 0]
        if len(data) == previous_rows or data.empty:
            break

    for fixed_effect in fixed_effects:
        data[fixed_effect] = pd.factorize(data[fixed_effect])[0]

    names = [column["name"] for column in treatment_columns]
    formula = "value ~ " + " + ".join(names) + " | " + " + ".join(fixed_effects)
    model = pf.fepois(
        formula,
        data=data,
        vcov={"CRV1": cluster},
        offset=offset,
        fixef_tol=FE_TOLERANCE,
        fixef_maxiter=FE_MAX_ITERATIONS,
        separation_check=FE_SEPARATION_CHECKS,
    )
    result = {
        "label": label,
        "coef": model.coef(),
        "se": model.se(),
        "p": model.pvalue(),
        "ci": model.confint(),
        "vcov": np.asarray(model._vcov),
        "n": int(getattr(model, "_N", len(data))),
        "clusters": int(data[cluster].nunique()),
    }
    if not quiet:
        removed = rows_before - len(data)
        print(
            f"  {label}: {result['n']:,} observations, {result['clusters']:,} "
            f"clusters, {removed:,} separated rows removed"
        )
    return result


def coefficient_table(fit, column_info, series, arm=None):
    rows = []
    for column in column_info:
        name = column["name"]
        if column["series"] != series or column["arm"] != arm or name not in fit["coef"].index:
            continue
        rows.append({
            "e": column["e"],
            "beta": float(fit["coef"][name]),
            "se": float(fit["se"][name]),
            "ci_low": float(fit["ci"].loc[name].iloc[0]),
            "ci_high": float(fit["ci"].loc[name].iloc[1]),
            "p": float(fit["p"][name]),
        })
    return pd.DataFrame(rows).sort_values("e").reset_index(drop=True)


def linear_combination(fit, weights):
    vector = np.array([weights.get(name, 0.0) for name in fit["coef"].index])
    estimate = float(vector @ fit["coef"].to_numpy())
    standard_error = float(np.sqrt(vector @ fit["vcov"] @ vector))
    p_value = (
        float(2 * stats.norm.sf(abs(estimate / standard_error)))
        if standard_error > 0 else np.nan
    )
    return estimate, standard_error, p_value


def combine_weights(*weighted_terms):
    combined = {}
    for weights, sign in weighted_terms:
        for name, value in weights.items():
            combined[name] = combined.get(name, 0.0) + sign * value
    return combined


def average_weights(column_info, fit, series, post_weeks, arm=None):
    names = [
        column["name"] for column in column_info
        if column["series"] == series and column["arm"] == arm
        and column["e"] in post_weeks and column["name"] in fit["coef"].index
    ]
    return {name: 1 / len(names) for name in names}


def compliance_difference_table(fit, arms, event_weeks, reference_week):
    output = {}
    for arm in arms:
        rows = []
        for event_week in event_weeks:
            if event_week == reference_week:
                continue
            compliant = event_dummy_name(arm, event_week, "compliant")
            noncompliant = event_dummy_name(arm, event_week, "noncompliant")
            if compliant not in fit["coef"].index or noncompliant not in fit["coef"].index:
                continue
            estimate, standard_error, p_value = linear_combination(
                fit, {noncompliant: 1.0, compliant: -1.0}
            )
            rows.append({
                "e": event_week,
                "beta": estimate,
                "se": standard_error,
                "ci_low": estimate - 1.96 * standard_error,
                "ci_high": estimate + 1.96 * standard_error,
                "p": p_value,
            })
        output[arm] = pd.DataFrame(rows)
    return output


def estimate_main(panel, outcome, event_weeks, reference_week, arms, cluster, quiet=False):
    frame = panel[[
        "stack_id", "e", "treated_group", "stack_unit", "stack_e", cluster
    ] + (["encounter_type"] if arms != (None,) else [])].copy()
    frame["value"] = panel[outcome].astype(float).to_numpy()
    columns = add_event_dummies(
        frame, event_weeks, reference_week, [("main", None)], arms,
        "encounter_type" if arms != (None,) else None,
    )
    fit = fit_ppml(frame, columns, ["stack_unit", "stack_e"], cluster, outcome, quiet=quiet)
    return fit, columns


def estimate_compliance(panel, event_weeks, reference_week, arms, cluster, quiet=False):
    id_columns = [
        "stack_id", "e", "treated_group", "stack_unit", "stack_e", cluster
    ] + (["encounter_type"] if arms != (None,) else [])
    long = panel[id_columns + list(COMPLIANCE_OUTCOMES)].melt(
        id_vars=id_columns,
        value_vars=list(COMPLIANCE_OUTCOMES),
        var_name="compliance_type",
        value_name="value",
    )
    long["is_noncompliant"] = long["compliance_type"].map(COMPLIANCE_OUTCOMES).astype(np.int8)
    long["is_compliant"] = 1 - long["is_noncompliant"]
    long["stack_unit_compliance"] = (
        long["stack_unit"] + "||" + long["is_noncompliant"].astype(str)
    )
    long["stack_event_compliance"] = (
        long["stack_e"] + "||" + long["is_noncompliant"].astype(str)
    )
    columns = add_event_dummies(
        long,
        event_weeks,
        reference_week,
        [("compliant", "is_compliant"), ("noncompliant", "is_noncompliant")],
        arms,
        "encounter_type" if arms != (None,) else None,
    )
    fit = fit_ppml(
        long,
        columns,
        ["stack_unit_compliance", "stack_event_compliance"],
        cluster,
        "compliance",
        quiet=quiet,
    )
    return fit, columns


def build_event_panel(pairs, event_weeks, weekly_panel):
    pairs = pairs.reset_index(drop=True).copy()
    pairs["pair_row"] = np.arange(len(pairs))
    expanded = pairs.loc[pairs.index.repeat(len(event_weeks))].copy()
    expanded["e"] = np.tile(event_weeks, len(pairs))
    expanded["widx"] = (expanded["anchor_widx"] + expanded["e"]).astype(np.int32)
    output = expanded.merge(
        weekly_panel,
        left_on=["unit_id", "widx"],
        right_on=["machine_id", "widx"],
        how="left",
    )
    incomplete = output.loc[output[ADULT_OUTCOME].isna(), "pair_row"].unique()
    output = output[~output["pair_row"].isin(incomplete)].drop(columns="machine_id")
    return output, len(incomplete)


def summarize_trajectory(frame, id_column, outcome, group_columns, binary=False):
    data = frame[group_columns + [id_column, outcome]].copy()
    values = pd.to_numeric(data[outcome], errors="coerce").fillna(0.0)
    data["value"] = (values > 0).astype(float) if binary else np.log1p(values)
    summary = data.groupby(group_columns)["value"].agg(["mean", "sem"]).reset_index()
    counts = data.groupby(group_columns)[id_column].nunique().rename("n").reset_index()
    return summary.merge(counts, on=group_columns)


def describe_devices(ids, demo_lookup, machine_stats, platform_lookup):
    ids = pd.Index(pd.unique(pd.Series(list(ids))))
    demo = demo_lookup.reindex(ids)
    activity = machine_stats.reindex(ids)
    platform = platform_lookup.reindex(ids)["platform_group"]
    age = pd.to_numeric(demo["age"], errors="coerce")
    output = {
        "Devices": len(ids),
        "Age (mean)": age.mean(),
        "Age (s.d.)": age.std(),
        "Female (%)": 100 * (demo["gender"] == "Female").mean(),
        "Male (%)": 100 * (demo["gender"] == "Male").mean(),
        "Children present (%)": 100 * demo["children_present"].astype(str).str.contains("Yes", case=False).mean(),
        "Android (%)": 100 * (platform == "Android").mean(),
        "iOS (%)": 100 * (platform == "iOS").mean(),
        "Total browsing (min/wk)": activity["mean_total_w"].mean() / 60,
        "XXX browsing (min/wk)": activity["mean_xxx_w"].mean() / 60,
        "XXX share of total": activity["xxx_share"].mean(),
        "VPN ever used (%)": 100 * activity["vpn_ever"].mean(),
        "Tenure (weeks)": activity["tenure"].median(),
    }
    for category, share in demo["hh_income"].value_counts(normalize=True).items():
        output[f"Income: {category}"] = 100 * share
    for category, share in demo["hh_size"].value_counts(normalize=True).items():
        output[f"Household size: {category}"] = 100 * share
    return output


def implied_percent(estimate):
    return 100 * (np.exp(estimate) - 1)


def save_figure(fig, name):
    path = FIGURE_DIR / name
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {path}")


# =============================================================================
# 1. SHARED DATA
# =============================================================================

started = time.time()
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
FIGURE_DIR.mkdir(parents=True, exist_ok=True)
TABLE_DIR.mkdir(parents=True, exist_ok=True)

required_inputs = [
    ACTIVITY_PANEL_PATH,
    COMPLIANCE_PANEL_PATH,
    ENCOUNTER_PANEL_PATH,
    DOMAIN_PANEL_PATH,
    PLATFORM_PANEL_PATH,
]
missing_inputs = [str(path) for path in required_inputs if not path.exists()]
if missing_inputs:
    raise FileNotFoundError(
        "Missing pipeline inputs:\n  " + "\n  ".join(missing_inputs)
        + "\nPlace them under the input directory or change the paths at the top of the script."
    )

print("[1/8] Loading and preparing the shared data")
robust = pd.read_parquet(ACTIVITY_PANEL_PATH)
robust["week"] = pd.to_datetime(robust["week"], utc=True)
robust["widx"] = week_index(robust["week"])
if robust.duplicated(["machine_id", "widx"]).any():
    raise ValueError("The activity panel contains duplicate machine-week rows.")

expected_columns = [ADULT_OUTCOME, TOTAL_DURATION, VPN_OUTCOME] + DEMOGRAPHICS
missing_columns = [column for column in expected_columns if column not in robust]
if missing_columns:
    raise KeyError(f"Activity panel is missing columns: {missing_columns}")

compliance = pd.read_parquet(COMPLIANCE_PANEL_PATH)
compliance["week"] = pd.to_datetime(compliance["week"], utc=True)
compliance["widx"] = week_index(compliance["week"])
robust = robust.merge(
    compliance[["machine_id", "widx"] + COMPLIANCE_COLUMNS],
    on=["machine_id", "widx"],
    how="left",
)
compliance_rows_filled = int(robust["total_xxx_consumption"].isna().sum())
robust[COMPLIANCE_COLUMNS] = robust[COMPLIANCE_COLUMNS].fillna(0.0)

reconciliation_error = (
    robust["compliant_xxx_consumption"]
    + robust["noncompliant_xxx_consumption"]
    + robust["uncategorized_xxx_consumption"]
    - robust["total_xxx_consumption"]
).abs().max()
if reconciliation_error > 1e-6:
    print(f"  warning: maximum compliance reconciliation error is {reconciliation_error:.4f}")

nonadult = robust[TOTAL_DURATION] - robust[ADULT_OUTCOME]
if (nonadult < -1.0).mean() >= 0.001:
    raise ValueError("Total browsing does not appear to include adult browsing.")
robust["nonxxx_duration_w"] = nonadult.clip(lower=0.0)

widx_min = int(robust["widx"].min())
widx_max = int(robust["widx"].max())
demo_lookup = (
    robust.sort_values("widx").groupby("machine_id")[DEMOGRAPHICS].first()
)

machine_week = robust[[
    "machine_id", "widx", TOTAL_DURATION, ADULT_OUTCOME, "nonxxx_duration_w", VPN_OUTCOME
]].copy()
machine_week["vpn_active"] = (machine_week[VPN_OUTCOME].fillna(0) > 0).astype(np.int8)
machine_stats = machine_week.groupby("machine_id").agg(
    tenure_weeks=("widx", "nunique"),
    mean_total_w=(TOTAL_DURATION, "mean"),
    mean_xxx_w=(ADULT_OUTCOME, "mean"),
    vpn_weeks=("vpn_active", "sum"),
)
machine_stats["vpn_ever"] = (machine_stats["vpn_weeks"] > 0).astype(float)
machine_stats["xxx_share"] = (
    machine_stats["mean_xxx_w"] / machine_stats["mean_total_w"].replace(0, np.nan)
)

weeks = robust[["machine_id", "widx"]].sort_values(["machine_id", "widx"])
rank = weeks.groupby("machine_id").cumcount()
count = weeks.groupby("machine_id")["widx"].transform("size")
interior = weeks[(rank > 0) & (rank < count - 1)].copy()
new_run = interior["machine_id"].ne(interior["machine_id"].shift()) | interior["widx"].diff().ne(1)
interior["run"] = new_run.cumsum()
machine_stats["tenure"] = (
    interior.groupby(["machine_id", "run"]).size().groupby(level=0).max()
    .reindex(machine_stats.index).fillna(0.0).astype(float)
)

platform_lookup = pd.read_parquet(PLATFORM_PANEL_PATH).set_index("machine_id")
if platform_lookup.index.duplicated().any():
    raise ValueError("The platform input contains duplicate machine IDs.")

gate_encounters = pd.read_parquet(ENCOUNTER_PANEL_PATH)
gate_encounters["calendar_week"] = pd.to_datetime(gate_encounters["calendar_week"], utc=True)
gate_encounters["anchor_widx"] = week_index(gate_encounters["calendar_week"])

top_domains = pd.read_parquet(DOMAIN_PANEL_PATH)
top_domains["calendar_month"] = pd.to_datetime(top_domains["calendar_month"], utc=True)
top_domains["month_idx"] = (
    top_domains["calendar_month"].dt.year * 12 + top_domains["calendar_month"].dt.month
)
top_domains["domain_set"] = [
    frozenset(domain for domain in row if isinstance(domain, str) and domain)
    for row in top_domains[["domain_1", "domain_2", "domain_3"]].itertuples(index=False, name=None)
]
domain_lookup = top_domains.set_index(["machine_id", "month_idx"])["domain_set"].to_dict()

print(f"  activity panel: {len(robust):,} rows, {robust['machine_id'].nunique():,} devices")
print(f"  observed weeks: {widx_min} through {widx_max}")


# =============================================================================
# 2. STUDY 1 SAMPLE AND BALANCE
# =============================================================================

print("[2/8] Building the Study 1 sample and balance results")

# Study 1 stacked panel --------------------------------------------------------
s1_columns = [
    ADULT_OUTCOME, TOTAL_DURATION, "nonxxx_duration_w", VPN_OUTCOME,
    "compliant_xxx_consumption", "noncompliant_xxx_consumption",
]
s1_panel = robust[["machine_id", "widx"] + s1_columns].copy()
s1_panel["state"] = s1_panel["machine_id"].map(demo_lookup["state"])
s1_panel = s1_panel[
    s1_panel["state"].notna() & ~s1_panel["state"].isin(EXCLUDED_STATES)
]
state_of_machine = s1_panel.groupby("machine_id")["state"].first()
s1_cohorts = {
    state: law_week for state, law_week in sorted(LAW_WEEK.items())
    if law_week - S1_PRE_WEEKS >= widx_min and law_week + S1_POST_WEEKS <= widx_max
}

observed_weeks = (
    s1_panel[["machine_id", "widx"]].drop_duplicates().sort_values(["machine_id", "widx"])
)
observed_weeks["new_run"] = (
    observed_weeks["machine_id"].ne(observed_weeks["machine_id"].shift())
    | observed_weeks.groupby("machine_id")["widx"].diff().ne(1)
)
observed_weeks["run_id"] = observed_weeks.groupby("machine_id")["new_run"].cumsum()
run_bounds = (
    observed_weeks.groupby(["machine_id", "run_id"])["widx"]
    .agg(run_start="min", run_end="max").reset_index()
)
run_map = observed_weeks[["machine_id", "widx", "run_id"]]

rng = np.random.default_rng(RANDOM_SEED)
s1_frames = []
s1_unrestricted_frames = []
s1_cohort_rows = []
for state, cohort_week in tqdm(sorted(s1_cohorts.items()), desc="Study 1 stacks"):
    control_states = {
        candidate_state for candidate_state in state_of_machine.unique()
        if LAW_WEEK.get(candidate_state) is None
        or LAW_WEEK[candidate_state] > cohort_week + S1_POST_WEEKS + S1_POST_BUFFER
    }
    candidates = state_of_machine.index[
        (state_of_machine == state) | state_of_machine.isin(control_states)
    ]
    treated_ids = candidates[state_of_machine.loc[candidates] == state]
    control_ids = candidates[state_of_machine.loc[candidates] != state]
    if S1_CONTROL_SAMPLE_SIZE is not None and len(control_ids) > S1_CONTROL_SAMPLE_SIZE:
        control_ids = pd.Index(rng.choice(control_ids, S1_CONTROL_SAMPLE_SIZE, replace=False))

    stack = s1_panel[
        s1_panel["machine_id"].isin(set(treated_ids) | set(control_ids))
        & s1_panel["widx"].between(cohort_week - S1_PRE_WEEKS, cohort_week + S1_POST_WEEKS)
    ].copy()
    stack["e"] = (stack["widx"] - cohort_week).astype(np.int16)
    stack["stack_id"] = state
    stack["treated_group"] = (stack["state"] == state).astype(np.int8)

    stack = stack.merge(run_map, on=["machine_id", "widx"], how="left")
    stack = stack.merge(run_bounds, on=["machine_id", "run_id"], how="left")
    left_edge_is_real = stack["run_start"] >= cohort_week - S1_PRE_WEEKS
    right_edge_is_real = stack["run_end"] <= cohort_week + S1_POST_WEEKS
    left_cutoff = np.where(
        left_edge_is_real, stack["run_start"] + S1_PRE_BUFFER, cohort_week - S1_PRE_WEEKS
    )
    right_cutoff = np.where(
        right_edge_is_real, stack["run_end"] - S1_POST_BUFFER, cohort_week + S1_POST_WEEKS
    )
    stack = stack[(stack["widx"] >= left_cutoff) & (stack["widx"] <= right_cutoff)]
    stack = stack.drop(columns=["run_id", "run_start", "run_end"])

    observations = stack.groupby("machine_id")["e"].agg(
        pre=lambda values: int((values < 0).sum()),
        post=lambda values: int((values >= 0).sum()),
    )
    eligible = observations.index[
        (observations["pre"] >= S1_MIN_PRE_OBSERVATIONS)
        & (observations["post"] >= S1_MIN_POST_OBSERVATIONS)
    ]
    stack = stack[stack["machine_id"].isin(eligible)]

    pre = stack[stack["e"] < 0]
    pre_features = pre.groupby("machine_id").agg(
        **{
            "pre|log1p_metric": (ADULT_OUTCOME, lambda values: np.log1p(values).mean()),
            "pre|log1p_nonxxx": ("nonxxx_duration_w", lambda values: np.log1p(values).mean()),
            "pre|vpn_window": (VPN_OUTCOME, lambda values: float((values > 0).any())),
            "pre|adult_any": (ADULT_OUTCOME, lambda values: float((values > 0).any())),
        }
    ).reset_index()

    s1_unrestricted_frames.append(stack.copy())
    adult_consumers = pre_features.loc[pre_features["pre|adult_any"] > 0, "machine_id"]
    stack = stack[stack["machine_id"].isin(adult_consumers)]
    stack = stack.merge(pre_features, on="machine_id", how="left")
    s1_frames.append(stack)
    s1_cohort_rows.append({
        "state": state,
        "treated": stack.loc[stack["treated_group"] == 1, "machine_id"].nunique(),
        "controls": stack.loc[stack["treated_group"] == 0, "machine_id"].nunique(),
    })

s1_reg_panel = pd.concat(s1_frames, ignore_index=True)
s1_unrestricted_panel = pd.concat(s1_unrestricted_frames, ignore_index=True)
s1_reg_panel["stack_unit"] = s1_reg_panel["stack_id"] + "||" + s1_reg_panel["machine_id"].astype(str)
s1_reg_panel["stack_e"] = s1_reg_panel["stack_id"] + "||" + s1_reg_panel["e"].astype(str)

s1_instances = s1_reg_panel[[
    "stack_id", "machine_id", "treated_group", "pre|log1p_metric", "pre|log1p_nonxxx"
]].drop_duplicates(["stack_id", "machine_id"])
s1_instances = add_demo_features(
    s1_instances, "machine_id", demo_lookup, machine_stats, platform_lookup
)
s1_balance_columns = [
    "demo|age", "demo|male", "demo|children", "demo|hh_income_ord",
    "demo|hh_size_ord", "pre|vpn_ever", "pre|tenure",
    "pre|log1p_metric", "pre|log1p_nonxxx",
]
s1_balance_rows = []
for state, group in s1_instances.groupby("stack_id"):
    treated = group[group["treated_group"] == 1]
    control = group[group["treated_group"] == 0]
    for column in s1_balance_columns:
        s1_balance_rows.append({
            "state": state,
            "covariate": column,
            "smd": standardized_difference(treated[column], control[column]),
        })
s1_balance = pd.DataFrame(s1_balance_rows)

s1_device_role = s1_reg_panel.groupby("machine_id")["treated_group"].max()
s1_treated_ids = s1_device_role.index[s1_device_role == 1]
s1_control_ids = s1_device_role.index[s1_device_role == 0]
print(
    f"  Study 1: {s1_reg_panel['stack_id'].nunique()} stacks, "
    f"{len(s1_treated_ids):,} treated devices, {len(s1_control_ids):,} control devices"
)


# =============================================================================
# 3. STUDY 2 SAMPLE, MATCHING, AND BALANCE
# =============================================================================

print("[3/8] Building the Study 2 sample, matching, and balance results")

# Study 2 qualification and matching ------------------------------------------
def active_law(state, date):
    if state not in LAW_DATES:
        return False
    effective_date, enforced = LAW_DATES[state]
    return enforced and pd.notna(date) and date >= pd.Timestamp(effective_date, tz="UTC")


s2_panel_columns = [
    ADULT_OUTCOME, TOTAL_DURATION, "nonxxx_duration_w", VPN_OUTCOME,
    "compliant_xxx_consumption", "noncompliant_xxx_consumption",
]
s2_weekly = robust[["machine_id", "widx"] + s2_panel_columns].copy()

has_adult_domain = (
    gate_encounters["immediate_xxx_domain_pre_encounter"].notna()
    | gate_encounters["immediate_xxx_domain_post_encounter"].notna()
)
qualified_encounters = (
    gate_encounters.loc[has_adult_domain]
    .sort_values("ss2k")
    .drop_duplicates(["machine_id", "calendar_week", "encounter_type"])
    .copy()
)
qualified_encounters["home_state"] = qualified_encounters["machine_id"].map(demo_lookup["state"])
law_valid = [
    encounter_type not in S2_LAW_FILTER_ARMS or active_law(state, date)
    for encounter_type, state, date in zip(
        qualified_encounters["encounter_type"],
        qualified_encounters["home_state"],
        qualified_encounters["calendar_week"],
    )
]
s2_law_filter_total = len(qualified_encounters)
s2_law_filter_kept = int(np.sum(law_valid))
qualified_encounters = qualified_encounters[law_valid].drop(columns="home_state")

all_encountered = set(gate_encounters["machine_id"])
all_devices = set(s2_weekly["machine_id"])
never_candidates = all_devices - all_encountered
continuity_weeks = S2_PRE_BUFFER + S2_PRE_WEEKS + 1 + S2_POST_WEEKS + S2_POST_BUFFER

never_weeks = (
    s2_weekly[s2_weekly["machine_id"].isin(never_candidates)][["machine_id", "widx"]]
    .sort_values(["machine_id", "widx"])
)
never_weeks["position"] = never_weeks.groupby("machine_id").cumcount()
never_weeks["first_week"] = never_weeks.groupby("machine_id")["widx"].transform("first")
never_head = never_weeks[never_weeks["position"] < continuity_weeks].copy()
never_head["consecutive"] = never_head["widx"] == never_head["first_week"] + never_head["position"]
never_summary = never_head.groupby("machine_id").agg(
    observed=("consecutive", "size"),
    consecutive=("consecutive", "all"),
    first_week=("first_week", "first"),
)
never_qualified = never_summary[
    (never_summary["observed"] == continuity_weeks) & never_summary["consecutive"]
].reset_index()
never_qualified["anchor_widx"] = (
    never_qualified["first_week"] + S2_PRE_BUFFER + S2_PRE_WEEKS
)

week_sets = s2_weekly.groupby("machine_id")["widx"].agg(lambda values: frozenset(values)).to_dict()
encounters_by_device = dict(tuple(qualified_encounters.sort_values("anchor_widx").groupby("machine_id")))
treated_rows = []
for machine_id in tqdm(sorted(all_encountered & all_devices), desc="Study 2 qualification"):
    device_encounters = encounters_by_device.get(machine_id)
    device_weeks = week_sets.get(machine_id, frozenset())
    if device_encounters is None:
        continue
    selected = None
    for arm in S2_ARM_PRIORITY:
        arm_encounters = device_encounters[device_encounters["encounter_type"] == arm]
        for encounter_number, row in enumerate(arm_encounters.itertuples(), start=1):
            anchor = int(row.anchor_widx)
            needed = range(
                anchor - (S2_PRE_BUFFER + S2_PRE_WEEKS),
                anchor - (S2_PRE_BUFFER + S2_PRE_WEEKS) + continuity_weeks,
            )
            if all(week in device_weeks for week in needed):
                selected = {
                    "machine_id": machine_id,
                    "encounter_type": arm,
                    "anchor_widx": anchor,
                    "encounter_number": encounter_number,
                }
                break
        if selected is not None:
            break
    if selected is not None:
        treated_rows.append(selected)

treated_qualified = pd.DataFrame(treated_rows)
if S2_REQUIRE_TRUE_FIRST_ENCOUNTER:
    prior_reference = gate_encounters.copy()
    prior_reference["home_state"] = prior_reference["machine_id"].map(demo_lookup["state"])
    prior_valid = [
        encounter_type not in S2_LAW_FILTER_ARMS or active_law(state, date)
        for encounter_type, state, date in zip(
            prior_reference["encounter_type"],
            prior_reference["home_state"],
            prior_reference["calendar_week"],
        )
    ]
    prior_reference = prior_reference[prior_valid]
    prior_weeks = (
        prior_reference.sort_values("anchor_widx").groupby("machine_id")["anchor_widx"].apply(list).to_dict()
    )
    treated_qualified["true_first"] = [
        not any(previous < anchor for previous in prior_weeks.get(machine_id, []))
        for machine_id, anchor in zip(treated_qualified["machine_id"], treated_qualified["anchor_widx"])
    ]
    treated_qualified = treated_qualified[
        (treated_qualified["encounter_number"] == 1) & treated_qualified["true_first"]
    ].reset_index(drop=True)

treated_pairs = treated_qualified.rename(columns={"machine_id": "unit_id"})[
    ["unit_id", "anchor_widx", "encounter_type"]
]
treated_panel, incomplete_treated = build_event_panel(
    treated_pairs, np.array(S2_EVENT_WEEKS), s2_weekly
)
if incomplete_treated:
    raise ValueError("Study 2 treated qualification produced incomplete event windows.")

never_pairs = never_qualified.rename(columns={"machine_id": "unit_id"})[
    ["unit_id", "anchor_widx"]
]
never_panel, incomplete_never = build_event_panel(
    never_pairs, np.array(S2_EVENT_WEEKS), s2_weekly
)
if incomplete_never:
    raise ValueError("Study 2 control qualification produced incomplete event windows.")

pre_control_mean = never_panel[never_panel["e"] <= -1].groupby("unit_id")[ADULT_OUTCOME].mean()
control_threshold = pre_control_mean.quantile(S2_CONTROL_POOL_MIN_QUANTILE)
control_pool_ids = np.array(sorted(pre_control_mean.index[pre_control_mean >= control_threshold]))
control_pool_panel = never_panel[never_panel["unit_id"].isin(control_pool_ids)]

needed_ids = set(control_pool_ids) | set(treated_qualified["machine_id"])
pivot_source = s2_weekly[s2_weekly["machine_id"].isin(needed_ids)]
all_week_columns = np.arange(int(s2_weekly["widx"].min()), int(s2_weekly["widx"].max()) + 1)
base_pivot = (
    pivot_source.pivot(index="machine_id", columns="widx", values=ADULT_OUTCOME)
    .reindex(columns=all_week_columns)
)
present = base_pivot.notna().to_numpy()
row_for_device = {machine_id: row for row, machine_id in enumerate(base_pivot.index)}
first_column_week = int(all_week_columns[0])

match_values = {}
balance_values = {}
for metric in S2_MATCH_METRICS:
    pivot = (
        pivot_source.pivot(index="machine_id", columns="widx", values=metric)
        .reindex(index=base_pivot.index, columns=all_week_columns)
        .fillna(0.0)
    )
    match_values[metric] = np.log1p(pivot).to_numpy() if S2_DISTANCE_SPACE == "log1p" else pivot.to_numpy()
    balance_values[metric] = np.log1p(pivot).to_numpy()

control_rows = np.array([row_for_device[machine_id] for machine_id in control_pool_ids])
control_present = present[control_rows]
control_match_values = {
    metric: values[control_rows] for metric, values in match_values.items()
}

inverse_covariance = None
if S2_DISTANCE == "mahalanobis":
    min_offset = int(S2_MATCH_WEEKS.min())
    max_offset = int(S2_MATCH_WEEKS.max())
    first_anchor_position = max(0, -min_offset)
    last_anchor_position = min(len(all_week_columns), len(all_week_columns) - max_offset)
    valid_windows = np.ones(
        (len(control_rows), last_anchor_position - first_anchor_position), dtype=bool
    )
    for offset in S2_MATCH_WEEKS:
        valid_windows &= control_present[
            :, first_anchor_position + offset:last_anchor_position + offset
        ]
    control_index, anchor_index = np.nonzero(valid_windows)
    pooled_features = np.stack([
        control_match_values[metric][
            control_index, anchor_index + first_anchor_position + offset
        ]
        for metric in S2_MATCH_METRICS for offset in S2_MATCH_WEEKS
    ], axis=1)
    inverse_covariance = np.linalg.pinv(np.cov(pooled_features, rowvar=False))

match_rows = []
caliper_excluded = []
for anchor, anchor_group in tqdm(
    list(treated_qualified.groupby("anchor_widx")), desc="Study 2 matching"
):
    match_positions = anchor - first_column_week + S2_MATCH_WEEKS
    event_positions = anchor - first_column_week + np.array(S2_EVENT_WEEKS)
    if event_positions.min() < 0 or event_positions.max() >= len(all_week_columns):
        continue
    candidate_mask = control_present[:, event_positions].all(axis=1)
    candidate_ids = control_pool_ids[candidate_mask]
    if len(candidate_ids) < S2_MIN_CANDIDATES:
        continue
    candidate_features = np.concatenate([
        control_match_values[metric][candidate_mask][:, match_positions]
        for metric in S2_MATCH_METRICS
    ], axis=1)
    reference_date = EPOCH + pd.Timedelta(weeks=int(anchor))
    reference_month = reference_date.year * 12 + reference_date.month + S2_DOMAIN_MONTH_OFFSET
    candidate_domains = [
        domain_lookup.get((candidate_id, reference_month), frozenset())
        for candidate_id in candidate_ids
    ]

    for row in anchor_group.itertuples():
        treated_row = row_for_device[row.machine_id]
        if not present[treated_row, event_positions].all():
            continue
        treated_features = np.concatenate([
            match_values[metric][treated_row, match_positions]
            for metric in S2_MATCH_METRICS
        ]).reshape(1, -1)
        if S2_DISTANCE == "mahalanobis":
            raw_distance = cdist(
                treated_features, candidate_features, metric="mahalanobis", VI=inverse_covariance
            )[0]
        else:
            raw_distance = cdist(treated_features, candidate_features, metric="euclidean")[0]
        distance = raw_distance / np.sqrt(len(S2_MATCH_METRICS) * len(S2_MATCH_WEEKS))
        eligible = np.flatnonzero(distance <= S2_CALIPER)
        if not len(eligible):
            caliper_excluded.append((row.machine_id, row.encounter_type, float(distance.min())))
            continue

        treated_domains = domain_lookup.get((row.machine_id, reference_month), frozenset())
        overlap = np.array([len(treated_domains & domains) for domains in candidate_domains])
        score = distance[eligible] - S2_DOMAIN_WEIGHT * overlap[eligible]
        selected = eligible[np.argsort(score, kind="stable")[:S2_MATCHES_PER_TREATED]]
        for selected_row in selected:
            match_rows.append({
                "machine_id": row.machine_id,
                "anchor_widx": anchor,
                "encounter_type": row.encounter_type,
                "control_id": candidate_ids[selected_row],
                "trajectory_distance": float(distance[selected_row]),
                "domain_overlap": int(overlap[selected_row]),
            })

matches = pd.DataFrame(match_rows)
caliper_df = pd.DataFrame(
    caliper_excluded, columns=["machine_id", "encounter_type", "best_distance"]
)


def study2_feature_frame(ids, anchors):
    rows = np.array([row_for_device[machine_id] for machine_id in ids])
    positions = anchors[:, None] - first_column_week + S2_MATCH_WEEKS[None, :]
    features = {}
    for metric in S2_MATCH_METRICS:
        values = balance_values[metric][rows[:, None], positions]
        for index, offset in enumerate(S2_MATCH_WEEKS):
            features[f"match|log1p_{metric}@e{int(offset)}"] = values[:, index]
    output = pd.DataFrame(features)
    output["machine_id"] = ids
    return add_demo_features(
        output, "machine_id", demo_lookup, machine_stats, platform_lookup
    )


control_anchor = never_qualified.set_index("machine_id")["anchor_widx"]
unmatched_features = study2_feature_frame(
    control_pool_ids, control_anchor.reindex(control_pool_ids).to_numpy(dtype=int)
)
s2_balance_tables = {}
for arm in S2_ARMS:
    arm_matches = matches[matches["encounter_type"] == arm]
    treated_instances = arm_matches[["machine_id", "anchor_widx"]].drop_duplicates()
    treated_features = study2_feature_frame(
        treated_instances["machine_id"].to_numpy(),
        treated_instances["anchor_widx"].to_numpy(dtype=int),
    )
    matched_features = study2_feature_frame(
        arm_matches["control_id"].to_numpy(),
        arm_matches["anchor_widx"].to_numpy(dtype=int),
    )
    feature_columns = [
        column for column in treated_features
        if column.startswith(("match|", "demo|", "pre|"))
    ]
    s2_balance_tables[arm] = {}
    for pool_name, controls in [
        ("matched", matched_features), ("unmatched", unmatched_features)
    ]:
        s2_balance_tables[arm][pool_name] = pd.DataFrame({
            "smd": [
                standardized_difference(treated_features[column], controls[column])
                for column in feature_columns
            ]
        }, index=feature_columns)

treated_membership = treated_qualified.rename(columns={"machine_id": "unit_id"})[
    ["unit_id", "anchor_widx", "encounter_type"]
].copy()
treated_membership["role"] = "treated"
treated_membership["stack_machine"] = treated_membership["unit_id"]
control_membership = matches.rename(
    columns={"control_id": "unit_id", "machine_id": "stack_machine"}
)[["unit_id", "anchor_widx", "encounter_type", "stack_machine"]].copy()
control_membership["role"] = "control"
membership = pd.concat([treated_membership, control_membership], ignore_index=True)
membership = membership.drop_duplicates([
    "stack_machine", "anchor_widx", "encounter_type", "unit_id", "role"
])
membership["stack_id"] = (
    membership["stack_machine"].astype(str) + "|"
    + membership["anchor_widx"].astype(str) + "|"
    + membership["encounter_type"]
)
s2_reg_panel, _ = build_event_panel(
    membership[[
        "unit_id", "anchor_widx", "encounter_type", "role", "stack_id", "stack_machine"
    ]],
    np.array(S2_EVENT_WEEKS),
    s2_weekly,
)
control_counts = (
    s2_reg_panel[["stack_id", "unit_id", "role"]].drop_duplicates()
    .groupby("stack_id")["role"].apply(lambda values: (values == "control").sum())
)
s2_reg_panel = s2_reg_panel[~s2_reg_panel["stack_id"].isin(control_counts[control_counts == 0].index)].copy()
s2_reg_panel["treated_group"] = (s2_reg_panel["role"] == "treated").astype(np.int8)
s2_reg_panel["stack_unit"] = s2_reg_panel["stack_id"] + "||" + s2_reg_panel["unit_id"].astype(str)
s2_reg_panel["stack_e"] = s2_reg_panel["stack_id"] + "||" + s2_reg_panel["e"].astype(str)

s2_stack_counts = s2_reg_panel.drop_duplicates("stack_id")["encounter_type"].value_counts()
s2_treated_by_arm = {
    arm: matches.loc[matches["encounter_type"] == arm, "machine_id"].unique()
    for arm in S2_ARMS
}
s2_control_ids = matches["control_id"].unique()
print(
    f"  Study 2: {s2_reg_panel['stack_id'].nunique():,} stacks, "
    f"{s2_reg_panel['unit_id'].nunique():,} devices"
)


# =============================================================================
# 4. DESCRIPTIVE TRAJECTORIES
# =============================================================================

print("[4/8] Summarizing the descriptive trajectories")

# Trajectories retained for the paper figure.
trajectories = {}
trajectory_outcomes = [
    "nonxxx_duration_w",
    ADULT_OUTCOME,
    "compliant_xxx_consumption",
    "noncompliant_xxx_consumption",
]

for outcome in trajectory_outcomes:
    summary = summarize_trajectory(
        s1_reg_panel, "machine_id", outcome, ["treated_group", "e"]
    )
    for treated_group, label in [(1, "treated"), (0, "control")]:
        trajectories[("S1", outcome, label, None)] = (
            summary[summary["treated_group"] == treated_group]
            .drop(columns="treated_group").sort_values("e")
        )

s1_vpn_trajectory = summarize_trajectory(
    s1_unrestricted_panel, "machine_id", VPN_OUTCOME,
    ["treated_group", "e"], binary=True,
)
for treated_group, label in [(1, "treated"), (0, "control")]:
    trajectories[("S1", "vpn_any", label, None)] = (
        s1_vpn_trajectory[s1_vpn_trajectory["treated_group"] == treated_group]
        .drop(columns="treated_group").sort_values("e")
    )

s2_treated_trajectory = s2_reg_panel[s2_reg_panel["role"] == "treated"]
s2_control_trajectory = s2_reg_panel[s2_reg_panel["role"] == "control"]
for outcome in trajectory_outcomes:
    trajectories[("S2", outcome, "treated", None)] = summarize_trajectory(
        s2_treated_trajectory, "unit_id", outcome, ["e"]
    ).sort_values("e")
    trajectories[("S2", outcome, "matched_control", None)] = summarize_trajectory(
        s2_control_trajectory, "unit_id", outcome, ["e"]
    ).sort_values("e")

trajectories[("S2", "vpn_any", "treated", None)] = summarize_trajectory(
    s2_treated_trajectory, "unit_id", VPN_OUTCOME, ["e"], binary=True
).sort_values("e")
trajectories[("S2", "vpn_any", "matched_control", None)] = summarize_trajectory(
    s2_control_trajectory, "unit_id", VPN_OUTCOME, ["e"], binary=True
).sort_values("e")


# =============================================================================
# 5. STUDY 1 ESTIMATES
# =============================================================================

print("[5/8] Estimating the Study 1 results")
s1_main_fit, s1_main_columns = estimate_main(
    s1_reg_panel,
    ADULT_OUTCOME,
    S1_EVENT_WEEKS,
    S1_REFERENCE_WEEK,
    (None,),
    "state",
)
s1_main_table = coefficient_table(s1_main_fit, s1_main_columns, "main")
s1_main_weights = average_weights(
    s1_main_columns, s1_main_fit, "main", S1_POST_AVERAGE_WEEKS
)
s1_main_post = linear_combination(s1_main_fit, s1_main_weights)

s1_placebo_fit, s1_placebo_columns = estimate_main(
    s1_reg_panel,
    "nonxxx_duration_w",
    S1_EVENT_WEEKS,
    S1_REFERENCE_WEEK,
    (None,),
    "state",
)
s1_placebo_table = coefficient_table(s1_placebo_fit, s1_placebo_columns, "main")
s1_placebo_weights = average_weights(
    s1_placebo_columns, s1_placebo_fit, "main", S1_POST_AVERAGE_WEEKS
)
s1_placebo_post = linear_combination(s1_placebo_fit, s1_placebo_weights)

s1_compliance_fit, s1_compliance_columns = estimate_compliance(
    s1_reg_panel,
    S1_EVENT_WEEKS,
    S1_REFERENCE_WEEK,
    (None,),
    "state",
)
s1_compliance_tables = {
    series: coefficient_table(s1_compliance_fit, s1_compliance_columns, series)
    for series in ("compliant", "noncompliant")
}
s1_compliance_tables["difference"] = compliance_difference_table(
    s1_compliance_fit, (None,), S1_EVENT_WEEKS, S1_REFERENCE_WEEK
)[None]

s1_compliance_post = {}
s1_compliance_post_weights = {}
for series in ("compliant", "noncompliant"):
    weights = average_weights(
        s1_compliance_columns,
        s1_compliance_fit,
        series,
        S1_POST_AVERAGE_WEEKS,
    )
    s1_compliance_post_weights[series] = weights
    s1_compliance_post[series] = linear_combination(s1_compliance_fit, weights)

s1_difference_weights = combine_weights(
    (s1_compliance_post_weights["noncompliant"], 1.0),
    (s1_compliance_post_weights["compliant"], -1.0),
)
s1_difference_post = linear_combination(s1_compliance_fit, s1_difference_weights)


# Study 1 VPN, unrestricted sample only.
vpn_panel = s1_unrestricted_panel[[
    "stack_id", "state", "machine_id", "e", "treated_group", VPN_OUTCOME
]].copy()
if VPN_USE_SYMMETRIC_WINDOW:
    vpn_panel = vpn_panel[
        vpn_panel["e"].between(-(S1_POST_WEEKS + 1), S1_POST_WEEKS)
    ]
if VPN_REQUIRE_BALANCED_PANEL:
    required_week_count = vpn_panel["e"].nunique()
    complete = (
        vpn_panel.groupby(["stack_id", "machine_id"])["e"].transform("nunique")
        == required_week_count
    )
    vpn_panel = vpn_panel[complete]

vpn_panel["post"] = (vpn_panel["e"] >= 0).astype(np.int8)
vpn_panel["activations"] = pd.to_numeric(vpn_panel[VPN_OUTCOME], errors="coerce").fillna(0.0)
vpn_cells = (
    vpn_panel.groupby([
        "stack_id", "state", "machine_id", "treated_group", "post"
    ])
    .agg(vpn_activations=("activations", "sum"), weeks=("activations", "size"))
    .reset_index()
)
vpn_cells["vpn_devices"] = (vpn_cells["vpn_activations"] > 0).astype(float)
vpn_cells["e"] = vpn_cells["post"]
vpn_cells["stack_treat"] = vpn_cells["stack_id"] + "||" + vpn_cells["treated_group"].astype(str)
vpn_cells["stack_period"] = vpn_cells["stack_id"] + "||" + vpn_cells["post"].astype(str)
vpn_cells["log_weeks"] = np.log(vpn_cells["weeks"].astype(float))

vpn_results = {}
for outcome in ("vpn_devices", "vpn_activations"):
    frame = vpn_cells[[
        "state", "e", "treated_group", "stack_treat", "stack_period", "log_weeks"
    ]].copy()
    frame["value"] = vpn_cells[outcome].to_numpy()
    columns = add_event_dummies(frame, (0, 1), 0, [("main", None)])
    fit = fit_ppml(
        frame,
        columns,
        ["stack_treat", "stack_period"],
        "state",
        outcome,
        offset=None if VPN_REQUIRE_BALANCED_PANEL else "log_weeks",
    )
    weights = average_weights(columns, fit, "main", (1,))
    vpn_results[outcome] = linear_combination(fit, weights)

vpn_raw = (
    vpn_panel.assign(vpn_any=(vpn_panel["activations"] > 0).astype(float))
    .groupby(["treated_group", "post"])["vpn_any"].mean()
)
print("\n  Study 1 VPN estimates")
for outcome, (estimate, standard_error, p_value) in vpn_results.items():
    print(
        f"  {outcome}: {estimate:+.4f} (se {standard_error:.4f}, "
        f"p {p_value:.4f}, implied {implied_percent(estimate):+.1f}%)"
    )


# =============================================================================
# 6. STUDY 2 ESTIMATES
# =============================================================================

print("[6/8] Estimating the Study 2 results")
s2_main_fit, s2_main_columns = estimate_main(
    s2_reg_panel,
    ADULT_OUTCOME,
    S2_EVENT_WEEKS,
    S2_REFERENCE_WEEK,
    S2_ARMS,
    "unit_id",
)
s2_main_tables = {
    arm: coefficient_table(s2_main_fit, s2_main_columns, "main", arm)
    for arm in S2_ARMS
}
s2_main_weights = {
    arm: average_weights(
        s2_main_columns, s2_main_fit, "main", S2_POST_AVERAGE_WEEKS, arm
    )
    for arm in S2_ARMS
}
s2_main_post = {
    arm: linear_combination(s2_main_fit, weights)
    for arm, weights in s2_main_weights.items()
}
s2_main_gap_weights = combine_weights(
    (s2_main_weights["geo_block"], 1.0),
    (s2_main_weights["age_gate"], -1.0),
)
s2_main_gap = linear_combination(s2_main_fit, s2_main_gap_weights)

s2_compliance_fit, s2_compliance_columns = estimate_compliance(
    s2_reg_panel,
    S2_EVENT_WEEKS,
    S2_REFERENCE_WEEK,
    S2_ARMS,
    "unit_id",
)
s2_compliance_tables = {arm: {} for arm in S2_ARMS}
for arm in S2_ARMS:
    for series in ("compliant", "noncompliant"):
        s2_compliance_tables[arm][series] = coefficient_table(
            s2_compliance_fit, s2_compliance_columns, series, arm
        )
    s2_compliance_tables[arm]["difference"] = compliance_difference_table(
        s2_compliance_fit, (arm,), S2_EVENT_WEEKS, S2_REFERENCE_WEEK
    )[arm]

s2_compliance_weights = {arm: {} for arm in S2_ARMS}
s2_compliance_post = {arm: {} for arm in S2_ARMS}
for arm in S2_ARMS:
    for series in ("compliant", "noncompliant"):
        weights = average_weights(
            s2_compliance_columns,
            s2_compliance_fit,
            series,
            S2_POST_AVERAGE_WEEKS,
            arm,
        )
        s2_compliance_weights[arm][series] = weights
        s2_compliance_post[arm][series] = linear_combination(
            s2_compliance_fit, weights
        )
    difference_weights = combine_weights(
        (s2_compliance_weights[arm]["noncompliant"], 1.0),
        (s2_compliance_weights[arm]["compliant"], -1.0),
    )
    s2_compliance_weights[arm]["difference"] = difference_weights
    s2_compliance_post[arm]["difference"] = linear_combination(
        s2_compliance_fit, difference_weights
    )

s2_compliance_gaps = {}
for series in ("compliant", "noncompliant", "difference"):
    gap_weights = combine_weights(
        (s2_compliance_weights["geo_block"][series], 1.0),
        (s2_compliance_weights["age_gate"][series], -1.0),
    )
    s2_compliance_gaps[series] = linear_combination(s2_compliance_fit, gap_weights)

print("\n  Post-period estimates")
print(f"  Study 1 total: {s1_main_post[0]:+.4f} (se {s1_main_post[1]:.4f})")
print(f"  Study 1 compliance difference: {s1_difference_post[0]:+.4f} (se {s1_difference_post[1]:.4f})")
for arm in S2_ARMS:
    print(f"  Study 2 {arm} total: {s2_main_post[arm][0]:+.4f} (se {s2_main_post[arm][1]:.4f})")
    print(
        f"  Study 2 {arm} compliance difference: "
        f"{s2_compliance_post[arm]['difference'][0]:+.4f} "
        f"(se {s2_compliance_post[arm]['difference'][1]:.4f})"
    )


# =============================================================================
# 7. ROBUSTNESS RESULTS
# =============================================================================

print("[7/8] Estimating robustness results")

# Alternate reference periods -------------------------------------------------
s1_reference_results = {
    S1_REFERENCE_WEEK: {
        "main": s1_main_post,
        "compliant": s1_compliance_post["compliant"],
        "noncompliant": s1_compliance_post["noncompliant"],
        "difference": s1_difference_post,
    }
}
s2_reference_results = {
    S2_REFERENCE_WEEK: {
        "main": s2_main_post,
        "main_gap": s2_main_gap,
        "compliance": s2_compliance_post,
        "compliance_gap": s2_compliance_gaps,
    }
}

if RUN_ALTERNATE_REFERENCE_PERIODS:
    print("  Estimating alternate reference periods")
    for reference_week in S1_ALTERNATE_REFERENCE_WEEKS:
        if reference_week not in S1_EVENT_WEEKS:
            raise ValueError(f"Study 1 reference week {reference_week} is outside the event window.")
        main_fit, main_columns = estimate_main(
            s1_reg_panel,
            ADULT_OUTCOME,
            S1_EVENT_WEEKS,
            reference_week,
            (None,),
            "state",
            quiet=True,
        )
        main_weights = average_weights(
            main_columns, main_fit, "main", S1_POST_AVERAGE_WEEKS
        )
        compliance_fit, compliance_columns = estimate_compliance(
            s1_reg_panel,
            S1_EVENT_WEEKS,
            reference_week,
            (None,),
            "state",
            quiet=True,
        )
        compliance_weights = {}
        compliance_results = {}
        for series in ("compliant", "noncompliant"):
            weights = average_weights(
                compliance_columns,
                compliance_fit,
                series,
                S1_POST_AVERAGE_WEEKS,
            )
            compliance_weights[series] = weights
            compliance_results[series] = linear_combination(compliance_fit, weights)
        difference_weights = combine_weights(
            (compliance_weights["noncompliant"], 1.0),
            (compliance_weights["compliant"], -1.0),
        )
        s1_reference_results[reference_week] = {
            "main": linear_combination(main_fit, main_weights),
            "compliant": compliance_results["compliant"],
            "noncompliant": compliance_results["noncompliant"],
            "difference": linear_combination(compliance_fit, difference_weights),
        }

    for reference_week in S2_ALTERNATE_REFERENCE_WEEKS:
        if reference_week not in S2_EVENT_WEEKS:
            raise ValueError(f"Study 2 reference week {reference_week} is outside the event window.")
        main_fit, main_columns = estimate_main(
            s2_reg_panel,
            ADULT_OUTCOME,
            S2_EVENT_WEEKS,
            reference_week,
            S2_ARMS,
            "unit_id",
            quiet=True,
        )
        main_weights = {
            arm: average_weights(
                main_columns, main_fit, "main", S2_POST_AVERAGE_WEEKS, arm
            )
            for arm in S2_ARMS
        }
        main_results = {
            arm: linear_combination(main_fit, weights)
            for arm, weights in main_weights.items()
        }
        main_gap_weights = combine_weights(
            (main_weights["geo_block"], 1.0),
            (main_weights["age_gate"], -1.0),
        )

        compliance_fit, compliance_columns = estimate_compliance(
            s2_reg_panel,
            S2_EVENT_WEEKS,
            reference_week,
            S2_ARMS,
            "unit_id",
            quiet=True,
        )
        compliance_weights = {arm: {} for arm in S2_ARMS}
        compliance_results = {arm: {} for arm in S2_ARMS}
        for arm in S2_ARMS:
            for series in ("compliant", "noncompliant"):
                weights = average_weights(
                    compliance_columns,
                    compliance_fit,
                    series,
                    S2_POST_AVERAGE_WEEKS,
                    arm,
                )
                compliance_weights[arm][series] = weights
                compliance_results[arm][series] = linear_combination(
                    compliance_fit, weights
                )
            difference_weights = combine_weights(
                (compliance_weights[arm]["noncompliant"], 1.0),
                (compliance_weights[arm]["compliant"], -1.0),
            )
            compliance_weights[arm]["difference"] = difference_weights
            compliance_results[arm]["difference"] = linear_combination(
                compliance_fit, difference_weights
            )

        compliance_gaps = {}
        for series in ("compliant", "noncompliant", "difference"):
            gap_weights = combine_weights(
                (compliance_weights["geo_block"][series], 1.0),
                (compliance_weights["age_gate"][series], -1.0),
            )
            compliance_gaps[series] = linear_combination(compliance_fit, gap_weights)

        s2_reference_results[reference_week] = {
            "main": main_results,
            "main_gap": linear_combination(main_fit, main_gap_weights),
            "compliance": compliance_results,
            "compliance_gap": compliance_gaps,
        }


# Leave-one-out estimates ------------------------------------------------------
s1_loo_rows = []
s2_loo_rows = []
if RUN_LEAVE_ONE_OUT:
    for dropped_state in tqdm(
        sorted(s1_reg_panel["stack_id"].unique()), desc="Study 1 leave-one-out"
    ):
        panel = s1_reg_panel[s1_reg_panel["stack_id"] != dropped_state]
        main_fit, main_columns = estimate_main(
            panel,
            ADULT_OUTCOME,
            S1_EVENT_WEEKS,
            S1_REFERENCE_WEEK,
            (None,),
            "state",
            quiet=True,
        )
        main_weights = average_weights(
            main_columns, main_fit, "main", S1_POST_AVERAGE_WEEKS
        )
        main_result = linear_combination(main_fit, main_weights)

        compliance_fit, compliance_columns = estimate_compliance(
            panel,
            S1_EVENT_WEEKS,
            S1_REFERENCE_WEEK,
            (None,),
            "state",
            quiet=True,
        )
        compliant_weights = average_weights(
            compliance_columns,
            compliance_fit,
            "compliant",
            S1_POST_AVERAGE_WEEKS,
        )
        noncompliant_weights = average_weights(
            compliance_columns,
            compliance_fit,
            "noncompliant",
            S1_POST_AVERAGE_WEEKS,
        )
        difference_result = linear_combination(
            compliance_fit,
            combine_weights(
                (noncompliant_weights, 1.0), (compliant_weights, -1.0)
            ),
        )
        dropped_treated = (
            s1_reg_panel[s1_reg_panel["stack_id"] == dropped_state]
            .groupby("machine_id")["treated_group"].max().eq(1).sum()
        )
        s1_loo_rows.append({
            "dropped_state": dropped_state,
            "n_treated_dropped": int(dropped_treated),
            "main_est": main_result[0],
            "main_se": main_result[1],
            "main_p": main_result[2],
            "diff_est": difference_result[0],
            "diff_se": difference_result[1],
            "diff_p": difference_result[2],
        })

    treated_states = treated_qualified[["machine_id", "encounter_type"]].copy()
    treated_states["state"] = treated_states["machine_id"].map(demo_lookup["state"])
    state_counts = treated_states.groupby(["state", "encounter_type"]).size().unstack(fill_value=0)
    stack_home_state = (
        s2_reg_panel.drop_duplicates("stack_id").set_index("stack_id")["stack_machine"]
        .map(demo_lookup["state"])
    )
    for dropped_state in tqdm(
        sorted(treated_states["state"].dropna().unique()),
        desc="Study 2 leave-one-out",
    ):
        kept_stacks = stack_home_state.index[stack_home_state != dropped_state]
        panel = s2_reg_panel[s2_reg_panel["stack_id"].isin(kept_stacks)]
        main_fit, main_columns = estimate_main(
            panel,
            ADULT_OUTCOME,
            S2_EVENT_WEEKS,
            S2_REFERENCE_WEEK,
            S2_ARMS,
            "unit_id",
            quiet=True,
        )
        main_weights = {
            arm: average_weights(
                main_columns, main_fit, "main", S2_POST_AVERAGE_WEEKS, arm
            )
            for arm in S2_ARMS
        }
        main_results = {
            arm: linear_combination(main_fit, weights)
            for arm, weights in main_weights.items()
        }
        main_gap = linear_combination(
            main_fit,
            combine_weights(
                (main_weights["geo_block"], 1.0),
                (main_weights["age_gate"], -1.0),
            ),
        )

        compliance_fit, compliance_columns = estimate_compliance(
            panel,
            S2_EVENT_WEEKS,
            S2_REFERENCE_WEEK,
            S2_ARMS,
            "unit_id",
            quiet=True,
        )
        difference_weights = {}
        difference_results = {}
        for arm in S2_ARMS:
            compliant_weights = average_weights(
                compliance_columns,
                compliance_fit,
                "compliant",
                S2_POST_AVERAGE_WEEKS,
                arm,
            )
            noncompliant_weights = average_weights(
                compliance_columns,
                compliance_fit,
                "noncompliant",
                S2_POST_AVERAGE_WEEKS,
                arm,
            )
            difference_weights[arm] = combine_weights(
                (noncompliant_weights, 1.0), (compliant_weights, -1.0)
            )
            difference_results[arm] = linear_combination(
                compliance_fit, difference_weights[arm]
            )
        difference_gap = linear_combination(
            compliance_fit,
            combine_weights(
                (difference_weights["geo_block"], 1.0),
                (difference_weights["age_gate"], -1.0),
            ),
        )

        row = {
            "dropped_state": dropped_state,
            "n_treated_dropped": int(state_counts.loc[dropped_state].sum()),
        }
        for arm in S2_ARMS:
            row[f"{arm}_est"], row[f"{arm}_se"], row[f"{arm}_p"] = main_results[arm]
            row[f"{arm}_diff_est"], row[f"{arm}_diff_se"], row[f"{arm}_diff_p"] = difference_results[arm]
        row["gap_est"], row["gap_se"], row["gap_p"] = main_gap
        row["diff_gap_est"], row["diff_gap_se"], row["diff_gap_p"] = difference_gap
        s2_loo_rows.append(row)

s1_loo = pd.DataFrame(s1_loo_rows)
s2_loo = pd.DataFrame(s2_loo_rows)


# =============================================================================
# 8. FINAL FIGURES, TABLES, AND CONSOLE SUMMARY
# =============================================================================

print("[8/8] Building final figures, tables, and summary")
mpl.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": BASE_FONT,
    "axes.titlesize": BASE_FONT,
    "axes.labelsize": BASE_FONT - 1,
    "xtick.labelsize": BASE_FONT - 1,
    "ytick.labelsize": BASE_FONT - 1,
    "legend.fontsize": BASE_FONT - 1,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "pdf.fonttype": 42,
})


# Main numeric table -----------------------------------------------------------
table_results = {
    "Total XXX": [
        s1_main_post,
        s2_main_post["age_gate"],
        s2_main_post["geo_block"],
        s2_main_gap,
    ],
    "Compliant": [
        s1_compliance_post["compliant"],
        s2_compliance_post["age_gate"]["compliant"],
        s2_compliance_post["geo_block"]["compliant"],
        s2_compliance_gaps["compliant"],
    ],
    "Non-comp.": [
        s1_compliance_post["noncompliant"],
        s2_compliance_post["age_gate"]["noncompliant"],
        s2_compliance_post["geo_block"]["noncompliant"],
        s2_compliance_gaps["noncompliant"],
    ],
    "NC $-$ C": [
        s1_difference_post,
        s2_compliance_post["age_gate"]["difference"],
        s2_compliance_post["geo_block"]["difference"],
        s2_compliance_gaps["difference"],
    ],
}

console_rows = []
for outcome, values in table_results.items():
    for design, (estimate, standard_error, p_value) in zip(
        ("Study 1", "Study 2: age verification", "Study 2: geo-block", "Study 2: gap"),
        values,
    ):
        console_rows.append({
            "design": design,
            "outcome": outcome,
            "estimate": estimate,
            "se": standard_error,
            "implied_%": implied_percent(estimate),
            "p": p_value,
        })
print("\nMain paper estimates")
print(pd.DataFrame(console_rows).round(3).to_string(index=False))

main_table_lines = [
    r"\begin{center}",
    r"\resizebox{0.99\columnwidth}{!}{%",
    r"\begin{tabular}{lrrrr}",
    r"\toprule",
    r" & Study 1 & \multicolumn{3}{c}{Study 2} \\",
    r"\cmidrule(lr){2-2} \cmidrule(lr){3-5}",
    r" & Enactment & Age verif. & Geo-block & Gap \\",
    r"\midrule",
]
for row_number, (label, values) in enumerate(table_results.items()):
    estimates = " & ".join(
        f"{estimate:.3f}"
        + (
            "$^{***}$" if p_value < 0.01
            else "$^{**}$" if p_value < 0.05
            else "$^{*}$" if p_value < 0.10
            else ""
        )
        for estimate, _, p_value in values
    )
    standard_errors = " & ".join(f"({standard_error:.3f})" for _, standard_error, _ in values)
    percentages = " & ".join(f"{implied_percent(estimate):.1f}" for estimate, _, _ in values)
    main_table_lines.extend([
        f"{label} & {estimates} \\\\",
        f"\\quad SE & {standard_errors} \\\\",
        f"\\quad IE (\\%) & {percentages} \\\\",
    ])
    if row_number < len(table_results) - 1:
        main_table_lines.append(r"\addlinespace")
main_table_lines.extend([
    r"\bottomrule",
    r"\end{tabular}%",
    r"}",
    r"\end{center}",
])
(TABLE_DIR / "table_2_main_results.tex").write_text(
    "\n".join(main_table_lines) + "\n", encoding="utf-8"
)


# Alternate-reference tables --------------------------------------------------
if RUN_ALTERNATE_REFERENCE_PERIODS:
    s1_reference_order = sorted(s1_reference_results)
    s1_reference_lines = [
        r"\begin{table}[tb]",
        r"\centering",
        r"\resizebox{0.99\columnwidth}{!}{%",
        "\\begin{tabular}{l" + "r" * len(s1_reference_order) + "}",
        r"\toprule",
        f" & \\multicolumn{{{len(s1_reference_order)}}}{{c}}{{Reference period ($e$)}} \\\\",
        f"\\cmidrule(lr){{2-{len(s1_reference_order) + 1}}}",
        " & " + " & ".join(
            f"${reference_week}$" + (" (main)" if reference_week == S1_REFERENCE_WEEK else "")
            for reference_week in s1_reference_order
        ) + r" \\",
        r"\midrule",
    ]
    for row_number, (label, result_key) in enumerate([
        ("Total Adult Act.", "main"),
        ("Compliant", "compliant"),
        ("Non-comp.", "noncompliant"),
        ("NC $-$ C", "difference"),
    ]):
        values = [s1_reference_results[reference_week][result_key] for reference_week in s1_reference_order]
        estimates = []
        for estimate, _, p_value in values:
            stars = (
                "$^{***}$" if p_value < 0.01
                else "$^{**}$" if p_value < 0.05
                else "$^{*}$" if p_value < 0.10
                else ""
            )
            estimates.append(f"{estimate:.3f}{stars}")
        s1_reference_lines.extend([
            f"{label} & " + " & ".join(estimates) + r" \\",
            r"\quad SE & " + " & ".join(
                f"({standard_error:.3f})" for _, standard_error, _ in values
            ) + r" \\",
            r"\quad IE (\%) & " + " & ".join(
                f"{implied_percent(estimate):.1f}" for estimate, _, _ in values
            ) + r" \\",
        ])
        if row_number < 3:
            s1_reference_lines.append(r"\addlinespace")
    s1_reference_lines.extend([
        r"\bottomrule",
        r"\end{tabular}%",
        r"}",
        r"\caption{Sensitivity of the Study~1 estimates to the event-time reference period.}",
        r"\label{tab:s1_refperiod_robustness}",
        r"\end{table}",
    ])
    (TABLE_DIR / "s1_ref_periods.tex").write_text(
        "\n".join(s1_reference_lines) + "\n", encoding="utf-8"
    )

    s2_reference_order = sorted(s2_reference_results)
    s2_reference_lines = [
        r"\begin{table}[tb]",
        r"\centering",
        r"\resizebox{0.99\columnwidth}{!}{%",
        "\\begin{tabular}{l" + "r" * len(s2_reference_order) + "}",
        r"\toprule",
        f" & \\multicolumn{{{len(s2_reference_order)}}}{{c}}{{Reference period ($e$)}} \\\\",
        f"\\cmidrule(lr){{2-{len(s2_reference_order) + 1}}}",
        " & " + " & ".join(
            f"${reference_week}$" + (" (main)" if reference_week == S2_REFERENCE_WEEK else "")
            for reference_week in s2_reference_order
        ) + r" \\",
        r"\midrule",
    ]
    s2_reference_rows = [
        ("Age verification", "main", "age_gate"),
        ("Geo-block", "main", "geo_block"),
        ("Gap (Geo $-$ Age)", "main_gap", None),
        ("Geo $-$ Age (NC$-$C)", "compliance_gap", "difference"),
    ]
    for row_number, (label, result_group, result_key) in enumerate(s2_reference_rows):
        if row_number == 0:
            s2_reference_lines.append(
                f"\\multicolumn{{{len(s2_reference_order) + 1}}}{{l}}{{\\textit{{Total Adult Activity}}}} \\\\"
            )
        if row_number == 3:
            s2_reference_lines.extend([
                r"\addlinespace",
                f"\\multicolumn{{{len(s2_reference_order) + 1}}}{{l}}{{\\textit{{Compliance Interaction}}}} \\\\"
            ])
        values = []
        for reference_week in s2_reference_order:
            result = s2_reference_results[reference_week][result_group]
            values.append(result if result_key is None else result[result_key])
        estimates = []
        for estimate, _, p_value in values:
            stars = (
                "$^{***}$" if p_value < 0.01
                else "$^{**}$" if p_value < 0.05
                else "$^{*}$" if p_value < 0.10
                else ""
            )
            estimates.append(f"{estimate:.3f}{stars}")
        s2_reference_lines.extend([
            f"{label} & " + " & ".join(estimates) + r" \\",
            r"\quad SE & " + " & ".join(
                f"({standard_error:.3f})" for _, standard_error, _ in values
            ) + r" \\",
            r"\quad IE (\%) & " + " & ".join(
                f"{implied_percent(estimate):.1f}" for estimate, _, _ in values
            ) + r" \\",
        ])
        if row_number < 2:
            s2_reference_lines.append(r"\addlinespace")
    s2_reference_lines.extend([
        r"\bottomrule",
        r"\end{tabular}%",
        r"}",
        r"\caption{Sensitivity of the Study~2 estimates to the event-time reference period.}",
        r"\label{tab:s2_refperiod_robustness}",
        r"\end{table}",
    ])
    (TABLE_DIR / "s2_ref_periods.tex").write_text(
        "\n".join(s2_reference_lines) + "\n", encoding="utf-8"
    )


# Descriptive table ------------------------------------------------------------
description_groups = {
    "Full panel": describe_devices(
        robust["machine_id"].unique(), demo_lookup, machine_stats, platform_lookup
    ),
    "Study 1 treated": describe_devices(
        s1_treated_ids, demo_lookup, machine_stats, platform_lookup
    ),
    "Study 1 control": describe_devices(
        s1_control_ids, demo_lookup, machine_stats, platform_lookup
    ),
    "Age verif.": describe_devices(
        s2_treated_by_arm["age_gate"], demo_lookup, machine_stats, platform_lookup
    ),
    "Geo-block": describe_devices(
        s2_treated_by_arm["geo_block"], demo_lookup, machine_stats, platform_lookup
    ),
    "Matched controls": describe_devices(
        s2_control_ids, demo_lookup, machine_stats, platform_lookup
    ),
}

income_order = [
    "HHI USD:Less than 25,000", "HHI USD:25,000 - 39,999",
    "HHI USD:40,000 - 59,999", "HHI USD:60,000 - 74,999",
    "HHI USD:75,000 - 99,999", "HHI USD:100,000 or more",
]
size_order = ["HH Size: 1", "HH Size: 2", "HH Size: 3", "HH Size: 4", "HH Size: 5+"]

descriptive_rows = [
    ("Demographics", ["Age (mean)", "Age (s.d.)", "Female (%)", "Male (%)", "Children present (%)"]),
    ("Platform (\\%)", ["Android (%)", "iOS (%)"]),
    ("Household income (\\%)", [f"Income: {category}" for category in income_order]),
    ("Household size (\\%)", [f"Household size: {category}" for category in size_order]),
    ("Weekly activity", [
        "Total browsing (min/wk)", "XXX browsing (min/wk)",
        "XXX share of total", "VPN ever used (%)",
    ]),
    ("Panel coverage", ["Tenure (weeks)"]),
    ("Sample size", ["Devices"]),
]

row_labels = {
    **{f"Income: {category}": category.replace("HHI USD:", "") for category in income_order},
    **{f"Household size: {category}": category.replace("HH Size: ", "") for category in size_order},
}

descriptive_lines = [
    r"\begin{center}",
    r"\small",
    r"\begin{tabular}{lrrrrrr}",
    r"\toprule",
    r"& & \multicolumn{2}{c}{Study 1} & \multicolumn{3}{c}{Study 2} \\",
    r"\cmidrule(lr){3-4} \cmidrule(lr){5-7}",
    r"Variable & Full panel & Treated & Control & Age verif. & Geo-block & Matched ctrls. \\",
    r"\midrule",
]
group_names = list(description_groups)
for section_number, (section, rows) in enumerate(descriptive_rows):
    descriptive_lines.append(f"\\multicolumn{{7}}{{l}}{{\\textbf{{{section}}}}} \\\\")
    for key in rows:
        values = [description_groups[group].get(key, np.nan) for group in group_names]
        if key == "Devices":
            formatted = [f"{value:,.0f}" for value in values]
        elif key == "XXX share of total":
            formatted = [f"{value:.3f}" for value in values]
        elif key in ("Total browsing (min/wk)", "XXX browsing (min/wk)"):
            formatted = [f"{value:,.0f}" for value in values]
        else:
            formatted = [f"{value:.1f}" for value in values]
        label = row_labels.get(key, key)
        descriptive_lines.append(f"\\quad {label} & " + " & ".join(formatted) + " \\\\")
    if section_number < len(descriptive_rows) - 1:
        descriptive_lines.append(r"\addlinespace")
descriptive_lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{center}"])
(TABLE_DIR / "table_sample_descriptives.tex").write_text(
    "\n".join(descriptive_lines) + "\n", encoding="utf-8"
)


# State and study-arm table ---------------------------------------------------
full_state_counts = demo_lookup["state"].value_counts()
s1_state_counts = (
    s1_reg_panel.loc[s1_reg_panel["treated_group"] == 1, ["machine_id", "state"]]
    .drop_duplicates("machine_id")["state"]
    .value_counts()
)
s2_age_state_counts = (
    demo_lookup.reindex(s2_treated_by_arm["age_gate"])["state"].value_counts()
)
s2_geo_state_counts = (
    demo_lookup.reindex(s2_treated_by_arm["geo_block"])["state"].value_counts()
)
state_table_rows = []
for state in sorted(LAW_DATES):
    included = LAW_DATES[state][1]
    state_table_rows.append((
        state,
        LAW_DATES[state][0],
        int(full_state_counts.get(state, 0)),
        int(s1_state_counts.get(state, 0)) if included else None,
        int(s2_age_state_counts.get(state, 0)) if included else None,
        int(s2_geo_state_counts.get(state, 0)) if included else None,
    ))

state_table_lines = [
    r"\begin{table}[t]",
    r"\centering",
    r"\small",
    r"\resizebox{\columnwidth}{!}{%",
    r"\begin{tabular}{llrrrr}",
    r"\toprule",
    r"State & Effective & Devices & S1-Treat. & S2-Verif. & S2-Geo \\",
    r"\midrule",
]
for state, effective, devices, s1_treated, s2_age, s2_geo in state_table_rows:
    arm_counts = [
        "--" if value is None else f"{value:,}"
        for value in (s1_treated, s2_age, s2_geo)
    ]
    state_table_lines.append(
        f"{state} & {effective} & {devices:,} & " + " & ".join(arm_counts) + " \\\\"
    )
state_table_lines.extend([
    "Total &  & "
    + f"{sum(row[2] for row in state_table_rows):,} & "
    + f"{sum(row[3] or 0 for row in state_table_rows):,} & "
    + f"{sum(row[4] or 0 for row in state_table_rows):,} & "
    + f"{sum(row[5] or 0 for row in state_table_rows):,} \\\\ ",
    r"\bottomrule",
    r"\end{tabular}%",
    r"}",
    r"\caption{States with AV requirements and their effective dates, as well as the number of devices per study arm. Dashes indicate that Missouri is not included in the corresponding study sample.}",
    r"\label{tab:states}",
    r"\end{table}",
])
(TABLE_DIR / "table_1_states.tex").write_text(
    "\n".join(state_table_lines) + "\n", encoding="utf-8"
)


# Descriptive overview --------------------------------------------------------
overview_source = robust[[
    "week", "widx", "state", ADULT_OUTCOME, VPN_OUTCOME,
    "compliant_xxx_consumption", "noncompliant_xxx_consumption",
    "total_xxx_consumption",
]].copy()
overview_source["adult_device"] = (overview_source[ADULT_OUTCOME] > 0).astype(float)
overview_source["vpn_device"] = (overview_source[VPN_OUTCOME].fillna(0) > 0).astype(float)
law_week_for_row = overview_source["state"].map(LAW_WEEK)
overview_source["under_law"] = (
    law_week_for_row.notna() & (overview_source["widx"] >= law_week_for_row)
).astype(float)
overview = overview_source.groupby("week").agg(
    devices=(ADULT_OUTCOME, "size"),
    adult_devices=("adult_device", "sum"),
    under_law=("under_law", "mean"),
    compliant=("compliant_xxx_consumption", "sum"),
    noncompliant=("noncompliant_xxx_consumption", "sum"),
    total_adult=("total_xxx_consumption", "sum"),
    vpn_rate=("vpn_device", "mean"),
).reset_index()
overview["compliant_share"] = overview["compliant"] / overview["total_adult"].replace(0, np.nan)
overview["noncompliant_share"] = overview["noncompliant"] / overview["total_adult"].replace(0, np.nan)

fig, axes = plt.subplots(4, 1, figsize=(ONE_COLUMN_WIDTH, 5.0), sharex=True)
axes[0].fill_between(
    overview["week"], overview["devices"], color="#D5DADF", linewidth=0,
    label="All observed",
)
axes[0].fill_between(
    overview["week"], overview["adult_devices"], color="#6750A4", linewidth=0,
    label="Any adult browsing",
)
axes[0].set_title("(a) Devices observed each week")
axes[0].set_ylabel("Devices")
axes[0].legend(loc="upper right", frameon=False, fontsize=6)

axes[1].fill_between(
    overview["week"], 100 * overview["under_law"], color="#B8B8B8", linewidth=0,
)
axes[1].plot(overview["week"], 100 * overview["under_law"], color=COLOR_NEUTRAL, linewidth=0.9)
axes[1].set_title("(b) Share of device-periods under an active AV law")
axes[1].set_ylabel("Percent")

axes[2].plot(
    overview["week"], 100 * overview["compliant_share"],
    color=COLOR_CONTROL, linewidth=1, label="Compliant",
)
axes[2].plot(
    overview["week"], 100 * overview["noncompliant_share"],
    color=COLOR_TREATED, linewidth=1, label="Non-compliant",
)
axes[2].set_title("(c) Adult consumption by compliance status")
axes[2].set_ylabel("Percent")
axes[2].legend(loc="upper left", frameon=False, fontsize=6)

axes[3].fill_between(
    overview["week"], 100 * overview["vpn_rate"], color="#8BC48A", alpha=0.45, linewidth=0,
)
axes[3].plot(overview["week"], 100 * overview["vpn_rate"], color="#2E7D32", linewidth=0.9)
axes[3].set_title("(d) Devices with a VPN activation")
axes[3].set_ylabel("Percent")
axes[3].set_xlabel("Calendar week")
axes[3].xaxis.set_major_locator(mdates.YearLocator())
axes[3].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))

for ax in axes:
    ax.grid(axis="y", color="0.90", linewidth=0.5)
fig.tight_layout(h_pad=0.45)
save_figure(fig, "desc_overview_1col.pdf")


# Trajectory grid --------------------------------------------------------------
trajectory_rows = [
    ("nonxxx_duration_w", "Mean Log1p\nNon-XXX", False),
    (ADULT_OUTCOME, "Mean Log1p\nAll XXX", False),
    ("compliant_xxx_consumption", "Mean Log1p\nComp. XXX", False),
    ("noncompliant_xxx_consumption", "Mean Log1p\nNComp. XXX", False),
    ("vpn_any", "VPN Activation\nRate (%)", True),
]
trajectory_columns = [
    ("S1", "control", "Study 1"),
    ("S2", "matched_control", "Study 2"),
]
fig, axes = plt.subplots(
    len(trajectory_rows), 2,
    figsize=(ONE_COLUMN_WIDTH, 0.92 * len(trajectory_rows) + 0.55),
    sharex="col",
)
for row, (outcome, label, percent) in enumerate(trajectory_rows):
    scale = 100 if percent else 1
    for column, (study, control_group, title) in enumerate(trajectory_columns):
        ax = axes[row, column]
        for group, color, line_style in [
            ("treated", COLOR_TREATED, "-"), (control_group, COLOR_CONTROL, "--")
        ]:
            data = trajectories[(study, outcome, group, None)]
            low = scale * (data["mean"] - 1.96 * data["sem"])
            high = scale * (data["mean"] + 1.96 * data["sem"])
            ax.fill_between(data["e"], low, high, color=color, alpha=0.16, linewidth=0)
            ax.plot(data["e"], scale * data["mean"], color=color, linestyle=line_style, linewidth=1)
        ax.axvline(0, color="0.35", linewidth=0.5, linestyle=":")
        ax.yaxis.tick_right()
        ax.spines["right"].set_visible(True)
        ax.spines["left"].set_visible(False)
        ax.yaxis.set_major_locator(mpl.ticker.LinearLocator(3))
        ax.yaxis.set_major_formatter(mpl.ticker.FormatStrFormatter("%.1f"))
        if row == 0:
            ax.set_title(title)
        if row == len(trajectory_rows) - 1:
            ax.set_xlabel("Event Time (Weeks)")
        if column == 0:
            ax.set_ylabel(label)
            ax.yaxis.set_label_position("left")
legend = [
    Line2D([], [], color=COLOR_TREATED, label="Treated"),
    Line2D([], [], color=COLOR_CONTROL, linestyle="--", label="Control"),
]
fig.legend(handles=legend, ncol=2, loc="upper center", bbox_to_anchor=(0.5, 1.005), frameon=False)
fig.subplots_adjust(hspace=0.18, wspace=0.30, top=0.93)
save_figure(fig, "fig_trajectories.pdf")


# VPN results ------------------------------------------------------------------
fig, ax = plt.subplots(figsize=(ONE_COLUMN_WIDTH, 2.0))
for group, color, label in [
    ("treated", COLOR_TREATED, "Treated states"),
    ("control", COLOR_CONTROL, "Control states"),
]:
    data = trajectories[("S1", "vpn_any", group, None)]
    ax.plot(data["e"], 100 * data["mean"], color=color, linewidth=1.2, label=label)
    ax.fill_between(
        data["e"],
        100 * (data["mean"] - 1.96 * data["sem"]),
        100 * (data["mean"] + 1.96 * data["sem"]),
        color=color, alpha=0.18, linewidth=0,
    )
ax.axvline(0, color="black", linestyle=":", linewidth=0.8)
ax.set_xlabel("Weeks Relative to Law Effective Date")
ax.set_ylabel("Device-Weeks with Any VPN Activation (%)")
ax.legend(frameon=False)
fig.tight_layout()
save_figure(fig, "s1_vpn_weekly_rate.pdf")

stack_vpn = (
    vpn_panel.assign(vpn_any=(vpn_panel["activations"] > 0).astype(float))
    .groupby(["stack_id", "treated_group", "post"])["vpn_any"]
    .mean().reset_index()
)
vpn_box_data = []
vpn_box_positions = [-0.17, 0.17, 0.83, 1.17]
vpn_box_styles = [
    (0, 0, COLOR_CONTROL, "//"),
    (1, 0, COLOR_TREATED, "xx"),
    (0, 1, COLOR_CONTROL, "//"),
    (1, 1, COLOR_TREATED, "xx"),
]
for treated_group, post, _, _ in vpn_box_styles:
    values = stack_vpn.loc[
        (stack_vpn["treated_group"] == treated_group)
        & (stack_vpn["post"] == post),
        "vpn_any",
    ]
    vpn_box_data.append(100 * values.to_numpy())

fig, ax = plt.subplots(figsize=(ONE_COLUMN_WIDTH, 2.0))
boxes = ax.boxplot(
    vpn_box_data, positions=vpn_box_positions, widths=0.28,
    patch_artist=True, showmeans=True,
    meanprops={"marker": "D", "markerfacecolor": "white",
               "markeredgecolor": "black", "markersize": 4},
    medianprops={"color": "black", "linewidth": 1.0},
)
for box, (_, _, color, hatch) in zip(boxes["boxes"], vpn_box_styles):
    box.set_facecolor(color)
    box.set_alpha(0.55)
    box.set_hatch(hatch)
    box.set_edgecolor("black")
ax.set_xticks([0, 1])
ax.set_xticklabels(["Pre", "Post"])
ax.set_ylabel("Device-Weeks with Any VPN Activation (%)")
ax.legend(handles=[
    Patch(facecolor=COLOR_CONTROL, hatch="//", edgecolor="black", alpha=0.55,
          label="Control states"),
    Patch(facecolor=COLOR_TREATED, hatch="xx", edgecolor="black", alpha=0.55,
          label="Treated states"),
], frameon=False)
fig.tight_layout()
save_figure(fig, "s1_vpn_prepost_box.pdf")


# Study 1 balance figure -------------------------------------------------------
balance_labels = {
    "demo|age": "Age", "demo|male": "Male", "demo|children": "Children",
    "demo|hh_income_ord": "HH Income", "demo|hh_size_ord": "HH Size",
    "pre|vpn_ever": "VPN Ever", "pre|tenure": "Tenure (Weeks)",
    "pre|log1p_metric": "Log1p Total XXX (Pre Mean)",
    "pre|log1p_nonxxx": "Log1p Non-XXX (Pre Mean)",
}
s1_balance_summary = s1_balance.groupby("covariate")["smd"].agg(["mean", "min", "max"])
s1_balance_summary = s1_balance_summary.reindex(balance_labels)
fig, ax = plt.subplots(figsize=(ONE_COLUMN_WIDTH, 0.26 * len(s1_balance_summary) + 1.25))
for row, (covariate, values) in enumerate(s1_balance_summary.iterrows()):
    y = len(s1_balance_summary) - 1 - row
    ax.plot([values["min"], values["max"]], [y, y], color="0.72", linewidth=0.9)
    ax.plot(values["mean"], y, "o", color=COLOR_NEUTRAL, markersize=3.6)
ax.axvline(0, color="0.2", linewidth=0.7)
for threshold in (0.1, 0.2):
    ax.axvline(threshold, color="0.6", linestyle=":", linewidth=0.5)
    ax.axvline(-threshold, color="0.6", linestyle=":", linewidth=0.5)
ax.set_yticks(np.arange(len(s1_balance_summary))[::-1])
ax.set_yticklabels([balance_labels[covariate] for covariate in s1_balance_summary.index])
ax.set_xlabel("Standardized Mean Difference")
ax.set_xlim(-0.95, 0.95)
fig.tight_layout()
save_figure(fig, "fig_love_s1.pdf")


# Study 2 balance figure -------------------------------------------------------
study2_balance_labels = {
    ADULT_OUTCOME: "Log1p(XXX Duration)",
    TOTAL_DURATION: "Log1p(Total Duration)",
    "age": "Age", "male": "Male", "children": "Children",
    "hh_income_ord": "HH Income", "hh_size_ord": "HH Size",
    "platform": "Platform (iOS)", "vpn_ever": "VPN Ever", "tenure": "Tenure (Weeks)",
}

def balance_stem(covariate):
    rest = covariate.split("|", 1)[1]
    stem = rest.split("@e", 1)[0]
    return stem.removeprefix("log1p_")


covariates = list(s2_balance_tables["age_gate"]["matched"].index)
covariates.sort(key=lambda value: (0 if value.startswith("demo|") else 1 if value.startswith("pre|") else 2, value))
y_positions = np.arange(len(covariates))[::-1]
fig, ax = plt.subplots(figsize=(5.5, 0.32 * len(covariates) + 2.0))
markers = {"age_gate": ("o", COLOR_TREATED), "geo_block": ("s", COLOR_CONTROL)}
legend_handles = []
for arm in S2_ARMS:
    marker, color = markers[arm]
    matched = s2_balance_tables[arm]["matched"].reindex(covariates)["smd"]
    unmatched = s2_balance_tables[arm]["unmatched"].reindex(covariates)["smd"]
    ax.scatter(matched, y_positions, marker=marker, color=color, s=30, zorder=3)
    ax.scatter(unmatched, y_positions, marker=marker, facecolors="none", edgecolors=color, s=30, zorder=2)
    arm_label = "Age Verif." if arm == "age_gate" else "Geo-Block"
    legend_handles.extend([
        Line2D([], [], marker=marker, linestyle="", color=color, label=f"{arm_label} — Matched"),
        Line2D([], [], marker=marker, linestyle="", markerfacecolor="none", color=color, label=f"{arm_label} — Unmatched Pool"),
    ])
ax.axvline(0, color="black", linewidth=0.8)
for threshold in (0.1, 0.2):
    ax.axvline(threshold, color="gray", linestyle=":", linewidth=0.8)
    ax.axvline(-threshold, color="gray", linestyle=":", linewidth=0.8)
matched_rows = [index for index, covariate in enumerate(covariates) if covariate.startswith("match|")]
if matched_rows:
    ax.axhspan(
        y_positions[max(matched_rows)] - 0.5,
        y_positions[min(matched_rows)] + 0.5,
        color="0.85", alpha=0.6, zorder=0,
    )
tick_labels = []
for covariate in covariates:
    if "@e" in covariate:
        tick_labels.append("e=" + covariate.rsplit("@e", 1)[1])
    else:
        tick_labels.append(study2_balance_labels.get(balance_stem(covariate), balance_stem(covariate).title()))
ax.set_yticks(y_positions)
ax.set_yticklabels(tick_labels, fontsize=10)
ax.set_xlabel("Standardized Mean Difference (Treated − Controls)", fontsize=10)
ax.legend(handles=[Patch(facecolor="0.85", alpha=0.6, label="Matched Variables")], loc="upper right", fontsize=10)
fig.legend(handles=legend_handles, loc="lower center", ncol=2, bbox_to_anchor=(0.5, 0.03), fontsize=10)
fig.subplots_adjust(left=0.24, bottom=0.20)
save_figure(fig, "s2_love_plot_primary_paper.pdf")


# Event-study figures ----------------------------------------------------------
def draw_event_series(ax, table, color, label, offset=0.0, alpha=1.0, hollow_week=None):
    x = table["e"].to_numpy(float) + offset
    estimate = implied_percent(table["beta"].to_numpy(float))
    low = implied_percent(table["ci_low"].to_numpy(float))
    high = implied_percent(table["ci_high"].to_numpy(float))
    hollow = table["e"].eq(hollow_week).to_numpy() if hollow_week is not None else np.zeros(len(table), dtype=bool)
    filled = ~hollow
    if filled.any():
        ax.errorbar(
            x[filled], estimate[filled],
            yerr=[estimate[filled] - low[filled], high[filled] - estimate[filled]],
            fmt="o", color=color, alpha=alpha, capsize=2, markersize=3,
            linewidth=0.8, label=label,
        )
    if hollow.any():
        ax.errorbar(
            x[hollow], estimate[hollow],
            yerr=[estimate[hollow] - low[hollow], high[hollow] - estimate[hollow]],
            fmt="o", color=color, markerfacecolor="none", alpha=alpha,
            capsize=2, markersize=3.5, linewidth=0.8,
        )


def finish_event_axis(ax, event_weeks, reference_week, xlabel, ylabel=None, tick_step=1):
    ax.plot(reference_week, 0, "D", color="black", markersize=3)
    ax.axhline(0, color="black", linewidth=0.6)
    ax.axvline(0, color="0.4", linestyle=":", linewidth=0.6)
    ax.set_xticks(list(event_weeks)[::tick_step])
    ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)


# Final Study 1 layout used in the paper: total activity behind the three
# compliance series, with evenly spaced estimates at each event week.
combined_styles = {
    "total": ("#BFBFBF", "Total Adult Activity", -0.30, 0.70),
    "compliant": ("#4DAF4A", "Compliant", -0.10, 0.55),
    "noncompliant": (COLOR_TREATED, "Noncompliant", 0.10, 0.55),
    "difference": (COLOR_NEUTRAL, "NC − C", 0.30, 1.00),
}
fig, ax = plt.subplots(figsize=(TWO_COLUMN_WIDTH, 1.65))
color, label, offset, alpha = combined_styles["total"]
draw_event_series(
    ax, s1_main_table, color, label, offset=offset, alpha=alpha
)
for series in ("compliant", "noncompliant", "difference"):
    color, label, offset, alpha = combined_styles[series]
    draw_event_series(
        ax, s1_compliance_tables[series], color, label,
        offset=offset, alpha=alpha,
    )
finish_event_axis(
    ax, S1_EVENT_WEEKS, S1_REFERENCE_WEEK,
    "Weeks Relative to Law Effective Date", "Implied Effect (%)", 2,
)
ax.set_ylim(*S1_INTERACTION_Y_LIMITS)
ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.0), frameon=False)
fig.subplots_adjust(top=0.78)
save_figure(fig, "fig_study1_did_interaction_withtotal.pdf")

# Final Study 2 layout used in the paper: one panel per encounter type, with
# total activity and the three compliance series plotted together.
fig, axes = plt.subplots(
    1, 2, figsize=(TWO_COLUMN_WIDTH, 1.60), sharey=True,
)
for column, (arm, title) in enumerate([
    ("age_gate", "Age Verification"),
    ("geo_block", "Geo-Block"),
]):
    ax = axes[column]
    color, label, offset, alpha = combined_styles["total"]
    draw_event_series(
        ax, s2_main_tables[arm], color, label,
        offset=offset, alpha=alpha, hollow_week=0,
    )
    for series in ("compliant", "noncompliant", "difference"):
        color, label, offset, alpha = combined_styles[series]
        draw_event_series(
            ax, s2_compliance_tables[arm][series], color, label,
            offset=offset, alpha=alpha, hollow_week=0,
        )
    finish_event_axis(
        ax, S2_EVENT_WEEKS, S2_REFERENCE_WEEK,
        "Weeks Relative to Encounter",
        "Implied Effect (%)" if column == 0 else None,
    )
    ax.set_title(title)
    ax.set_ylim(*S2_Y_LIMITS)

legend_handles = [
    Line2D([], [], color=color, marker="o", markersize=3, linewidth=0.9,
           alpha=alpha, label=label)
    for color, label, _, alpha in combined_styles.values()
]
fig.legend(
    handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, 1.02),
    ncol=4, handlelength=1.4, handletextpad=0.4, columnspacing=1.2,
    frameon=False,
)
fig.subplots_adjust(top=0.76, wspace=0.12)
save_figure(fig, "fig_study2_did_arms_with_total_v3.pdf")

fig, ax = plt.subplots(figsize=(ONE_COLUMN_WIDTH, 1.75))
comparison_low = implied_percent(s1_difference_post[0] - 1.96 * s1_difference_post[1])
comparison_high = implied_percent(s1_difference_post[0] + 1.96 * s1_difference_post[1])
ax.axhspan(comparison_low, comparison_high, color=COLOR_TREATED, alpha=0.08)
ax.axhline(implied_percent(s1_difference_post[0]), color=COLOR_TREATED, linestyle="--", linewidth=0.8)
draw_event_series(ax, s1_placebo_table, COLOR_NEUTRAL, "Non-adult browsing")
finish_event_axis(
    ax, S1_EVENT_WEEKS, S1_REFERENCE_WEEK,
    "Weeks Relative to Law Effective Date", "Implied Effect (%)", 4,
)
ax.set_ylim(-55, 105)
fig.tight_layout()
save_figure(fig, "fig_study1_did_placebo.pdf")


# Leave-one-out figures --------------------------------------------------------
if RUN_LEAVE_ONE_OUT:
    def style_loo_axis(ax, title, xlabel):
        ax.set_title(title, fontsize=9)
        ax.set_xlabel(xlabel)
        ax.xaxis.set_major_formatter(mpl.ticker.FormatStrFormatter("%.2f"))


    s1_sorted = s1_loo.sort_values("dropped_state")
    y = np.arange(len(s1_sorted))[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(TWO_COLUMN_WIDTH, 0.28 * len(s1_sorted) + 1.5))
    legend_items = None
    for ax, estimate_column, se_column, full_result, title in [
        (axes[0], "main_est", "main_se", s1_main_post, "Total Consumption"),
        (axes[1], "diff_est", "diff_se", s1_difference_post, "Compliance Difference"),
    ]:
        errors = ax.errorbar(
            s1_sorted[estimate_column], y, xerr=1.96 * s1_sorted[se_column],
            fmt="o", color=COLOR_TREATED, ecolor="#CCCCCC", capsize=3,
            markersize=4.5, linewidth=0.8, label="Drop-one-state estimate (95% CI)",
        )
        line = ax.axvline(full_result[0], color=COLOR_NEUTRAL, linewidth=1.2, label="Full-sample estimate")
        band = ax.axvspan(
            full_result[0] - 1.96 * full_result[1],
            full_result[0] + 1.96 * full_result[1],
            color=COLOR_NEUTRAL, alpha=0.08, label="Full-sample 95% CI",
        )
        ax.set_yticks(y)
        ax.set_yticklabels(s1_sorted["dropped_state"])
        style_loo_axis(ax, title, "Post-Period ATT")
        legend_items = [errors, line, band]
    fig.legend(
        handles=legend_items, labels=[item.get_label() for item in legend_items],
        loc="upper center", ncol=3, bbox_to_anchor=(0.5, 0.97), frameon=False,
    )
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    save_figure(fig, "s1_loo_primary.pdf")

    s2_sorted = s2_loo.sort_values("dropped_state")
    y = np.arange(len(s2_sorted))[::-1]
    arm_labels = {"age_gate": "Age Verification", "geo_block": "Geo-block"}
    loo_legend = [
        Line2D([], [], color=COLOR_NEUTRAL, label="Full-sample estimate"),
        Patch(color=COLOR_NEUTRAL, alpha=0.08, label="Full-sample 95% CI"),
        Line2D([], [], marker="o", linestyle="", color=COLOR_TREATED, label="Drop-one-state estimate"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(9.6, 0.24 * len(s2_sorted) + 1.5), sharey=True)
    for ax, estimate_column, se_column, full_result, title in [
        (axes[0], "age_gate_est", "age_gate_se", s2_main_post["age_gate"], arm_labels["age_gate"]),
        (axes[1], "geo_block_est", "geo_block_se", s2_main_post["geo_block"], arm_labels["geo_block"]),
        (axes[2], "gap_est", "gap_se", s2_main_gap, "Gap (Geo-block − Age Verification)"),
    ]:
        ax.errorbar(s2_sorted[estimate_column], y, xerr=1.96 * s2_sorted[se_column], fmt="none", ecolor="#CCCCCC", capsize=3)
        ax.scatter(s2_sorted[estimate_column], y, color=COLOR_TREATED, s=26)
        ax.axvline(full_result[0], color=COLOR_NEUTRAL, linewidth=1.2)
        ax.axvspan(full_result[0] - 1.96 * full_result[1], full_result[0] + 1.96 * full_result[1], color=COLOR_NEUTRAL, alpha=0.08)
        style_loo_axis(ax, title, "Post-Period ATT")
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(s2_sorted["dropped_state"])
    fig.legend(handles=loo_legend, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 0.97), frameon=False)
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    save_figure(fig, "s2_loo_main_primary.pdf")

    fig, axes = plt.subplots(1, 3, figsize=(9.6, 0.24 * len(s2_sorted) + 1.5), sharey=True)
    for ax, estimate_column, se_column, full_result, title in [
        (axes[0], "age_gate_diff_est", "age_gate_diff_se", s2_compliance_post["age_gate"]["difference"], arm_labels["age_gate"]),
        (axes[1], "geo_block_diff_est", "geo_block_diff_se", s2_compliance_post["geo_block"]["difference"], arm_labels["geo_block"]),
        (axes[2], "diff_gap_est", "diff_gap_se", s2_compliance_gaps["difference"], "Gap (Geo-block − Age Verification)"),
    ]:
        ax.errorbar(s2_sorted[estimate_column], y, xerr=1.96 * s2_sorted[se_column], fmt="none", ecolor="#CCCCCC", capsize=3)
        ax.scatter(s2_sorted[estimate_column], y, color=COLOR_TREATED, s=26)
        ax.axvline(full_result[0], color=COLOR_NEUTRAL, linewidth=1.2)
        ax.axvspan(full_result[0] - 1.96 * full_result[1], full_result[0] + 1.96 * full_result[1], color=COLOR_NEUTRAL, alpha=0.08)
        style_loo_axis(ax, title, "Post-Period ATT (Compliance Difference)")
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(s2_sorted["dropped_state"])
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    save_figure(fig, "s2_loo_compliance_diff_primary.pdf")


# Final checks and console summary ---------------------------------------------
generated_artifacts = [
    FIGURE_DIR / "desc_overview_1col.pdf",
    FIGURE_DIR / "fig_trajectories.pdf",
    FIGURE_DIR / "s1_vpn_weekly_rate.pdf",
    FIGURE_DIR / "s1_vpn_prepost_box.pdf",
    FIGURE_DIR / "fig_love_s1.pdf",
    FIGURE_DIR / "s2_love_plot_primary_paper.pdf",
    FIGURE_DIR / "fig_study1_did_interaction_withtotal.pdf",
    FIGURE_DIR / "fig_study2_did_arms_with_total_v3.pdf",
    FIGURE_DIR / "fig_study1_did_placebo.pdf",
    TABLE_DIR / "table_1_states.tex",
    TABLE_DIR / "table_2_main_results.tex",
    TABLE_DIR / "table_sample_descriptives.tex",
]
if RUN_ALTERNATE_REFERENCE_PERIODS:
    generated_artifacts += [
        TABLE_DIR / "s1_ref_periods.tex",
        TABLE_DIR / "s2_ref_periods.tex",
    ]
if RUN_LEAVE_ONE_OUT:
    generated_artifacts += [
        FIGURE_DIR / "s1_loo_primary.pdf",
        FIGURE_DIR / "s2_loo_main_primary.pdf",
        FIGURE_DIR / "s2_loo_compliance_diff_primary.pdf",
    ]

missing_outputs = [
    path for path in generated_artifacts
    if not path.exists() or path.stat().st_size == 0
]
if missing_outputs:
    raise FileNotFoundError(
        "Missing or empty final outputs:\n  "
        + "\n  ".join(str(path) for path in missing_outputs)
    )

print("\nSample and model dimensions")
print(
    f"  Full panel: {robust['machine_id'].nunique():,} devices, "
    f"{len(robust):,} device-weeks"
)
print(
    f"  Study 1: {s1_reg_panel['stack_id'].nunique():,} stacks, "
    f"{len(s1_treated_ids):,} treated devices, "
    f"{len(s1_control_ids):,} control devices, "
    f"{s1_main_fit['n']:,} model rows, {s1_main_fit['clusters']:,} clusters"
)
print(
    f"  Study 2: {s2_reg_panel['stack_id'].nunique():,} stacks, "
    f"{s2_reg_panel['unit_id'].nunique():,} devices, "
    f"{s2_main_fit['n']:,} model rows, {s2_main_fit['clusters']:,} clusters"
)
if RUN_LEAVE_ONE_OUT:
    print(
        f"  Leave-one-out ranges: Study 1 total "
        f"[{s1_loo['main_est'].min():+.3f}, {s1_loo['main_est'].max():+.3f}], "
        f"Study 2 gap [{s2_loo['gap_est'].min():+.3f}, {s2_loo['gap_est'].max():+.3f}]"
    )

print(f"\nWrote {len(generated_artifacts)} final artifacts:")
for path in generated_artifacts:
    print(f"  {path.relative_to(ROOT)}")
print(f"\nComplete in {(time.time() - started) / 60:.1f} minutes")
