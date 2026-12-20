"""Build one offline teacher report from explicit, already reviewed Project 2 data."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit


ASSETS = Path(__file__).with_name("report_assets")
MAX_BYTES = 8 * 1024 * 1024
GROUPS = {1: ("S", 8), 2: ("P", 2), 3: ("K", 5)}


def new_report():
    """Snapshot the numbered criteria only. A rebuild never touches the current preset."""
    path = Path(__file__).resolve().parents[1] / "presets/Project2/p2_criteria.md"
    source = path.read_text(encoding="utf-8-sig")
    short = ("Список проблем", "Причинные", "Критичные", "Своя цель", "Анализ",
             "Слои", "Цель собеседника", "Своя точка 0", "Точка 0 собеседника", "Решения")
    criteria = []
    current = None
    for raw in source.splitlines():
        line = raw.strip()
        if not line:
            continue
        heading = re.fullmatch(r"### (\d+)\. (.+)", line)
        if heading:
            i = len(criteria) + 1
            require(i <= 10 and int(heading[1]) == i, path.name, "нарушен порядок заголовков")
            current = dict(id=i, title=heading[2], short=short[i-1], score=None, review=None,
                           note=[""], answers=[[]], refs=[], rules=[])
            if i <= 3:
                current["points"] = []
            criteria.append(current)
            continue
        if not current:
            continue
        if line.startswith("## "):
            break
        require(not line.startswith("#"), path.name, "неизвестный заголовок")
        rule = {"kind": "text", "text": line}
        numbered = re.fullmatch(r"(\d+)\. (.+)", line)
        bold = re.fullmatch(r"\*\*(.+?)\*\*(.*)", line)
        if numbered:
            points = current.get("points", [])
            if i <= 3 and len(points) < GROUPS[i][1]:
                n = len(points) + 1
                require(int(numbered[1]) == n and len(current["rules"]) == 1,
                        path.name, f"проверьте обязательные пункты №{i}")
                points.append(dict(id=GROUPS[i][0]+str(n), text=numbered[2],
                                   counted=None, review=None))
                continue
            rule.update(kind="item", label=numbered[1], text=numbered[2])
        elif bold:
            kind = {"1 балл.": "pass", "0 баллов.": "fail"}.get(bold[1], "text")
            rule.update(kind=kind, label=bold[1], text=bold[2].lstrip())
        current["rules"].append(rule)
    require(len(criteria) == 10, path.name, "ожидалось 10 критериев")
    for c in criteria:
        if c["id"] in GROUPS:
            require(len(c["points"]) == GROUPS[c["id"]][1], path.name, "изменился состав пунктов")
        for kind in ("pass", "fail"):
            require(sum(r["kind"] == kind for r in c["rules"]) == 1,
                    path.name, f"проверьте шкалу №{c['id']}")
    revision = hashlib.sha256(source.encode("utf-8")).hexdigest()[:12]
    return dict(version=1, name="", total=None, revision=f"Правила · {revision}",
                links=[], criteria=criteria)


def write_template(target):
    require(target.suffix.lower() == ".json", "заготовка", "нужно имя с расширением .json")
    raw = json.dumps(new_report(), ensure_ascii=False, indent=2)
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(raw + "\n")


def require(condition, where, message):
    if not condition:
        raise ValueError(f"{where} — {message}")


def fields(obj, where, required, optional=""):
    require(type(obj) is dict, where, "ожидается объект")
    for key in required.split():
        require(key in obj, where, f"пропущено поле {key}")
    require(set(obj) <= set((required + " " + optional).split()), where, "неизвестное поле")


def items(values, where, minimum=1, maximum=500):
    require(type(values) is list and minimum <= len(values) <= maximum,
            where, f"ожидается список длиной {minimum}…{maximum}")
    return enumerate(values, 1)


def text(value, where, *, empty=False):
    require(type(value) is str and (empty or value.strip()), where, "ожидается строка")
    controls = r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\u202a-\u202e\u2066-\u2069]"
    require(not re.search(controls, value), where, "недопустимый управляющий символ")
    return value


def bit(value, where):
    require(type(value) is bool, where, "ожидается true или false")


def validate_link(url, where):
    text(url, where)
    require(url.startswith("https://") and len(url) <= 2048
            and not re.search(r"""[\s\\<>"'@]""", url), where, "нужна безопасная ссылка HTTPS")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        valid = (
            parts.netloc.lower() == host
            and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)
            and not host.endswith((".local", ".localhost", ".internal"))
        )
    except ValueError:
        valid = False
    require(valid, where, "нужен домен HTTPS без логина и порта")


def check_ref(ref, cells, where, *, point=False):
    fields(ref, where, "cell" if point else "cell kind", "quote occurrence")
    cell = text(ref["cell"], where)
    require(cell in cells, where, "ячейки нет в ответе этого критерия")
    if not point:
        require(ref["kind"] in ("context", "exact", "question", "nearby"),
                where, "неизвестный вид ссылки")
    if "quote" not in ref:
        require("occurrence" not in ref and ref.get("kind") != "exact", where, "нужна цитата")
        return
    quote = text(ref["quote"], where + ".quote")
    source = cells[cell]
    occurrence = ref.get("occurrence", 1)
    require(type(occurrence) is int and 1 <= occurrence <= len(source),
            where, "нужен целый номер вхождения от 1")
    offset = -1
    for _ in range(occurrence):
        offset = source.find(quote, offset + 1)
        require(offset >= 0, where, "нет такого дословного вхождения в ячейке")
    require("occurrence" in ref or source.find(quote, offset + 1) == -1,
            where, "цитата повторяется, укажите occurrence от 1")


def check_criterion(c, i):
    path = f"criteria №{i}"
    fields(c, path, "id title short score review note rules answers",
           "refs subtitle" + (" points" if i in GROUPS else "") + (" minimum" if i == 1 else ""))
    require(type(c["id"]) is int and c["id"] == i, path, "нужен ID в порядке от 1 до 10")
    for key in ("title", "short", "subtitle"):
        if key in c:
            text(c[key], path + "." + key)
    require(type(c["score"]) is int and c["score"] in (0, 1), path, "балл должен быть 0 или 1")
    bit(c["review"], path + ".review")
    for j, paragraph in items(c["note"], path + ".note"):
        text(paragraph, f"{path}.note №{j}")
    kinds = []
    for j, rule in items(c["rules"], path + ".rules"):
        loc = f"{path}.rules №{j}"
        fields(rule, loc, "kind text", "label")
        require(rule["kind"] in ("text", "pass", "fail", "item"), loc, "неизвестный вид правила")
        if "label" in rule:
            text(rule["label"], loc + ".label")
        text(rule["text"], loc + ".text", empty="label" in rule and rule["kind"] == "text")
        kinds.append(rule["kind"])
    require("pass" in kinds and "fail" in kinds, path, "нужны условия для 1 и 0")
    cells = {}
    for g, group in items(c["answers"], path + ".answers"):
        for j, field in items(group, f"{path}.answers №{g}"):
            loc = f"{path}.answers №{g}.{j}"
            fields(field, loc, "cell label text")
            addr = text(field["cell"], loc)
            match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", addr)
            require(match and int(match[2]) <= 1048576
                    and (len(match[1]) < 3 or match[1] <= "XFD"),
                    loc, "нужен адрес ячейки A1")
            require(addr not in cells, loc, "повтор адреса в одном критерии")
            text(field["label"], loc + ".label")
            cells[addr] = text(field["text"], loc + ".text", empty=True)
    for j, ref in items(c.get("refs", []), path + ".refs", 0):
        check_ref(ref, cells, f"{path}.refs №{j}")
        require(ref["kind"] != "question" or c["review"], path, "сверка требует review=true")
    if "minimum" in c:
        require(type(c["minimum"]) is int and 1 <= c["minimum"] <= 8,
                path, "порог должен быть целым числом от 1 до 8")
    if i == 1 or "points" in c:
        group, count = GROUPS[i]
        for j, point in items(c.get("points"), path + ".points", count, count):
            loc = f"{path}.points №{j}"
            fields(point, loc, "text counted review", "id ref reason")
            require(point.get("id", group + str(j)) == group + str(j), loc, "нарушен порядок ID")
            text(point["text"], loc)
            bit(point["counted"], loc + ".counted")
            bit(point["review"], loc + ".review")
            require(not point["review"] or c["review"], loc,
                    "сверка требует review=true у критерия")
            if "ref" in point:
                check_ref(point["ref"], cells, loc + ".ref", point=True)
            if "reason" in point:
                text(point["reason"], loc + ".reason")
            if point["counted"]:
                require("quote" in point.get("ref", {}), loc, "для зачтённого пункта нужна цитата")
            else:
                require("ref" in point or "reason" in point, loc, "нужна ссылка или пояснение")


def validate(report):
    fields(report, "отчёт", "version name total criteria", "context revision links")
    require(type(report["version"]) is int and report["version"] == 1, "version", "нужна версия 1")
    for key in ("name", "context", "revision"):
        if key in report:
            text(report[key], key)
    for j, link in items(report.get("links", []), "links", 0, 10):
        loc = f"links №{j}"
        fields(link, loc, "label", "url")
        text(link["label"], loc)
        if "url" in link:
            validate_link(link["url"], loc)
    for i, criterion in items(report["criteria"], "criteria", 10, 10):
        check_criterion(criterion, i)
    require(type(report["total"]) is int
            and report["total"] == sum(c["score"] for c in report["criteria"]),
            "total", "сумма не совпадает с переданными баллами")


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "JSON", "повтор ключа")
        obj[key] = value
    return obj


def digest(s):
    return base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode("ascii")


def render(report):
    validate(report)
    raw = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    # Keep the JSON inert under HTML parsing, even for closing tags or HTML comments.
    data = raw.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    css, js, html = [(ASSETS / file).read_text(encoding="utf-8")
                     for file in ("report.css", "report.js", "template.html")]
    return (html.replace("{{CSS_HASH}}", digest(css)).replace("{{JS_HASH}}", digest(js))
            .replace("{{CSS}}", css).replace("{{JS}}", js).replace("{{DATA}}", data))


def build(source, target, replace=False):
    require(target.suffix.lower() == ".html" and target.resolve() != source.resolve(),
            "выход", "нужен отдельный HTML-файл")
    require(not target.is_symlink(), "выход", "ссылка на файл не допускается")
    with source.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, "ввод", "файл больше 8 МиБ")
    report = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object)
    page = render(report)
    if replace:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            ready = Path(tmp.name)
            try:
                tmp.write(page.encode("utf-8"))
                tmp.close()
                ready.replace(target)
            finally:
                ready.unlink(missing_ok=True)
    else:
        with target.open("x", encoding="utf-8", newline="\n") as out:
            out.write(page)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Собрать отчёт преподавателя по Проекту 2")
    parser.add_argument("--init", action="store_true", help="создать новый JSON из p2_criteria.md")
    parser.add_argument("source", type=Path, help="входной JSON или имя заготовки")
    parser.add_argument("output", type=Path, nargs="?", help="новый автономный HTML")
    parser.add_argument("--replace", action="store_true", help="заменить HTML после проверки")
    args = parser.parse_args(argv)
    try:
        if args.init:
            if args.output or args.replace:
                parser.error("--init принимает только имя нового JSON")
            write_template(args.source)
            print("Заготовка создана. Заполните данные работы и результаты проверки.")
            return 0
        if not args.output:
            parser.error("укажите выходной HTML")
        build(args.source, args.output, args.replace)
    except FileExistsError:
        hint = "" if args.init else " или --replace"
        parser.error("файл уже существует, выберите другое имя" + hint)
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error))
    print("Отчёт собран. Откройте HTML в браузере.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
