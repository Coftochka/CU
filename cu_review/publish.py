"""Publish approved reviews using the CU LMS assessor API."""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .cli import HtmlText, checked_reviews, cookie_header, load_json, load_settings, name_of

ORIGIN = "https://my.centraluniversity.ru"
TASKS = "/api/micro-lms/tasks"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class LMS:
    def __init__(self, cookie: str, cookie_name: str):
        if not cookie or "\r" in cookie or "\n" in cookie:
            raise ValueError("Нужна действующая cookie LMS в локальном конфиге или окружении.")
        self.cookie = cookie_header(cookie, cookie_name)
        self.opener = build_opener(NoRedirect)

    def request(self, method: str, path: str, payload: dict | None = None) -> Any:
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
    student: dict
    assignment: str
    results: list[dict]
    comment: str

    @property
    def path(self) -> str:
        return f"{TASKS}/{self.task_id}"

    @property
    def comments_path(self) -> str:
        return self.path + "/comments"


def normalized(text: str) -> str:
    return " ".join(text.casefold().replace("ё", "е").split())


def prepare(archive: dict, reviews: dict, args: argparse.Namespace) -> list[Review]:
    indexed = checked_reviews(archive, reviews)
    raw_reviews = {row["submission_id"]: row for row in reviews["reviews"]}
    candidates = archive["submissions"]
    if args.submission_id is not None:
        candidates = [row for row in candidates if row["submission_id"] == args.submission_id]
    if args.student_id:
        candidates = [row for row in candidates if str(row["student"].get("id")) == args.student_id]
    if args.student:
        candidates = [row for row in candidates
                      if normalized(row["student"]["name"]) == normalized(args.student)]
    if not candidates or (not args.all and len(candidates) != 1):
        raise ValueError(f"В локальной выгрузке найдено работ: {len(candidates)}. Уточни --submission-id.")
    if len({row["submission_id"] for row in candidates}) != len(candidates):
        raise ValueError("В исходной выгрузке повторяются ID работ.")

    prepared = []
    for row in candidates:
        task_id = row["submission_id"]
        if type(task_id) is not int or task_id <= 0:
            raise ValueError("ID работы должен быть положительным целым числом.")
        results, comments = [], []
        question_ids = [q["question_id"] for q in row["questions"]]
        source_reviews = raw_reviews[task_id]
        if (not question_ids or len(set(question_ids)) != len(question_ids)
                or len(source_reviews["questions"]) != len(question_ids)):
            raise ValueError(f"Работа {task_id}: нет вопросов или повторяются их ID.")
        for question in sorted(row["questions"], key=lambda item: item["order"]):
            question_id = question["question_id"]
            review = indexed[task_id][question_id]
            score = review.get("score")
            if type(score) not in (int, float) or not math.isfinite(score) or score < 0:
                raise ValueError(f"Работа {task_id}, вопрос {question['order']}: нужен конечный балл ≥ 0.")
            results.append({"questionId": question_id, "score": score})
            if review.get("comment", "").strip():
                comments.append(f"Вопрос {question['order']}: {review['comment'].strip()}")
        comment = source_reviews.get("summary_comment", "\n\n".join(comments))
        if not isinstance(comment, str):
            raise ValueError(f"Работа {task_id}: summary_comment должен быть строкой.")
        prepared.append(Review(task_id, row["student"], row["assignment_name"], results, comment.strip()))
    return prepared


def verify_target(review: Review, task: dict) -> None:
    exercise = task["exercise"]
    live_student = task["student"]
    student_id = review.student.get("id")
    if (task["id"] != review.task_id
            or normalized(name_of(task)) != normalized(review.student["name"])
            or (student_id is not None and str(live_student.get("id")) != str(student_id))
            or exercise["name"] != review.assignment):
        raise ValueError(f"Работа {review.task_id}: данные LMS расходятся с исходной выгрузкой.")
    order = sorted(exercise["questionOrders"], key=lambda item: item["order"])
    if [q["questionId"] for q in order] != [q["questionId"] for q in review.results]:
        raise ValueError(f"Работа {review.task_id}: состав или порядок вопросов изменился.")
    answered = (task.get("solution") or {}).get("answers") or []
    questions = [answer["question"] for answer in answered]
    questions += exercise.get("questions") or []
    maxima = {q["id"]: q["score"] for q in questions if isinstance(q.get("score"), (int, float))}
    max_total = exercise.get("maxScore")
    if (any(q["questionId"] in maxima and q["score"] > maxima[q["questionId"]]
            for q in review.results)
            or (max_total is not None and sum(q["score"] for q in review.results) > max_total)):
        raise ValueError(f"Работа {review.task_id}: оценка превышает максимум LMS.")


def has_scores(review: Review, task: dict) -> bool:
    saved = {q["questionId"]: q["score"] for q in task.get("scores") or []}
    return task.get("score") is not None and all(
        saved.get(result["questionId"]) == result["score"] for result in review.results
    )


def has_comment(review: Review, comments: list[dict]) -> bool:
    expected = " ".join(review.comment.split())
    for row in comments:
        if row.get("deletedAt"):
            continue
        parser = HtmlText()
        parser.feed(row.get("content") or "")
        parser.close()
        if " ".join("".join(parser.parts).split()) == expected:
            return True
    return False


def confirm(check, error: str) -> None:
    for delay in (0, 0.5, 1, 2):
        if delay:
            time.sleep(delay)
        if check():
            return
    raise RuntimeError(error)


def publish(lms: LMS, review: Review, task: dict, comment_exists: bool) -> None:
    if not has_scores(review, task):
        lms.request("PUT", review.path + "/evaluate", {"results": review.results, "extraScore": None})
        confirm(lambda: has_scores(review, lms.request("GET", review.path)),
                "LMS не подтвердила баллы после записи.")
    if review.comment and not comment_exists:
        content = "".join(f"<p>{html.escape(line)}</p>" for line in review.comment.splitlines())
        lms.request("POST", review.comments_path, {"content": content, "attachments": []})
        confirm(lambda: has_comment(review, lms.request("GET", review.comments_path)),
                "LMS подтвердила баллы, но не подтвердила комментарий.")


def cmd_publish(args: argparse.Namespace) -> None:
    settings = load_settings(Path(args.config))
    source = Path(args.directory) if args.directory else settings.output_dir
    batch = prepare(load_json(source / "submissions.json"), load_json(source / "reviews.json"), args)
    lms = LMS(os.getenv(settings.cookie_env) or settings.cookie, settings.cookie_name)
    verified = []
    for review in batch:
        task = lms.request("GET", review.path)
        verify_target(review, task)
        comment_exists = bool(review.comment) and has_comment(
            review, lms.request("GET", review.comments_path)
        )
        verified.append((review, task, comment_exists))
        grade_state = "баллы уже совпадают" if has_scores(review, task) else "баллы к публикации"
        comment_state = ("без комментария" if not review.comment else
                         "комментарий уже есть" if comment_exists else "комментарий к публикации")
        scores = ", ".join(str(item["score"]) for item in review.results)
        print(f"{review.task_id} | {review.student['name']} | {review.assignment} | "
              f"{scores} | {grade_state}, {comment_state}", flush=True)

    if not args.apply:
        print(f"Сверено работ: {len(verified)}. Запросы записи не отправлены.")
        return
    failed = []
    for review, task, comment_exists in verified:
        try:
            publish(lms, review, task, comment_exists)
        except (RuntimeError, ValueError, KeyError) as error:
            failed.append(review.task_id)
            print(f"{review.task_id}: {error}", flush=True)
        else:
            print(f"{review.task_id}: результат подтверждён в LMS.", flush=True)
    print(f"Подтверждено работ: {len(verified) - len(failed)}/{len(verified)}.")
    if failed:
        raise SystemExit("Требуют повторной сверки: " + ", ".join(map(str, failed)))
