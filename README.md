# CU Review Agent

This repository lets a Codex-style agent take a reviewer from a Central University LMS queue to a separate, manually reviewable Google Sheets table.

It is designed for any CU task-list URL, any current reviewer session cookie, any assignment name, and any number of questions. The cookie name is configurable (currently `bff.cookie`). Cookies are read only from the environment, never written to configuration, JSON, CSV, logs, or Google Sheets.

## The workflow

1. The agent asks the reviewer for a CU task-list URL and a temporary session cookie.
2. The reviewer creates `config.toml` from `examples/config.toml` and puts the cookie in an environment variable.
3. `download` calls the LMS read-only API, produces a normalized JSON archive and a completeness audit.
4. The reviewer writes checking rules in `instructions/review.md`, or sends them in chat. The agent fills `data/reviews.json`; it must never submit grades back to the LMS.
5. `validate-review` checks each submission/question before export.
6. `make-sheets-payload` creates a payload for an agent with Google Drive access. That agent makes a **new copy** of the Google Sheets template, fills it, and returns its URL. The reviewer performs the final manual check.

## Fast start

```bash
cd cu-review-agent
cp examples/config.toml config.toml
export CU_BFF_COOKIE='value of bff.cookie, not the cookie name'
python3 -m cu_review download --config config.toml
python3 -m cu_review prepare-review
```

Then edit `instructions/review.md` or tell the agent the review rules. After it creates `data/reviews.json`:

```bash
python3 -m cu_review validate-review
python3 -m cu_review export-csv
python3 -m cu_review make-sheets-payload
```

Generated data stays under the configured output directory (normally `data/` beside `config.toml`), which is ignored by Git.

## Getting a temporary session cookie

1. Log in to `https://my.centraluniversity.ru` in your own browser.
2. Open DevTools → **Application** (or Storage) → **Cookies** → `https://my.centraluniversity.ru`.
3. Copy the value of `bff.cookie`.
4. Paste it into the terminal through an environment variable, not a file:

```bash
export CU_BFF_COOKIE='paste value here'
```

Do not send the cookie to a repository, commit it, place it in a ticket, or include it in a Google Sheet. Rotate it by logging out/in if it was exposed.

## Agent-facing instructions

Read [AGENTS.md](AGENTS.md) before acting. It contains the required sequence, the review-result contract, and Google Sheets safety rules.

## Outputs

- `data/submissions.json` — normalized source archive; preserves question order by LMS question ID.
- `data/audit.json` — counts and warnings; use it to distinguish source-empty answers from a failed export.
- `data/reviews.json` — agent-produced grades/comments in a validated, explicit format.
- `data/review_export.csv` — portable table for local inspection.
- `data/sheets_payload.json` — values needed to populate a copied Google Sheets template without overwriting its formulas.

## Troubleshooting

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for known portal/API/Sheets issues and [docs/GOOGLE_SHEETS.md](docs/GOOGLE_SHEETS.md) for the copy-and-fill procedure.
