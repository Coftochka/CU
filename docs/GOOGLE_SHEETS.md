# Google Sheets handoff

Template: [CU Review Template](https://docs.google.com/spreadsheets/d/1dsGYM0De0TNfNrKYwYFCkRuk9gp0ZxOUYydzyJEXZdI/edit)

The template has a single `Проверка` sheet with frozen header/first column, score and aggregate-comment formulas, wrapping, widths, and neutral status formatting. It deliberately contains no student data and no green “checked” indicator. Its visible layout covers ten questions because that was the source course layout; it is a visual/formula baseline, not a limit on exports.

## Required agent procedure

1. Use Google Drive to copy the whole template into a **new** spreadsheet named for the course and assignment. Never edit this template.
2. Use `data/sheets_payload.json` as the only data source. Update question header cells to the actual question text where supplied.
3. If the payload has ten questions, write student names in column A; answers, per-question scores, and comments in each question’s three-cell group. Preserve formula columns B:K and L.
4. If the payload has a different number of questions, create an equivalent layout: one score column per question, then one aggregate-comments column, then three columns (`answer`, `score`, `comment`) per question. Copy the template’s cell format, row heights, widths, and wrapping into added columns/rows; adjust aggregate formulas to the actual question count. Do not silently drop questions or add fake blank questions.
5. Keep template formatting, frozen row/column, widths, row heights, and conditional formatting. Do not copy hidden columns from another workbook; do not add green fills or “checked” statuses.
6. Compare every written value to the payload, confirm score/comment cells not deliberately written are blank, and return the new spreadsheet URL to the reviewer.

The reviewer checks the table manually and decides whether to transfer grades to the LMS.
