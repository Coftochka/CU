"""Publish confirmed Project 2 grades and comments from a Google Sheets snapshot."""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .cli import HtmlText, cookie_header, load_json, load_settings, name_of

ORIGIN = "https://my.centraluniversity.ru"
TASKS = "/api/micro-lms/tasks"
HEADERS = (
    "ФИО", "Балл", "Ссылка на комментарий", "Комментарий подтвержден",
    "task_id", "source_url", "comment", "exercise_id", "reviewer_id",
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class LMS:
    def __init__(self, cookie: str, cookie_name: str):
        if not cookie or "\r" in cookie or "\n" in cookie:
            raise ValueError("Нужна действующая cookie LMS в локальном конфиге или окружении.")
        self.cookie = cookie_header(cookie, cookie_name)
        self.opener = build_opener(NoRedirect)

    def request(self, method: str, path: str, payload: dict | None = None):
        headers = {"Accept": "application/json", "Cookie": self.cookie}
        body = None
        if payload is not None:
            headers.update({"Content-Type": "application/json", "Origin": ORIGIN})
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(ORIGIN + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except HTTPError as error:
            raise RuntimeError(f"{method} {path}: HTTP {error.code}") from None
        except (URLError, TimeoutError):
            raise RuntimeError(f"{method} {path}: ответ LMS не получен") from None


@dataclass(frozen=True)
class Review:
    task_id: int
    student: str
    score: int
    comment: str
    exercise_id: str
    reviewer_id: str

    @property
    def path(self) -> str:
        return f"{TASKS}/{self.task_id}"


def spreadsheet_id(url: str) -> str:
    parsed = urlsplit(url)
    match = re.fullmatch(r"/spreadsheets/d/([\w-]+)(?:/edit)?/?", parsed.path, re.ASCII)
    if parsed.scheme != "https" or parsed.netloc != "docs.google.com" or not match:
        raise ValueError("Нужна ссылка на документ Google Sheets.")
    return match[1]


def prepare(snapshot: dict, url: str) -> tuple[list[Review], int]:
    if snapshot.get("spreadsheet_id") != spreadsheet_id(url):
        raise ValueError("Снимок получен из другой таблицы.")
    rows = snapshot.get("rows", [])
    if not rows or rows[0] != list(HEADERS):
        raise ValueError("Ожидается лист «Итоги» со столбцами A:I по инструкции проекта 2.")
    reviews, seen = [], set()
    skipped = 0
    for line, row in enumerate(rows[1:], 2):
        if not any(value is not None and value != "" for value in row):
            continue
        if len(row) != len(HEADERS) or type(row[3]) is not bool:
            raise ValueError(f"Строка {line}: нужен флажок подтверждения и служебные поля A:I.")
        student, score, visible_comment, approved, task_id, source, comment, exercise, reviewer = row
        task_id = str(task_id)
        if not re.fullmatch(r"[1-9][0-9]*", task_id) or task_id in seen:
            raise ValueError(f"Строка {line}: отсутствует или повторяется ID работы.")
        seen.add(task_id)
        if not approved:
            skipped += 1
            continue
        if not all(isinstance(value, str) and value.strip()
                   for value in (student, visible_comment, source, comment, reviewer)):
            raise ValueError(f"Строка {line}: не загружены ФИО, комментарий или данные публикации.")
        spreadsheet_id(source)
        if (type(score) not in (int, float) or not 0 <= score <= 10 or int(score) != score
                or not re.fullmatch(r"[1-9][0-9]*", str(exercise))):
            raise ValueError(f"Строка {line}: нужен целый балл 0–10 и ID задания.")
        score_header = comment.splitlines()[0].strip().replace(" \u00b7 ", " ")
        if (visible_comment != comment
                or score_header != f"Письменная часть {int(score)}/10"):
            raise ValueError(f"Строка {line}: импортированный комментарий или балл расходятся.")
        reviews.append(Review(int(task_id), student, int(score), comment.strip(),
                              str(exercise), reviewer))
    return reviews, skipped


def verify_target(review: Review, task: dict, filters: dict[str, list[str]]) -> None:
    exercise = task["exercise"]
    reviewer = task.get("reviewer") or {}
    reviewer_id = reviewer.get("id") or task.get("reviewerId")
    exercise_id = str(exercise.get("id") or task.get("exerciseId") or "")
    course_id = str((task.get("course") or {}).get("id") or task.get("courseId") or "")
    if (str(task["id"]) != str(review.task_id)
            or normalized_name(name_of(task)) != normalized_name(review.student)
            or exercise_id != review.exercise_id
            or filters.get("reviewer") != [review.reviewer_id]
            or exercise_id not in filters.get("exercise", [])
            or (course_id and filters.get("course") != [course_id])
            or str(reviewer_id or "") != review.reviewer_id):
        raise ValueError(f"Работа {review.task_id}: данные LMS расходятся с утверждённой строкой.")
    if exercise.get("questionOrders") or exercise.get("questions") or exercise.get("maxScore") != 10:
        raise ValueError(f"Работа {review.task_id}: ожидается письменное задание на 10 баллов без вопросов.")
    if task.get("isSkillLevelEnabled") and task.get("scoreSkillLevel") is None:
        raise ValueError(f"Работа {review.task_id}: LMS также требует уровень навыка.")


def normalized_name(value: str) -> str:
    return " ".join(value.casefold().replace("ё", "е").split())


def has_comment(expected: str, comments: list[dict]) -> bool:
    for row in comments:
        if row.get("deletedAt"):
            continue
        parser = HtmlText()
        parser.feed(row.get("content") or "")
        parser.close()
        if " ".join("".join(parser.parts).split()) == " ".join(expected.split()):
            return True
    return False


def confirm(check, error: str) -> None:
    for delay in (0, 0.5, 1, 2):
        if delay:
            time.sleep(delay)
        if check():
            return
    raise RuntimeError(error)


def publish(lms: LMS, review: Review, task: dict, comment_matches: bool) -> None:
    comments_path = review.path + "/comments"
    if task.get("score") != review.score:
        lms.request("PUT", review.path + "/evaluate", {
            "score": review.score,
            "scoreSkillLevel": task.get("scoreSkillLevel"),
            "extraScore": None,
        })
        confirm(lambda: lms.request("GET", review.path).get("score") == review.score,
                "LMS не подтвердила балл после записи.")
    if not comment_matches:
        content = "".join(f"<p>{html.escape(line)}</p>" for line in review.comment.splitlines())
        lms.request("POST", comments_path, {"content": content, "attachments": []})
        confirm(lambda: has_comment(review.comment, lms.request("GET", comments_path)),
                "LMS подтвердила балл, но ещё не подтвердила комментарий.")


def cmd_publish_project2(args: argparse.Namespace) -> None:
    reviews, skipped = prepare(load_json(Path(args.snapshot)), args.sheet_url)
    print(f"Подтверждённых строк: {len(reviews)}. Без подтверждения: {skipped}.", flush=True)
    if not reviews:
        return
    settings = load_settings(Path(args.config))
    filters = parse_qs(urlsplit(settings.list_api_url).query)
    cookie = os.getenv(settings.cookie_env)
    if not cookie and settings.cookie:
        cookie = f"{settings.cookie_name}={settings.cookie}"
    lms = LMS(cookie or "", settings.cookie_name)
    verified = []
    for review in reviews:
        task = lms.request("GET", review.path)
        verify_target(review, task, filters)
        score_matches = task.get("score") == review.score
        comment_matches = has_comment(review.comment, lms.request("GET", review.path + "/comments"))
        verified.append((review, task, comment_matches))
        grade = "балл уже совпадает" if score_matches else f"{review.score}/10 к публикации"
        comment = "комментарий уже есть" if comment_matches else "комментарий к публикации"
        print(f"{review.task_id} | {review.student} | {grade} | {comment}", flush=True)
    if not args.apply:
        print("Сверка завершена. Для записи требуется --apply.")
        return
    failed = []
    for review, task, comment_matches in verified:
        try:
            publish(lms, review, task, comment_matches)
        except (RuntimeError, ValueError, KeyError) as error:
            failed.append(str(review.task_id))
            print(f"{review.task_id}: {error}", flush=True)
        else:
            print(f"{review.task_id}: балл и комментарий подтверждены в LMS.", flush=True)
    print(f"Подтверждено работ: {len(verified) - len(failed)}/{len(verified)}.")
    if failed:
        raise SystemExit("Требуют повторной сверки: " + ", ".join(failed))
