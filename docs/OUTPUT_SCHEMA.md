# Output schema

A scan of one URL produces a JSON file (always) and, with `--html-report` / `--csv-report`
/ `--all-reports`, an HTML report and a CSV. All three describe the same result: the
enforcement each state was shown for this (site, state) pair.

## Enforcement labels

Each successfully scanned state gets one of five labels. The classifier assigns the
strongest enforcement the visitor encounters. A geo-block is a location barrier on its own.
The other four form a verification ladder, ordered by how much they demand of the visitor:
`id_verification` > `account_wall` > `click_through` > `none`. The classifier checks the
labels in the order below and returns the first that matches.

| Label | Meaning |
| --- | --- |
| `geo_block` | Content is withheld based on location. The page matches a geo-restriction or withdrawal pattern (for example "not available in your state" or a statute citation), or redirects off-domain to a known withdrawal host, and no content sits behind it. |
| `id_verification` | A real age or identity check: a known verification provider or an age or ID form, on the page or behind the gate the visitor clears. |
| `account_wall` | A login, registration, or subscription wall withholds the content. |
| `click_through` | A one-click self-attestation that collects nothing, such as an "I am 18, Enter" pop-up. |
| `none` | Nothing on the page withholds the content. Serialized as JSON `null` in the `enforcement` field and as an empty cell in the CSV. |

The study groups these into compliance categories: `account_wall`, `id_verification`, and
`geo_block` count as compliant; `none` and `click_through` count as non-compliant.

A pair the crawler cannot read is not given a label. It is recorded as an error (see
`error_type` below): a connection or HTTP error, a timeout, a bot challenge, or an off-site
ad redirect. A safe-for-work page is recorded but is not treated as enforcement.

`verification_method` is a sub-type recorded only when `enforcement` is `id_verification`:
one of `face_scan`, `id_scan`, `id_upload`, `dob_entry`, `document_verification`, or a
named provider, else `null`.

## JSON

Top level (`GeoScanResult`):

| Field | Type | Notes |
| --- | --- | --- |
| `url` | string | The URL scanned. |
| `scan_timestamp` | string | ISO 8601 start time. |
| `total_states` | int | Number of states requested. |
| `successful_scans` | int | States that loaded without a fatal error. |
| `failed_scans` | int | States that errored (timeout, connection, bot challenge). |
| `summary.states_with_av` | list of state codes | States where enforcement was detected (`av_detected` = 1). |
| `summary.states_without_av` | list of state codes | States that loaded with no enforcement. |
| `summary.av_count` / `no_av_count` | int | Sizes of the two lists above. |
| `summary.enforcement_counts` | object | Count per label across successful states. |
| `state_results` | object | State code to per-state result (below). |

Per-state (`state_results[CODE]`):

| Field | Type | Notes |
| --- | --- | --- |
| `state_code` / `state_name` | string | e.g. `TX` / `Texas`. |
| `success` | bool | False if the state errored. |
| `error` / `error_type` | string or null | `error_type` is one of `timeout`, `connection_error`, `capture_error`, `http_error`, `bot_challenge`, `ad_redirect`, `manual_skip`. |
| `av_detected` | 0 or 1 | 1 when any enforcement label other than `none` was assigned. |
| `enforcement` | string or null | Label from the table above. |
| `verification_method` | string or null | ID sub-type, when applicable. |
| `signal_count` | int | Number of raw detection signals. |
| `signal_types` | list of string | Distinct signal categories seen. |
| `signals` | list of object | Each signal has `type`, `name`, `evidence`. |
| `classification_signals` | list of string | The signals the classifier used to pick the label. |
| `screenshot_path` | string or null | Saved screenshot for this state. |
| `page_title` / `final_url` | string or null | Title and post-redirect URL of the page seen. |
| `scan_time_ms` | int | Wall-clock time for this state. |
| `geo_ip_verified` | bool or null | With `--verify-geo-ip`: whether the proxy exit IP geolocated to this state. `null` when the check did not run or the lookup failed. |
| `geo_ip_actual_state` | string or null | The state the exit IP actually geolocated to. |

## CSV

One row per state, with columns:

`State Code`, `State Name`, `Scan Success`, `AV Detected (0/1)`, `Enforcement`,
`Verification Method`, `Signal Count`, `Signal Types`, `Signals (Evidence)`,
`Page Title`, `Final URL`, `Screenshot`, `Scan Time (ms)`, `Geo-IP Verified`,
`Geo-IP Actual State`, `Error`.

`Signals (Evidence)` shows the first five signals as `[type] name: evidence`, with a
`(+N more)` suffix when there are more.
