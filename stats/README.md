# Paper reproduction pipeline

`av_paper_reproduction.py` rebuilds the paper results covered by the analysis
notebook. It runs from raw private parquet extracts through sample construction,
matching, estimation, robustness checks, tables, and figures.

The private data are not included. The script does not cache models or write
intermediate datasets; it writes only final artifacts under `output/`.

## Environment

The pipeline was tested with Python 3.11 and:

- `pyfixest==0.60.0`
- `pandas==2.3.3`
- `numpy==2.4.3`
- `scipy==1.17.1`
- `matplotlib==3.10.9`
- `pyarrow==24.0.0`
- `tqdm`

For example:

```bash
python -m pip install pyfixest==0.60.0 pandas==2.3.3 numpy==2.4.3 \
  scipy==1.17.1 matplotlib==3.10.9 pyarrow==24.0.0 tqdm
```

## Private inputs

Place the private parquet extracts under `input/`, or change the path settings
at the top of the script:

```text
input/
  activity_panel/
  compliance_panel.parquet
  encounter_panel/
  domain_panel/
  platform_panel.parquet
```

Required columns:

- `activity_panel`: `machine_id`, `week`, `state`, `age`, `gender`,
  `children_present`, `hh_income`, `hh_size`, `xxx_consumption_total_w`,
  `total_duration_w`, and `vpn_app_activations`.
- `compliance_panel.parquet`: `machine_id`, `week`,
  `compliant_xxx_consumption`, `noncompliant_xxx_consumption`,
  `uncategorized_xxx_consumption`, and `total_xxx_consumption`.
- `encounter_panel`: `machine_id`, `calendar_week`, `ss2k`, `encounter_type`,
  `immediate_xxx_domain_pre_encounter`, and
  `immediate_xxx_domain_post_encounter`.
- `domain_panel`: `machine_id`, `calendar_month`, `domain_1`, `domain_2`, and
  `domain_3`.
- `platform_panel.parquet`: `machine_id` and `platform_group`.

## Run

Review the parameters at the top of the script, then run from any directory:

```bash
python av_paper_reproduction.py
```

The complete configuration enables alternate-reference and leave-one-out
analyses. A full clean run took approximately 50 minutes in the tested
environment. These expensive sections can be disabled with
`RUN_ALTERNATE_REFERENCE_PERIODS` and `RUN_LEAVE_ONE_OUT`.

`pyfixest` may report singleton fixed effects and warnings from its separation
screen. The tested run completed successfully despite those warnings.

## Outputs

Final files are written to:

```text
output/
  figures/
  tables/
```

The outputs include the main descriptive and event-study figures, state and
main-results tables, balance diagnostics, VPN results, and enabled robustness
results. The script also prints the principal estimates, standard errors,
sample sizes, model dimensions, and generated file list to the console.

As a basic verification check, the tested full run produced:

- 107,444 devices in the full panel;
- 24 Study 1 stacks, with 4,696 treated devices and 28,721 controls;
- 663 Study 2 stacks and 4,321 distinct devices; and
- 17 final artifacts with both robustness switches enabled.

## Data confidentiality

The input extracts contain persistent device identifiers and sensitive
longitudinal attributes. Keep them in an approved private environment and do
not include them in a public replication archive.
