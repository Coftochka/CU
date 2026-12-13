# Agent playbook

## Scope and safety

- Treat the LMS as **read-only**. Do not click “finish review”, publish grades, add comments, change task state, or call a write endpoint.
- Ask for a *task-list URL* and a temporary cookie value only when needed. Explain the `bff.cookie` steps in the README. Never echo the value, put it in `config.toml`, save it in `.env`, or commit it.
- Keep student answers and reviewer feedback local unless the reviewer explicitly asks to put results in a newly created Google Sheet.
- The final Google Sheet is a draft for human review, never a proof that a task has been checked in the LMS.

## Required sequence

1. Inspect `config.toml`, `instructions/review.md`, and `docs/TROUBLESHOOTING.md`.
2. If the config is absent, ask for the CU list URL, optional assignment-name match, and cookie. Create `config.toml` from the example without secrets.
3. Run `python3 -m cu_review download --config config.toml`. Report `audit.json`: selected submissions, question-count distribution, and source-empty answers.
4. If `assignment_match` was not set and the list has more than one assignment name, stop and ask the user which assignment(s) to include. Do not guess from the URL or task IDs.
5. Read the user’s review instruction. It must state the rubric/criteria, scoring scale, feedback style, and handling of missing answers. If any of these would materially change grades, ask a concise question before grading.
6. Create `data/reviews.json` from `data/review_template.json`. Each question record needs `score` (number or null) and `comment` (string). Preserve `submission_id` and `question_id`.
7. Run `validate-review`; fix errors before export. Never fabricate a score for a missing answer—use the reviewer’s stated policy.
8. Run `export-csv` and `make-sheets-payload`.
9. With the Google Drive connector, make a **new spreadsheet copy** of the template listed in `docs/GOOGLE_SHEETS.md`; do not edit the template or a previous review table. Fill only the designated value cells, retain formulas and formatting, and never apply green “checked” status formatting.
10. Verify the copied sheet against `sheets_payload.json` cell-by-cell for student name, answer, score, and comment. Report the new table link and remind the reviewer to check it manually.

## Review contract

The agent’s written review must be grounded in the reviewer’s supplied instruction and the question/rubric. Avoid generic praise, do not claim sources not supplied, and make feedback actionable. It may recommend a grade; the human reviewer makes the final LMS decision.
