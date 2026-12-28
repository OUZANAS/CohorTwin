# CohorTwin

**66 distinct patients** qualified in the official Dumroo Problem 3 extract. They had type 2 diabetes on any date, were at least 18 at their first metformin start, and had a later HbA1c strictly above 5.7%. This is a descriptive count in synthetic data. A prescription alone cannot establish medication use or treatment effect.

CohorTwin runs locally with Python and SQLite. It checks the people behind the answer before releasing the count. An equal total can conceal two people switching places.

![CohorTwin showing the study, cohort breakdown, lab distribution and balanced pipeline](docs/overview.png)

## Hosted reviewer workspace

The [Vercel site](https://cohortwin.vercel.app) has a public landing page. Select **Redeem invite** with the assigned username and one-time code from the organizer. Choose a display name and a unique passphrase of 15–128 characters. Subsequent visits use **Sign in**. Open **My profile** or the profile initial on a phone to sign out.

The hosted service runs the same rule-based question planner and ten live safety checks. The cohort builder offers 293 prechecked combinations. The private local build computed those results using the same SQL compiler and one shared release history. The deployed artifact contains only approved totals, nulls for withheld requests, and the public aggregate report. Identical requests receive the same decision across accounts and restarts. A 403 refusal protects a reviewed count. A 422 response means an unreviewed combination. For unrestricted combinations, source audits and optional OpenAI interpretation, run the local version below.

See [hosted operations](HOSTING.md) for authentication, privacy boundaries and rebuild instructions.

## Run in one command

Use **Python 3.11 or newer** with its standard SQLite module. The study, dashboard, five example questions and automated tests work offline without credentials or extra packages. OpenAI adds support for more flexible phrasing. Download and unzip the four synthetic CSVs from the **Download the data** link in the official problem statement. Keep them outside this repository.

From the project directory, replace the path with the folder that directly contains `patients.csv`, `conditions.csv`, `medications.csv` and `observations.csv`.

```sh
python run.py --data "/path/to/coherent-clinical-data-csv"
```

On Windows, `py -3.11` can replace `python`. Follow the progress in the terminal and open [the workspace](http://127.0.0.1:8765). Use `--open` to open your default browser automatically. Press Ctrl+C to stop. A new build processes about 1.9 million rows and creates a roughly 200 MiB database on the challenge extract. Allow disk space for a second database during a rebuild.

| Operation | Command |
|---|---|
| Process a new folder without a server | `python run.py --data "path" --build-only` |
| Reopen the last successful build | `python run.py --serve --open` |
| Select another state directory and port | `python run.py --data "path" --home "private" --port 8766` |
| Check the original CSVs against the completed build | `python audit_source.py --data "path"` |
| Run the offline test suite without any download | `python -m unittest discover -s tests -v` |

Reuse the same `--home` for subsequent commands and the optional audit. The default is `.cohortwin` in the current directory. Keep that directory private. It holds the database, internal removal ledger and randomly generated linkage key. A new key creates a different pseudonym space. A failed build leaves the last successful database intact. Stop the server before rebuilding.

## Ask a follow-up in under a minute

Open **Ask CohorTwin**. The final round asks us to answer a new research question live. That inspired a way for a judge to change the question, see what changed in the cohort and replay the calculation independently.

1. Keep the prefilled **Two test days** question. Choose **Review plan**. Check that the highlighted rules require two separate qualifying days after first prescription, with day 1,825 included.
2. Choose **Run locally**. The challenge extract returns **18 of 66**. **Inspect request** shows both the masked wording and the exact local query. **Save query and result** downloads the approved criteria, interpreter mode and released count. Replay the `query` object using `POST /api/count`.
3. Try **Raise the cutoff** for a strict HbA1c above 6% (**36 patients**). Try **Include the boundary** for HbA1c at least 5.7%. The nested comparison is protected. No number, difference or result download is provided for that request.
4. To start fresh, omit “Study”. Try “How many patients were prescribed lisinopril?” or “How many patients have type 2 diabetes?” **Edit rules** transfers a plan to the full builder without running it.

![Ask CohorTwin showing the live Terra interpretation and 18 patients with two qualifying test days](docs/ask.png)

<details>
<summary>See the phone workflow with GPT-6 Luna</summary>

<img src="docs/phone-ask.png" width="29%" alt="Select a question and model on a phone-sized screen">
<img src="docs/phone-review.png" width="29%" alt="Review the criteria before running locally">
<img src="docs/phone-result.png" width="29%" alt="Read the local count and save the approved query">

</details>

### Optional OpenAI interpretation

Run `python run.py --serve --ask-key --open` after building. Use the same `--home` if customized. Enter a key only in the hidden terminal prompt, or press Enter for offline mode. A server process with `OPENAI_API_KEY` already set uses it automatically. Keep credentials out of files, command arguments and screen shares. No API call happens at startup. Choose **Local rules · offline** in the **Model** menu for local interpretation. The optional OpenAI mode can incur API charges.

Start with **GPT-6 Luna**. The picker also offers **GPT-6.1 Terra**, **GPT-6.2 Sol** and **GPT-6.3 Astra**. **Check access** asks the server for [the project's model list](https://developers.openai.com/api/reference/resources/models/methods/list), with no question attached. The server caches the list and filters it to recognized text model IDs. Listing a model does not guarantee support for structured output. A failed request never triggers a second paid model. On phones, the examples appear directly below the question. Tap **Review plan**, then **Run locally**. The answer appears above the detailed rules.

Live checks on the supplied synthetic extract reproduced the original 66 patients with Luna. Luna and Terra both interpreted the longer two-day question, which returned 18. The browser shows the model used for a successful plan, and the saved query includes its ID. Changing the model or the question invalidates the previous result. Other project models have not been individually tested.

Try **Rephrase with OpenAI** to see how a longer sentence can map to the same two rules. OpenAI labels the roles of placeholders in a controlled English question. SQL, counts and the descriptions of cohort rules are produced locally. The model has no tools or database connection.

- `POST /api/plan` accepts `{"question":"Study above 6%","use_ai":false}`. The response contains a preview or a request to rephrase. Planning never queries the database. Unknown vocabulary is rejected before any external request.
- Only approved words, comparison symbols and placeholders form the model input. “HbA1c above 6% after metformin” becomes `LAB above N1 percent after MED`. Diagnoses, medication names, lab names and numeric values are bound locally. The adapter sends that wording with fixed instructions and a strict schema to the [OpenAI Responses API](https://developers.openai.com/api/docs/guides/structured-outputs). It requests `store: false`. [Provider retention policies](https://developers.openai.com/api/docs/guides/your-data) still apply. Use only synthetic questions.
- Every numeric slot must be used exactly once. Local checks reject unsupported operators, ungrounded values, conflicts with nearby wording and disagreements with an available offline interpretation. Human review still matters. A structurally valid interpretation can misunderstand a question. Only **Run locally** submits the reviewed filters through the ordinary privacy guard.
- The interpreter supports the original study, type 2 diabetes, one recognized generic drug, minimum age at first start, HbA1c comparisons and follow-up in days. Use the builder for other codes. Counts are descriptive and cannot answer questions about causes, treatment recommendations or individual people.
- The default model is [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna). Set `OPENAI_MODEL` in the server environment for another compatible default. The adapter permits one active request and 30 planning attempts per process, with a 12-second socket timeout and no automatic retries. An unavailable provider gives **Local fallback** for supported questions. Clarification or conflicting interpretations stop before execution.
- `GET /api/catalog` exposes the configured model choices. `POST /api/models` accepts `{}` to check access. `POST /api/plan` with `use_ai` set to true accepts an optional `model` from the server list. The selection applies only to that request. Unlisted IDs are rejected locally. API keys are never accepted by these browser endpoints.

## Reproduce the study

Open **Cohort builder** and run the preset. The browser sends the following JSON to `POST /api/count` with `Content-Type: application/json`. The same request works in Postman.

```json
{
  "diagnosis": "44054006",
  "drug": "metformin",
  "min_age": 18,
  "lab": {"code": "4548-4", "op": "gt", "value": 5.7},
  "after_drug": true
}
```

| Cumulative criterion | Distinct patients |
|---|---:|
| Linked patients | 3,539 |
| SNOMED 44054006 at any time | 382 |
| Metformin and age at first START at least 18 | Protected to prevent subtraction |
| LOINC 4548-4 measured in % on a later day | 206 |
| At least one qualifying value above 5.7% | **66** |

The app never reads these documentation totals. The study computes them from the current folder. It parses the calendar day as written, including timestamps with an offset. No UTC conversion, elapsed-year approximation or rounding of lab results is applied. A person with only a same-day test or a value of exactly 5.7% fails the final rule. A later prescription cannot rescue a first start before adulthood. February 29 birthdays age on March 1 in non-leap years.

### A second way to catch mistakes

The date-shift bonus prompted a question. Could two totals agree while the wrong people qualify? CohorTwin checks exact membership in memory before publishing.

1. A Python pass keeps the earliest matching start and latest elevated test on **original days**. It compares the start to a birthday tuple.
2. A SQL query takes the highest test after the first start on **shifted days**. Age at prescription is computed before shifting, since a common day offset can cross a birthday boundary. The minimum completed age agrees with the earliest date for a fixed birth.
3. The build aborts if the two sets of tokens differ. Both paths share normalization, so `audit_source.py` provides an additional independent check for the **original extract** using unmodified source descriptions, decimal comparisons and direct CSV reads. This audit deliberately does not implement the cleaning rules for mutated datasets.
4. The peak distribution uses one maximum per patient. Adjacent ranges are combined until every displayed bin has at least ten people. The two sides of 5.7% remain separate. The chart is withheld if either side is too small.

## Query API

Each condition below can stand alone. Combine any of them using AND. Codes are strings. Drug matching accepts a generic ingredient, including in combination products, or an exact RxNorm code. The lab value is numeric and in the canonical unit. Supported comparisons are `lt`, `lte`, `eq`, `gte` and `gt`.

| Question | JSON body |
|---|---|
| Diabetes on any date | `{"diagnosis":"44054006"}` |
| Ever prescribed lisinopril | `{"drug":"lisinopril"}` |
| HbA1c greater than 6% | `{"lab":{"code":"4548-4","op":"gt","value":6}}` |
| Medication first started at age 40+ | `{"drug":"metformin","min_age":40}` |

`min_age` requires a drug. `after_drug` requires a drug and a lab. When true, only tests on strictly later days than the first matching start qualify. Omit it for independent lifetime criteria. An optional `within_days` window requires `after_drug: true`. Day 1 is the next calendar day. The upper bound is inclusive. `min_lab_days` counts distinct dates meeting the value and timing filters. Both day fields are integers between 1 and 36,500. The minimum cannot exceed the window.

### A second study, checked directly from the CSVs

How many members of the original cohort had qualifying results on **at least two distinct dates within 1,825 days**? In the builder, keep the original preset and enter `1825` for **Within days** and `2` for **Minimum distinct lab days**. The official files produce **18 distinct patients**. Changing the window to 365 days returns a protected response. Run this separate audit using the same data and state directories as the build.

```sh
python audit_source.py --data "/path/to/coherent-clinical-data-csv" --within-days 1825 --min-lab-days 2
```

The audit uses a set of unshifted calendar days and decimal readings from the CSVs. It compares patient membership with a shifted SQL query using `COUNT(DISTINCT day)`. Like the build, it exits on disagreement. It is a local operator check for the original challenge extract. It does not run through the interactive API's history.

- **200** returns one distinct patient count. **403** returns only `{"withheld":true}` for counts below ten, unsafe nested differences, and new groups beyond the history limit. **400** rejects invalid criteria and never echoes the request. Unsupported content types return 415.
- `GET /api/catalog` gives the bundled unit and generic dictionaries. `GET /api/report` returns aggregate quality and study results. **Export report** downloads the aggregate JSON, including safety results after a run.
- `POST /api/probe` with `{}` runs the same ingestion and query functions on a temporary batch. Click **Safety lab → Run tests** to see the checks. Each probe reports the observed decision and checks it against the intended rule.

## Data quality and privacy

| Source | Read | Retained | Removed |
|---|---:|---:|---:|
| Patients | 3,539 | 3,539 | 0 |
| Conditions | 35,874 | 35,874 | 0 |
| Medications | 371,210 | 371,210 | 0 |
| Observations | 1,480,409 | 1,464,520 | 15,889 |
| **Total** | **1,891,032** | **1,875,143** | **15,889** |

- **Accounting.** The loader checks schema, strips surrounding spaces, and fingerprints every complete source row including omitted fields. A repeated fingerprint is removed after its first occurrence. Distinct observations on the same day survive. A repeated patient ID uses the first valid patient record. Missing links, malformed rows, invalid dates, non-finite numbers and unknown units are checked. Each removed row has one primary reason and a one-based source record ordinal excluding the header. A CSV parser failure or missing column aborts the whole build. Input totals must equal stored rows plus removal entries for each file.
- **Blank fields.** Empty STOP and DEATHDATE become null. A blank encounter cannot break a valid patient link. Missing personal details are discarded with the other direct identifiers. Blank numeric results or units fail validation. Text results may have blank units and are keyed tokens in a categorical field. Optional cost and reason columns do not enter the research schema. The expandable ledger shows raw blank counts and overlapping accepted-row transformations per source.
- **Timing.** All stored clinical dates use ISO calendar days. Seventy reversed medication stops were cleared and logged individually in `corrections` so their valid starts remain available. Impossible dates are rejected. No timestamps, source birth dates or original date offsets are exposed to clients.
- **Terminology.** The bundled extract-specific RxNorm mapping covers 161 codes. A missing description can be resolved by code. For new codes, recognized ingredient names and selected metformin aliases can resolve the label. Unmapped medications are rejected. This is a curated local dictionary, with no external terminology service or claim of clinical completeness.
- **Units.** The 155-code observation dictionary designates one canonical unit or category per code. Ten g/dL results for 10834-0 were multiplied by ten to obtain g/L. Thirty [iU]/L values use the U/L alias on the three affected enzyme tests. For 33914-3, 14,640 mL/min values lack the body-area basis needed for the indexed target, so they were set aside. Another 1,249 observations were repeated rows. A new numeric code takes its first accepted unit from the known unit vocabulary and rejects incompatible subsequent values. The database checks one unit per code at build time.
- **Identity.** One stable patient token replaces the entire identity block. No name, address, driver, passport, encounter, payer or original patient ID is retained. Domain-separated HMAC-SHA256 outputs supply 128-bit tokens and a deterministic, nonzero day offset of at most 180 days in either direction. The same offset applies to birth, death, all starts, stops and observations. Clinical vocabulary codes remain for research. The private operator database contains pseudonymous records and must stay local.

### Why a minimum count is insufficient

Imagine two nested results of 20 and 19. Subtraction isolates one person even though both totals exceed the minimum. The dashboard works backward from the final answer, withholding intermediate totals if subtracting any visible later stage would leave one to nine people. A suppressed population also hides the source totals. A suppressed follow-up denominator hides the corresponding chart.

The HTTP server initializes a shared in-memory history with all visible study groups and chart bins. Each new candidate is compared with previously released memberships. If either group is a strict subset of the other and their sizes differ by fewer than ten, the response is withheld. The comparison and insertion take one lock, including for concurrent browser tabs. Repeating a released group is safe under this policy. At 256 distinct groups, including dashboard groups, the server refuses new ones instead of forgetting earlier decisions. This conservative policy can withhold an otherwise large count.

**Boundary.** Restarting the server clears interactive history. This guard handles pairs of nested sets. It cannot prevent inference from more complex combinations, auxiliary information, repeated refusals or comparisons between different snapshots. A shared deployment would need persistent history across users and exports, checks for newly isolated intersections and complements, and reviewed fixed releases or a formal privacy budget.

CohorTwin is a **local synthetic-data demonstration**. The server binds to loopback, restricts routes, checks host and origin, opens SQLite read-only for queries and accepts only typed filters. It does not implement multi-user authentication, encrypted storage, differential privacy or durable query history. Keep the raw data, key and database on a trusted machine. Never supply real patient information.

## Code guide and evidence

| Area | Implementation |
|---|---|
| CSV validation, private ledger, atomic replacement | [pipeline.py](cohortwin/pipeline.py), [schema.sql](cohortwin/schema.sql) |
| Dates, medication and lab rules | [rules.py](cohortwin/rules.py), [ingredients](cohortwin/ingredients.json), [units](cohortwin/units.json) |
| Cohort proof and chart | [research.py](cohortwin/research.py) |
| Nested differences and concurrent releases | [privacy.py](cohortwin/privacy.py) |
| Validated query builder and HTTP surface | [query.py](cohortwin/query.py), [server.py](cohortwin/server.py) |
| Question masking, limited AI roles and local validation | [assistant.py](cohortwin/assistant.py), [OpenAI adapter](cohortwin/openai_planner.py), [offline tests](tests/test_assistant.py) |
| Fault injection and regression coverage | [challenges.py](cohortwin/challenges.py), [tests](tests/test_platform.py) |
| Independent original-file audit | [audit_source.py](audit_source.py) |

The test suite generates temporary variations of the supplied schema and terminology. The ten live checks cover incompatible units, impossible dates, missing patient links, exact duplicates, non-finite numbers, blank values, impossible percentages, a single-person cohort, an identity lookup and a small nested difference. Additional tests cover inclusive time windows, same-day repeats, concurrent requests, shift stability, matching totals with different members, rollback and HTTP behavior.

## Attribution and AI log

Codex also implemented the optional question interpreter. We restricted model output to a role assignment and kept count computation local. A simulated response that changed “above” to “at least” would include an unintended boundary. The local validator now checks explicit comparisons and blocks conflicts. The automated tests substitute a simulated HTTPS response for the provider, including timeouts, refusal and malformed output. The recorded demo uses local rules.

Source data supplied through the Dumroo hackathon, derived from the [MITRE Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The terminology tables and aggregate results reflect normalization, pseudonymization and analysis of that extract. Source rows, private databases and credentials are excluded.

Codex generated the application, tests, analysis, documentation and demo workflow. Sound provided synthetic narration. Profiling showed that the initial blanket nominal-unit rule incorrectly rejected 4,999 numeric outcomes across three codes. The final dictionary distinguishes those codes from categorical text. An early interval rule also lost valid medication starts. The revised loader clears reversed stops and records each repair only for accepted rows. A review of the original dashboard found a small difference between two visible stages. The final release protects that stage and checks nested API results. A separate read of the supplied CSVs confirmed both cohort memberships.
