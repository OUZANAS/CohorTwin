# CohorTwin

**Answer: 66 patients.** They have type 2 diabetes, were 18 or older at their first metformin start, and had an HbA1c above 5.7% on a later day.

CohorTwin turns four raw CSV files into one private SQLite dataset that researchers can count from but never read row by row. [Try it online](https://cohortwin.vercel.app) without an account, or run it locally below.

![Study overview with the answer, cohort breakdown and pipeline totals](docs/overview.png)

## Run it

You need **Python 3.11 or newer**. There is nothing to install. Unzip the hackathon data, then run:

```sh
python run.py --data "/path/to/coherent-clinical-data-csv"
```

The command loads all four files, prints how many rows each rule affected, runs twelve bad-input tests, prints the answer and opens a local site at http://127.0.0.1:8765. Add `--build-only` to stop after the answer. Any folder with the same four files works.

| To do this | Run |
|---|---|
| Run the tests, no data needed | `python -m unittest discover -s tests` |
| Recheck the answer from the raw CSVs | `python audit_source.py --data "path"` |
| Reopen the last build | `python run.py --serve --open` |

## Where to find each requirement

| Requirement | What it does | Code |
|---|---|---|
| Ingestion | Loads four files into one store. Logs the position and reason of every removed row, and stops if totals do not balance. | [pipeline.py](cohortwin/pipeline.py) |
| Normalization | ISO dates, generic drug names, one unit per lab. Handles repeats, blanks and unknown patients. | [rules.py](cohortwin/rules.py) |
| Privacy | Keyed tokens replace patient IDs. Names, addresses and other ID numbers are never stored. | [pipeline.py](cohortwin/pipeline.py) |
| Query API | `POST /api/count` by diagnosis, lab or drug. Refuses counts under 10. | [query.py](cohortwin/query.py) |
| Date shifting | One offset per patient across all four files. The build stops if the shifted and original cohorts contain different people. | [research.py](cohortwin/research.py) |
| Bad inputs | Twelve tests through the real loader and query code. | [challenges.py](cohortwin/challenges.py) |
| Our own feature | Proof that the same people qualify before and after shifting, not only the same number. | [research.py](cohortwin/research.py) |

## Query it

```sh
curl -X POST http://127.0.0.1:8765/api/count -H "Content-Type: application/json" \
  -d '{"diagnosis":"44054006","drug":"metformin","min_age":18,"after_drug":true,"lab":{"code":"4548-4","op":"gt","value":5.7}}'
```

This returns `{"count": 66}`. A count that is too small, or too close to an earlier answer, returns `{"withheld": true}`.

## Several queries that together reveal one person

Two safe totals can expose someone by subtraction. If 20 people match one query and 19 of the same people match a stricter one, the difference is one person.

- **Built now.** The server remembers every group it has released. It refuses a new group that contains, or sits inside, an earlier one when they differ by one to nine people.
- **Needed for real use.** Keep that history permanently and across all users, check combinations of three or more groups, limit how many questions each researcher can ask, and add calibrated random noise under a fixed privacy budget.

## Limits

- The guard compares pairs of groups. It does not catch every combination, and a local restart clears its history.
- 14,640 kidney-function results use mL/min where the lab code expects mL/min/1.73 m². We set them aside because the missing body size cannot be recovered.
- Shifting dates keeps the gaps between events, so a rare sequence of events could still identify someone in real data.
- This is a demonstration on synthetic data. Do not load real patient records.

More detail is in the [full reference](docs/REFERENCE.md), including every cleaning rule, the API and the AI log. Hosting is covered in [HOSTING.md](HOSTING.md).

Data: [MITRE Coherent Data Set](https://registry.opendata.aws/synthea-coherent-data/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), cleaned and aggregated here.
