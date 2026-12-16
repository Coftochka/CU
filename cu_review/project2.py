"""Match the current LMS review queue with the local Project 2 archive."""
from __future__ import annotations

import argparse
import os
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from .cli import dump, load_json, load_settings, name_of, paged_list

ATTACHMENTS = Path("presets/Project2/project-part-2-attachments")


def cmd_project2_queue(args: argparse.Namespace) -> None:
    settings = load_settings(Path(args.config))
    filters = parse_qsl(urlsplit(settings.list_api_url).query, keep_blank_values=True)
    reviewers = {value for key, value in filters if key == "reviewer" and value}
    exercises = {value for key, value in filters if key == "exercise" and value}
    courses = {value for key, value in filters if key == "course" and value}
    if {value for key, value in filters if key == "state"} != {"review"}:
        raise ValueError("Нужна очередь со state=review.")
    if len(courses) != 1 or len(reviewers) != 1 or not exercises:
        raise ValueError("Уточни один курс, одного проверяющего и задания проекта 2.")

    manifest = load_json(ATTACHMENTS / "manifest.json")
    preset_courses = {str(value) for key, value in manifest["filters"] if key == "course"}
    preset_exercises = {str(value) for key, value in manifest["filters"] if key == "exercise"}
    if courses != preset_courses or not exercises <= preset_exercises:
        raise ValueError("Курс или задания очереди отсутствуют в локальном архиве проекта 2.")
    records = {str(row["task_id"]): row for row in manifest["submissions"]}
    folders: dict[str, list[Path]] = {}
    for folder in ATTACHMENTS.iterdir():
        if folder.is_dir() and " — " in folder.name:
            folders.setdefault(folder.name.rsplit(" — ", 1)[1], []).append(folder)

    cookie = os.getenv(settings.cookie_env)
    if not cookie and settings.cookie:
        cookie = f"{settings.cookie_name}={settings.cookie}"
    if not cookie:
        raise ValueError("Для чтения очереди нужна bff.cookie.")
    tasks = paged_list(settings.list_api_url, cookie, settings.cookie_name)
    task_ids = [str(task.get("id") or "") for task in tasks]
    if "" in task_ids or len(set(task_ids)) != len(task_ids):
        raise ValueError("Очередь содержит пустые или повторяющиеся task_id.")

    assignments = []
    for task_id, task in zip(task_ids, tasks):
        exercise = task.get("exercise") or {}
        reviewer = task.get("reviewer") or {}
        exercise_id = str(exercise.get("id") or task.get("exerciseId") or "")
        reviewer_id = str(reviewer.get("id") or task.get("reviewerId") or "")
        if exercise_id and exercise_id not in exercises:
            raise ValueError(f"Задание работы {task_id} не соответствует фильтру.")
        if (reviewer_id and reviewer_id not in reviewers
                or "reviewer" in task and task["reviewer"] is None and not reviewer_id):
            raise ValueError(f"Назначение работы {task_id} не соответствует фильтру.")

        candidates = folders.get(task_id, [])
        record = records.get(task_id)
        student = name_of(task)
        archive_status = "ok"
        if not candidates:
            archive_status = "missing_folder"
        elif len(candidates) != 1:
            archive_status = "ambiguous_folder"
        elif (record and exercise_id and str(record["exercise_id"]) != exercise_id
              or candidates[0].name.rsplit(" — ", 1)[0].split() != student.split()):
            archive_status = "identity_mismatch"
        assignments.append({
            "task_id": task_id, "student": student, "exercise_id": exercise_id,
            "exercise_name": exercise.get("name") or "", "reviewer_id": reviewer_id,
            "directory": candidates[0].as_posix() if archive_status == "ok" else None,
            "archive_status": archive_status,
        })

    output = settings.output_dir / "project2" / "queue.json"
    dump(output, {"filters": filters, "assignments": assignments})
    print(f"Работ в очереди: {len(assignments)}. Список: {output}")
    print("Сопоставление с архивом:", dict(Counter(row["archive_status"] for row in assignments)))
