# Troubleshooting

## `401 Unauthorized`

The cookie is missing, expired, malformed, or belongs to a different logged-in session. Log in again, copy the **value** of `bff.cookie`, then use `export CU_BFF_COOKIE='…'`. Do not add `bff.cookie=` unless the variable intentionally contains a full cookie pair.

## A browser list says 10 rows but the script sees another count

The UI page size is unrelated to API pagination. The exporter follows `paging.totalCount` and requests `limit`/`offset` until all pages are collected. Trust `data/audit.json`, not a screenshot of one UI page.

## Answers are out of question order

Never use the position of `solution.answers`. The LMS returns answers in an arbitrary order. The exporter sorts `exercise.questionOrders` by `order` and joins answers through `questionId`. If a custom script does not do this, do not use its output.

## Some answers are blank

A blank answer can be a real source value. Compare `source_empty_answers` in `audit.json` with the original task only when needed; do not silently replace blanks or conclude they were lost.

## The list contains several homework variants or assignments

Do not infer the assignment from the URL or task ID. Inspect `assignment_names` in `audit.json`, set `selection.assignment_match`, then download again. Different variants may have different question IDs or counts.

## The question count differs across work

Set `expected_question_count = 0`, inspect `question_count_distribution`, and ask the reviewer whether all variants belong to one review batch. Do not force a fixed-width grade schema without their approval.

## Google Sheets formatting or formulas disappear

Create a new copy of the sheet template first. Write values only to the student, answer, per-question grade, and per-question comment cells. Do not overwrite formula columns for aggregate grades/comments or hidden/system columns. Validate the new copy against `sheets_payload.json`.

## A green status appears in the sheet

Green means “checked” in the referenced workflow. Remove any copied green direct formatting and do not add green conditional rules. A blank-score red warning may remain if it belongs to the template’s validation workflow.

## No Google Sheets connector is available

Do not pretend that the table was uploaded. Report the connector as the blocker, keep the CSV/JSON outputs local, and ask the user to connect Google Drive or perform the import manually.
