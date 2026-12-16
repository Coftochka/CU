"""Выгрузка работ из LMS, подготовка проверки и публикация подтверждённых результатов."""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


class HtmlText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"p", "br", "li", "tr", "div"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return re.sub(r"\n{3,}", "\n\n", html.unescape("".join(self.parts))).strip()


def plain_html(value: str | None) -> str:
    parser = HtmlText()
    parser.feed(value or "")
    return parser.text()


class RussianArgumentParser(argparse.ArgumentParser):
    """Локализует стандартные заголовки справки argparse."""

    def format_help(self) -> str:
        return (super().format_help()
                .replace("usage:", "Использование:")
                .replace("positional arguments:", "Команды:")
                .replace("options:", "Параметры:"))


@dataclass(frozen=True)
class Settings:
    list_api_url: str
    cookie_env: str
    cookie_name: str
    cookie: str
    assignment_match: str
    expected_question_count: int
    output_dir: Path


def load_settings(path: Path) -> Settings:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    lms = raw["lms"]
    selection = raw.get("selection", {})
    output = raw.get("output", {})
    source_url = str(lms["list_url"])
    parsed = urlsplit(source_url)
    if parsed.scheme != "https" or parsed.netloc != "my.centraluniversity.ru":
        raise ValueError("list_url должен указывать на https://my.centraluniversity.ru")
    if parsed.path == "/api/micro-lms/tasks":
        api_path = parsed.path
    elif parsed.path.startswith("/learn/tasks/students-tasks"):
        api_path = "/api/micro-lms/tasks"
    else:
        raise ValueError("list_url должен быть ссылкой ЦУ students-tasks или /api/micro-lms/tasks")
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
             if key not in {"pageNumber", "pageSize", "limit", "offset"}]
    list_api_url = urlunsplit((parsed.scheme, parsed.netloc, api_path, urlencode(query, doseq=True), ""))
    output_dir = Path(output.get("directory", "data"))
    if not output_dir.is_absolute():
        output_dir = path.parent / output_dir
    return Settings(
        list_api_url=list_api_url,
        cookie_env=str(lms.get("cookie_env", "CU_BFF_COOKIE")),
        cookie_name=str(lms.get("cookie_name", "bff.cookie")),
        cookie=str(lms.get("cookie", "")),
        assignment_match=str(selection.get("assignment_match", "")),
        expected_question_count=int(selection.get("expected_question_count", 0)),
        output_dir=output_dir,
    )


def cookie_header(cookie: str, cookie_name: str) -> str:
    return cookie if "=" in cookie else f"{cookie_name}=" + cookie


def get_json(url: str, cookie: str, cookie_name: str = "bff.cookie") -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json", "Cookie": cookie_header(cookie, cookie_name)})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def paged_list(api_url: str, cookie: str, cookie_name: str) -> list[dict[str, Any]]:
    parsed = urlsplit(api_url)
    base_query = parse_qsl(parsed.query, keep_blank_values=True)
    def page(offset: int) -> dict[str, Any]:
        query = urlencode(base_query + [("limit", "100"), ("offset", str(offset))], doseq=True)
        return get_json(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, "")), cookie, cookie_name)
    first = page(0)
    items = list(first.get("items", []))
    total = int(first["paging"]["totalCount"])
    while len(items) < total:
        next_page = page(len(items))
        batch = next_page.get("items", [])
        if not batch:
            raise RuntimeError(f"Пагинация API остановилась на {len(items)} из {total} работ")
        items.extend(batch)
    if len(items) != total:
        raise RuntimeError(f"Ожидалось {total} работ, получено {len(items)}")
    return items


def name_of(task: dict[str, Any]) -> str:
    student = task.get("student") or {}
    return " ".join(filter(None, [student.get("lastName"), student.get("firstName"), student.get("middleName")]))


def find_text(value: Any, question_id: int) -> str | None:
    """Пытается найти текст вопроса в данных LMS без предположения о схеме."""
    if isinstance(value, dict):
        if value.get("id") == question_id:
            for key in ("question", "text", "content", "title", "description"):
                candidate = value.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    return plain_html(candidate)
        for nested in value.values():
            result = find_text(nested, question_id)
            if result:
                return result
    elif isinstance(value, list):
        for nested in value:
            result = find_text(nested, question_id)
            if result:
                return result
    return None


def normalize_task(task: dict[str, Any]) -> dict[str, Any]:
    exercise = task.get("exercise") or {}
    question_orders = sorted(exercise.get("questionOrders") or [], key=lambda entry: entry["order"])
    answer_by_id = {entry["question"]["id"]: entry for entry in (task.get("solution") or {}).get("answers", [])}
    questions = []
    for entry in question_orders:
        question_id = entry["questionId"]
        answer = answer_by_id.get(question_id, {})
        prompt = find_text(exercise.get("viewContent"), question_id)
        questions.append({
            "question_id": question_id,
            "order": entry["order"],
            "type": (answer.get("question") or {}).get("type"),
            "prompt": prompt,
            "answer_html": answer.get("answer") or "",
            "answer_text": plain_html(answer.get("answer")),
        })
    return {
        "submission_id": task["id"],
        "assignment_name": exercise.get("name", ""),
        "student": {"name": name_of(task), "id": (task.get("student") or {}).get("id")},
        "questions": questions,
    }


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def cmd_download(args: argparse.Namespace) -> None:
    settings = load_settings(Path(args.config))
    cookie = os.getenv(settings.cookie_env)
    if not cookie and settings.cookie:
        cookie = f"{settings.cookie_name}={settings.cookie}"
    if not cookie:
        raise SystemExit(f"Задай lms.cookie в локальном конфиге или {settings.cookie_env} в окружении.")
    items = paged_list(settings.list_api_url, cookie, settings.cookie_name)
    names = Counter((item.get("exercise") or {}).get("name", "") for item in items)
    if settings.assignment_match:
        matcher = re.compile(settings.assignment_match, re.IGNORECASE)
        items = [item for item in items if matcher.search((item.get("exercise") or {}).get("name", ""))]
    if not items:
        raise SystemExit("Ни одна работа не соответствует selection.assignment_match.")
    parsed = urlsplit(settings.list_api_url)
    detail_base = urlunsplit((parsed.scheme, parsed.netloc, "/api/micro-lms/tasks", "", ""))
    submissions = [normalize_task(get_json(f"{detail_base}/{item['id']}", cookie, settings.cookie_name)) for item in items]
    counts = Counter(len(row["questions"]) for row in submissions)
    if settings.expected_question_count and set(counts) != {settings.expected_question_count}:
        raise SystemExit(f"Ожидалось {settings.expected_question_count} вопросов, получено {dict(counts)}")
    archive = {"source": {"list_api_url": settings.list_api_url}, "submissions": submissions}
    empty = sum(not question["answer_text"] for row in submissions for question in row["questions"])
    audit = {"selected_submissions": len(submissions), "assignment_names": dict(names),
             "selected_assignment_names": dict(Counter(row["assignment_name"] for row in submissions)),
             "question_count_distribution": dict(counts), "source_empty_answers": empty,
             "total_answer_cells": sum(question_count * submission_count
                                       for question_count, submission_count in counts.items())}
    dump(settings.output_dir / "submissions.json", archive)
    dump(settings.output_dir / "audit.json", audit)
    print(json.dumps(audit, ensure_ascii=False, indent=2))


def template_for(archive: dict[str, Any]) -> dict[str, Any]:
    return {"reviews": [{"submission_id": row["submission_id"], "questions": [
        {"question_id": question["question_id"], "score": None, "comment": ""}
        for question in row["questions"]]} for row in archive["submissions"]]}


def cmd_prepare_review(args: argparse.Namespace) -> None:
    source = Path(args.directory) / "submissions.json"
    target = Path(args.directory) / "review_template.json"
    if not source.exists():
        raise SystemExit("Сначала запусти download.")
    dump(target, template_for(load_json(source)))
    print(f"Создан {target}; после проверки скопируй его в reviews.json.")


def index_reviews(reviews: dict[str, Any]) -> dict[int, dict[int, dict[str, Any]]]:
    result: dict[int, dict[int, dict[str, Any]]] = {}
    for row in reviews.get("reviews", []):
        submission_id = row.get("submission_id")
        if submission_id in result:
            raise ValueError(f"Повторяющаяся проверка для работы {submission_id}")
        result[submission_id] = {question["question_id"]: question for question in row.get("questions", [])}
    return result


def checked_reviews(archive: dict[str, Any], reviews: dict[str, Any]) -> dict[int, dict[int, dict[str, Any]]]:
    indexed = index_reviews(reviews)
    expected_ids = {row["submission_id"] for row in archive["submissions"]}
    if set(indexed) != expected_ids:
        raise ValueError("Идентификаторы работ в reviews.json не совпадают с submissions.json")
    for row in archive["submissions"]:
        expected_questions = {question["question_id"] for question in row["questions"]}
        actual_questions = set(indexed[row["submission_id"]])
        if actual_questions != expected_questions:
            raise ValueError(f"Идентификаторы вопросов не совпадают для работы {row['submission_id']}")
        for review in indexed[row["submission_id"]].values():
            if review.get("score") is not None and not isinstance(review["score"], (int, float)):
                raise ValueError("Каждая непустая оценка должна быть числом")
            if not isinstance(review.get("comment", ""), str):
                raise ValueError("Каждый комментарий должен быть строкой")
    return indexed


def cmd_validate_review(args: argparse.Namespace) -> None:
    directory = Path(args.directory)
    archive, reviews = load_json(directory / "submissions.json"), load_json(directory / "reviews.json")
    checked_reviews(archive, reviews)
    print("reviews.json соответствует каждой выгруженной работе и каждому вопросу.")


def export_rows(archive: dict[str, Any], reviews: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    indexed = checked_reviews(archive, reviews)
    question_count = max(len(row["questions"]) for row in archive["submissions"])
    headers = ["ФИО"] + [f"Оценка {number}" for number in range(1, question_count + 1)] + ["Все комментарии"]
    headers += sum(([f"Ответ {number}", f"Оценка вопроса {number}", f"Комментарий проверяющего {number}"]
                    for number in range(1, question_count + 1)), [])
    rows = []
    for row in archive["submissions"]:
        question_reviews = indexed[row["submission_id"]]
        score_cells, comments, triples = [], [], []
        for question in row["questions"]:
            review = question_reviews[question["question_id"]]
            score = "" if review.get("score") is None else str(review["score"])
            comment = review.get("comment", "")
            score_cells.append(score)
            if comment:
                comments.append(f"Вопрос {question['order']}: {comment}")
            triples.extend([question["answer_text"], score, comment])
        triples.extend([""] * (3 * (question_count - len(row["questions"]))))
        rows.append([row["student"]["name"], *score_cells, "\n\n".join(comments), *triples])
    return headers, rows


def cmd_export_csv(args: argparse.Namespace) -> None:
    directory = Path(args.directory)
    headers, rows = export_rows(load_json(directory / "submissions.json"), load_json(directory / "reviews.json"))
    path = directory / "review_export.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle); writer.writerow(headers); writer.writerows(rows)
    print(f"Создан {path} ({len(rows)} строк × {len(headers)} столбцов).")


def cmd_sheets_payload(args: argparse.Namespace) -> None:
    directory = Path(args.directory)
    archive, reviews = load_json(directory / "submissions.json"), load_json(directory / "reviews.json")
    indexed = checked_reviews(archive, reviews)
    question_count = max(len(row["questions"]) for row in archive["submissions"])
    payload = {"question_count": question_count, "headers": [], "rows": [],
               "layout": {"student_column": "A", "derived_score_columns": "B onward",
                          "derived_comments_column": "after derived scores",
                          "question_block": ["answer", "score", "comment"]}}
    prompts = archive["submissions"][0]["questions"]
    payload["headers"] = [{"question": item["order"], "prompt": item.get("prompt") or f"Вопрос {item['order']}: ответ"} for item in prompts]
    for row in archive["submissions"]:
        fields = []
        for question in row["questions"]:
            review = indexed[row["submission_id"]][question["question_id"]]
            fields.append({"question": question["order"], "answer": question["answer_text"],
                           "score": review.get("score"), "comment": review.get("comment", "")})
        payload["rows"].append({"submission_id": row["submission_id"], "student": row["student"]["name"], "questions": fields})
    dump(directory / "sheets_payload.json", payload)
    print(f"Создан {directory / 'sheets_payload.json'} для новой копии шаблона Google Sheets.")


def build_parser() -> argparse.ArgumentParser:
    from .project2 import cmd_project2_queue
    from .publish import cmd_publish
    from .publish_project2 import cmd_publish_project2
    from .sync import cmd_sync

    parser = RussianArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sync = sub.add_parser("sync", help="Получить обновления Git и применить fast-forward")
    sync.set_defaults(func=cmd_sync)
    queue = sub.add_parser("project2-queue", help="Сверить очередь проекта 2 с локальными работами")
    queue.add_argument("--config", default="config.toml", help="Путь к config.toml")
    queue.set_defaults(func=cmd_project2_queue)
    download = sub.add_parser("download", help="Скачать работы из LMS")
    download.add_argument("--config", default="config.toml", help="Путь к config.toml")
    download.set_defaults(func=cmd_download)
    publish = sub.add_parser("publish-project2", help="Сверить и опубликовать итоги проекта 2")
    publish.add_argument("--sheet-url", required=True, help="Ссылка на итоговую таблицу Google")
    publish.add_argument("--snapshot", required=True, help="Свежий JSON листа «Итоги» из коннектора")
    publish.add_argument("--config", default="config.toml", help="Путь к config.toml")
    publish.add_argument("--apply", action="store_true", help="Записать подтверждённые результаты в LMS")
    publish.set_defaults(func=cmd_publish_project2)
    for name, func in (("prepare-review", cmd_prepare_review), ("validate-review", cmd_validate_review),
                       ("export-csv", cmd_export_csv), ("make-sheets-payload", cmd_sheets_payload)):
        command = sub.add_parser(name)
        command.add_argument("--directory", default="data", help="Каталог с данными")
        command.set_defaults(func=func)
    publish = sub.add_parser("publish", help="Сверить и опубликовать утверждённые результаты в LMS")
    publish.add_argument("--config", default="config.toml", help="Путь к config.toml")
    publish.add_argument("--directory", help="Каталог данных, по умолчанию output.directory")
    selection = publish.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true", help="Все работы из submissions.json")
    selection.add_argument("--submission-id", type=int, help="ID работы из URL")
    selection.add_argument("--student-id", help="ID студента из submissions.json")
    selection.add_argument("--student", help="ФИО студента целиком")
    publish.add_argument("--apply", action="store_true", help="Отправить баллы и комментарии в LMS")
    publish.set_defaults(func=cmd_publish)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        args.func(args)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        raise SystemExit(f"Error: {error}") from error
