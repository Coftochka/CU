import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cu_review import publish_project2 as module

URL = "https://docs.google.com/spreadsheets/d/summary/edit?gid=55"
SOURCE = "https://docs.google.com/spreadsheets/d/source/edit"
COMMENT = "Письменная часть · 8/10\n\nПричина <тест> & проверка."


class FakeLMS:
    def __init__(self):
        self.grade = None
        self.comments = []
        self.writes = []
        self.reads = []
        self.reviewer = "reviewer"

    def request(self, method, path, payload=None):
        if method == "GET":
            self.reads.append(path)
            if path.endswith("/comments"):
                return self.comments
            return {
                "id": int(path.rsplit("/", 1)[-1]),
                "score": self.grade,
                "student": {"lastName": "Тестов", "firstName": "Тест"},
                "reviewer": {"id": self.reviewer},
                "exercise": {"id": 101, "questionOrders": [], "maxScore": 10},
            }
        self.writes.append((method, path, payload))
        if method == "PUT":
            self.grade = payload["score"]
        if method == "POST":
            self.comments.append({"content": payload["content"]})


def snapshot():
    return {"spreadsheet_id": "summary", "rows": [
        list(module.HEADERS),
        ["Тестов Тест", 8, COMMENT, True, 27, SOURCE, COMMENT, 101, "reviewer"],
        ["Другой Студент", 8, COMMENT, False, 32, SOURCE, COMMENT, 101, "reviewer"],
    ]}


class Project2PublishTest(unittest.TestCase):
    def run_command(self, lms, apply):
        with tempfile.TemporaryDirectory() as work:
            config = Path(work) / "config.toml"
            config.write_text(
                '[lms]\nlist_url="https://my.centraluniversity.ru/learn/tasks/students-tasks?'
                'course=1204&state=review&exercise=101&reviewer=reviewer"\ncookie="mock"\n'
            )
            path = Path(work) / "snapshot.json"
            path.write_text(json.dumps(snapshot()), encoding="utf-8")
            args = argparse.Namespace(sheet_url=URL, snapshot=path, config=config, apply=apply)
            with patch.object(module, "LMS", return_value=lms), contextlib.redirect_stdout(io.StringIO()):
                module.cmd_publish_project2(args)

    def test_preflight_is_read_only_and_ignores_unapproved_rows(self):
        lms = FakeLMS()
        self.run_command(lms, apply=False)
        path = module.TASKS + "/27"
        self.assertEqual(lms.reads, [path, path + "/comments"])
        self.assertEqual(lms.writes, [])

    def test_publish_is_verified_and_retry_does_not_duplicate_comment(self):
        lms = FakeLMS()
        self.run_command(lms, apply=True)
        self.run_command(lms, apply=True)
        path = module.TASKS + "/27"
        self.assertEqual(lms.writes, [
            ("PUT", path + "/evaluate", {"score": 8, "scoreSkillLevel": None, "extraScore": None}),
            ("POST", path + "/comments", {
                "content": "<p>Письменная часть · 8/10</p><p></p>"
                           "<p>Причина &lt;тест&gt; &amp; проверка.</p>",
                "attachments": [],
            }),
        ])

    def test_mismatching_reviewer_prevents_publication(self):
        lms = FakeLMS()
        lms.reviewer = "someone-else"
        with self.assertRaisesRegex(ValueError, "данные LMS"):
            self.run_command(lms, apply=True)
        self.assertEqual(lms.writes, [])

    def test_import_error_or_mismatched_score_cannot_be_published(self):
        for value in ("#REF!", 7):
            with self.subTest(value=value):
                data = snapshot()
                data["rows"][1][1] = value
                with self.assertRaises(ValueError):
                    module.prepare(data, URL)

    def test_snapshot_must_belong_to_the_requested_sheet(self):
        with self.assertRaisesRegex(ValueError, "другой таблицы"):
            module.prepare(snapshot(), SOURCE)
