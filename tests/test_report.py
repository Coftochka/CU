"""Offline Project 2 report tests. All records here are fictitious."""
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cu_review import report


def example():
    """A synthetic equipment scheduling exercise, separate from the real rubric."""
    names = ["Препятствия", "Причины", "Последствия", "Цель смены", "Эффекты", "Уровни",
             "Цель диспетчера", "План смены", "План диспетчера", "Расписание"]
    quotes = [
        ["не готов станок", "нет ключа", "нет расписания", "занят проход",
         "нет тележки", "опаздывает мастер", "задержан курьер", "закрыт склад"],
        ["нет расписания", "закрыт склад"],
        ["поздний старт", "срыв отгрузки", "лишняя поездка", "простой", "перенос встречи"],
    ]
    decisions = [
        "Проверьте, достаточно ли сведений о курьере. Итог по пунктам пока предварительный.",
        "Вторая причина указана как пример, причинная связь не раскрыта.",
        "Последствия разнесены по сменам. Уточните, потребуется ли новая поездка.",
        "Цель содержит срок начала смены.",
        "Эффект учтён. Для обсуждения оставлена формулировка о сроке запуска.",
        "Названы ответственные за каждое действие.",
        "Сформулирован способ согласования.",
        "Не описано, что произойдёт при отказе.",
        "Есть запасной канал связи.",
        "Расписание содержит срок и ответственного.",
    ]
    responses = [
        "", "", "", "Запустить линию до 08:15.", "Смена начнётся раньше. Очередь станет короче.",
        "Ключ выдаёт диспетчер. Станок проверяет мастер.", "Подтвердить заявку за час до смены.",
        "", "Запросить свободное окно у дежурного.", "В 07:30 координатор сверяет заявки.",
    ]
    criteria = []
    for i, name in enumerate(names, 1):
        addr = f"B{i + 1}"
        value = responses[i-1]
        c = dict(id=i, title=name + " в учебной мастерской", short=name, score=int(i not in (2, 8)),
                 review=i in (1, 3, 5), note=[decisions[i-1]], refs=[],
                 rules=[dict(kind="text", text="Используйте только сведения о мастерской."),
                        dict(kind="pass", label="1 балл.", text="Ответ обоснован условиями смены."),
                        dict(kind="fail", label="0 баллов.", text="Нет необходимого обоснования.")])
        if i <= 3:
            c["points"] = []
            value = "В журнале смены записано:\n" + ", ".join(quotes[i-1]) + "."
            for j, phrase in enumerate(quotes[i-1], 1):
                pid = "SPK"[i-1] + str(j)
                c["points"].append(dict(id=pid, text=phrase.capitalize(),
                                        counted=pid not in ("S7", "P2"), review=pid in ("S7", "K3"),
                                        ref=dict(cell=addr, quote=phrase)))
        if i == 5:
            c["refs"].append(dict(kind="question", cell=addr, quote="начнётся раньше"))
        c["answers"] = [[dict(cell=addr, label="Журнал смены", text=value)]]
        criteria.append(c)
    return dict(version=1, name="Демонстрационная работа", total=8, context="Учебная мастерская",
                revision="Пример · вымышленные данные", criteria=criteria)


class ScriptReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "script":
            self.scripts.append("")

    def handle_data(self, data):
        if self.lasttag == "script" and data.strip():
            self.scripts[-1] += data


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.doc = example()
        self.c = self.doc["criteria"][0]

    def test_preset_snapshot(self):
        blank = report.new_report()
        self.assertEqual(len(blank["criteria"]), 10)
        self.assertEqual([p["id"] for c in blank["criteria"] for p in c.get("points", [])],
                         [f"{k}{i+1}" for k, n in zip("SPK", [8, 2, 5]) for i in range(n)])
        with self.assertRaises(ValueError):
            report.validate(blank)
        for c, demo in zip(blank["criteria"], self.doc["criteria"]):
            self.assertIsNone(c["score"])
            for key in ("score", "review", "note", "refs", "answers"):
                c[key] = demo[key]
            for p, sample in zip(c.get("points", []), demo.get("points", [])):
                p.update({k: sample[k] for k in ("counted", "review", "ref")})
        blank.update(name="Проба", total=8)
        with patch.object(report, "new_report", side_effect=AssertionError):
            page = report.render(blank)
        self.assertIn(blank["revision"], page)
        self.assertIn(blank["criteria"][-1]["title"], page)

    def test_preserve_numbered_rules(self):
        path = Path(__file__).resolve().parents[1] / "presets/Project2/p2_criteria.md"
        source = path.read_text(encoding="utf-8-sig").split("### 1. ", 1)[1].split("\n## ", 1)[0]
        expected = [s.strip().replace("**", "") for s in ("### 1. " + source).splitlines()
                    if s.strip()]
        actual = []
        for c in report.new_report()["criteria"]:
            actual.append(f"### {c['id']}. {c['title']}")
            for j, r in enumerate(c["rules"]):
                label = r.get("label", "") + ("." if r["kind"] == "item" else "")
                actual.append((label + " " + r["text"]).strip())
                if j == 0:
                    actual.extend(f"{i}. {p['text']}" for i, p in enumerate(c.get("points", []), 1))
        self.assertEqual(expected, actual)

    def test_refuse_new_preset_structure(self):
        with patch.object(Path, "read_text", return_value="### 1. Только один раздел"):
            with self.assertRaises(ValueError):
                report.new_report()

    def test_literal_text_and_offline_document(self):
        attack = '</script><img src=x onerror=alert(1)> & "текст" {{CSS}}'
        self.doc["name"] = self.c["note"][0] = attack
        self.c["answers"][0][0]["text"] += attack
        self.doc["links"] = [dict(label=attack),
                             dict(label="Описание", url="https://example.org/a?q=b")]
        page = report.render(self.doc)
        reader = ScriptReader()
        reader.feed(page)
        self.assertNotIn("img", reader.tags)
        self.assertNotIn("link", reader.tags)
        self.assertEqual(len(reader.scripts), 2)
        self.assertEqual(json.loads(reader.scripts[0]), self.doc)
        self.assertNotIn("innerHTML", reader.scripts[1])
        self.assertIn("default-src 'none'", page)

    def test_reject_unsafe_links(self):
        for link in ("javascript:alert(1)", "data:text/html,test", "file:///test", "//example.org",
                     "http://example.org", "https://a@example.org", "https://foo\\bar.test",
                     "https://127.0.0.1", "https://a.test\nx", "https://example.org:8080"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                report.render(dict(self.doc, links=[dict(label="A", url=link)]))

    def test_no_guessing_quotes(self):
        ref = self.c["points"][0]["ref"]
        ref["quote"] = "сдвиг"
        with self.assertRaisesRegex(ValueError, "дословного"):
            report.render(self.doc)
        self.c["answers"][0][0]["text"] += " сдвиг сдвиг"
        with self.assertRaisesRegex(ValueError, "повторяется"):
            report.render(self.doc)
        ref["occurrence"] = 2
        report.validate(self.doc)
        ref["occurrence"] = 3
        with self.assertRaisesRegex(ValueError, "вхождения"):
            report.render(self.doc)

    def test_shared_evidence_and_unconfirmed_points(self):
        first, second = self.c["points"][:2]
        second["ref"] = deepcopy(first["ref"])
        report.validate(self.doc)  # Two different problems can share a passage.
        del first["ref"]["quote"]
        with self.assertRaisesRegex(ValueError, "цитата"):
            report.validate(self.doc)
        first["counted"] = False
        report.validate(self.doc)

    def test_archived_work_without_detailed_status(self):
        for c in self.doc["criteria"][1:3]:
            for i, p in enumerate(c.pop("points"), 1):
                c["rules"].insert(i, dict(kind="item", label=str(i), text=p["text"]))
        reader = ScriptReader()
        reader.feed(report.render(self.doc))
        saved = json.loads(reader.scripts[0])
        self.assertEqual(saved, self.doc)
        self.assertNotIn("points", saved["criteria"][1])
        self.assertNotIn("points", saved["criteria"][2])

    def test_bad_shape(self):
        for key, value in (("id", True), ("score", False), ("review", 1), ("note", []),
                           ("points", self.c["points"][:-1]), ("rules", []), ("answers", [[]]),
                           ("refs", [dict(kind="context", cell="B99")]), ("unexpected", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                other = deepcopy(self.doc)
                other["criteria"][0][key] = value
                report.render(other)
        with self.assertRaises(ValueError):
            report.validate(dict(self.doc, total=9))
        with self.assertRaises(ValueError):
            report.validate(dict(self.doc, criteria=self.doc["criteria"][:-1]))

    def test_duplicate_address_and_json_key(self):
        self.c["answers"][0] *= 2
        with self.assertRaisesRegex(ValueError, "повтор адреса"):
            report.validate(self.doc)
        with self.assertRaisesRegex(ValueError, "повтор ключа"):
            json.loads('{"score": 1, "score": 0}', object_pairs_hook=report.unique_object)

    def test_independent_states_and_no_match(self):
        self.assertEqual({(c["score"], c["review"]) for c in self.doc["criteria"]},
                         {(0, False), (1, False), (1, True)})
        self.doc["criteria"][7]["review"] = True
        point = self.c["points"][6]
        del point["ref"]
        point["reason"] = "Нет формулировки"
        report.validate(self.doc)
        self.c["review"] = False
        with self.assertRaises(ValueError):
            report.validate(self.doc)

    def test_portable_rebuild_and_preserve_old_file(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            data, page = folder / "ввод.json", folder / "результат.html"
            report.write_template(data)
            with self.assertRaises(FileExistsError):
                report.write_template(data)
            data.write_text(json.dumps(self.doc), encoding="utf-8")
            report.build(data, page)
            original = page.read_bytes()
            with self.assertRaises(FileExistsError):
                report.build(data, page)
            data.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                report.build(data, page, True)
            self.assertEqual(page.read_bytes(), original)
            data.write_text(json.dumps(dict(self.doc, name="Другой вариант")), encoding="utf-8")
            report.build(data, page, True)
            self.assertNotEqual(page.read_bytes(), original)
            self.assertEqual(set(folder.iterdir()), {data, page})


if __name__ == "__main__":
    unittest.main()
