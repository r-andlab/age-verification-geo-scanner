# Dataset

`enforcement_by_state.csv` holds the enforcement label this tool recorded for each website
in each US state. One row per (website, state) pair: 948 websites across 50 states,
47,400 rows.

## Columns

| Column | Meaning |
| --- | --- |
| `website` | Short site name. |
| `url` | Homepage URL queried. |
| `state` | Two-letter US state code. |
| `state_has_av_law` | Whether the state had an age-verification law in effect. |
| `success` | Whether the page was readable. `False` means the pair could not be read (see `error_type`). |
| `av_detected` | `1` if any enforcement other than `none` was found, `0` if `none`, blank on errors. |
| `enforcement` | The enforcement label (below). |
| `error_type` | Why a pair was unreadable, set only when `success` is `False`. |

## Enforcement labels

The five labels are defined in [../docs/OUTPUT_SCHEMA.md](../docs/OUTPUT_SCHEMA.md): `geo_block`,
`id_verification`, `account_wall`, `click_through`, and `none`.

`enforcement` is blank in two cases, told apart by `success`:

- `success` is `True` and `enforcement` is blank: `none`, the content loaded with no barrier.
- `success` is `False` and `enforcement` is blank: the pair could not be read; `error_type`
  gives the reason (`connection_error`, `timeout`, `bot_challenge`, `ad_redirect`,
  `http_error`, `http_403`).

`redirect` marks a page that resolved to an off-site redirect on an otherwise successful load.

## Notes

The study groups the labels into compliance categories: `account_wall`, `id_verification`,
and `geo_block` count as compliant; `none` and `click_through` count as non-compliant.
