import json
import os
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from cu_review import cli


def task(task_id, name, order, answers):
    return {
        "id": task_id,
        "student": {"id": f"student-{task_id}", "lastName": "Тестов", "firstName": str(task_id)},
        "exercise": {"name": name, "questionOrders": [{"questionId": question_id, "order": position}
                       for question_id, position in order], "viewContent": []},
        "solution": {"answers": [{"question": {"id": question_id, "type": "input"}, "answer": answer}
                                  for question_id, answer in answers]},
    }


class PipelineTest(unittest.TestCase):
    def test_generic_account_with_multiple_question_counts(self):
        first = task(1, "Homework X", [(12, 2), (11, 1)], [(12, "<p>second</p>"), (11, "<p>first</p>")])
        second = task(2, "Homework X", [(21, 1), (22, 2), (23, 3)], [(23, ""), (21, "<p>one</p>"), (22, "<p>two</p>")])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.toml").write_text("""[lms]
list_url = "https://my.centraluniversity.ru/learn/tasks/students-tasks?course=77&reviewer=someone"
cookie_env = "ANOTHER_ACCOUNT_COOKIE"
cookie_name = "other.session"
[selection]
assignment_match = "Homework X"
expected_question_count = 0
[output]
directory = "data"
""", encoding="utf-8")
            def fake_get(url, cookie, cookie_name="bff.cookie"):
                self.assertEqual(cookie, "temporary")
                self.assertEqual(cookie_name, "other.session")
                if url.endswith("/1"):
                    return first
                if url.endswith("/2"):
                    return second
                return {"paging": {"totalCount": 2}, "items": [
                    {"id": 1, "exercise": {"name": "Homework X"}},
                    {"id": 2, "exercise": {"name": "Homework X"}},
                ]}
            with patch.dict(os.environ, {"ANOTHER_ACCOUNT_COOKIE": "temporary"}), patch.object(cli, "get_json", fake_get):
                cli.cmd_download(Namespace(config=str(root / "config.toml")))
            archive = json.loads((root / "data/submissions.json").read_text(encoding="utf-8"))
            self.assertEqual([q["answer_text"] for q in archive["submissions"][0]["questions"]], ["first", "second"])
            self.assertEqual(json.loads((root / "data/audit.json").read_text())["source_empty_answers"], 1)
            cli.cmd_prepare_review(Namespace(directory=str(root / "data")))
            template = json.loads((root / "data/review_template.json").read_text(encoding="utf-8"))
            for record in template["reviews"]:
                for question in record["questions"]:
                    question.update({"score": 1, "comment": "Checked"})
            (root / "data/reviews.json").write_text(json.dumps(template), encoding="utf-8")
            cli.cmd_validate_review(Namespace(directory=str(root / "data")))
            cli.cmd_export_csv(Namespace(directory=str(root / "data")))
            cli.cmd_sheets_payload(Namespace(directory=str(root / "data")))
            self.assertTrue((root / "data/review_export.csv").exists())
            self.assertEqual(json.loads((root / "data/sheets_payload.json").read_text())["question_count"], 3)

    def test_download_uses_config_cookie_when_environment_is_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            config.write_text("""[lms]
list_url = "https://my.centraluniversity.ru/learn/tasks/students-tasks"
cookie = "value="
""", encoding="utf-8")
            with patch.dict(os.environ, {"CU_BFF_COOKIE": ""}), patch.object(cli, "paged_list", return_value=[]) as fetch:
                with self.assertRaisesRegex(SystemExit, "Ни одна работа"):
                    cli.cmd_download(Namespace(config=config))
            self.assertEqual(fetch.call_args.args[1:], ("bff.cookie=value=", "bff.cookie"))

    def test_cookie_header_accepts_value_or_full_pair(self):
        self.assertEqual(cli.cookie_header("value", "new.cookie"), "new.cookie=value")
        self.assertEqual(cli.cookie_header("new.cookie=value; another=x", "ignored"), "new.cookie=value; another=x")


if __name__ == "__main__":
    unittest.main()
