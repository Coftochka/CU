"use strict";
const report = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);
const read = $("reading"), answer = $("original"), library = $("library");
const small = matchMedia("(max-width: 860px)");
const svg = "http://www.w3.org/2000/svg";
function icon(id) {
  const shape = document.createElementNS(svg, "svg");
  const use = document.createElementNS(svg, "use");
  use.setAttribute("href", "#i-" + id);
  shape.setAttribute("aria-hidden", "true");
  shape.classList.add("icon");
  shape.append(use);
  return shape;
}
function el(tag, cls, ...children) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children);
  return node;
}
const span = (cls, ...children) => el("span", cls, ...children);
function button(cls, label, action, ...children) {
  const b = el("button", cls, ...children);
  b.setAttribute("aria-label", label);
  b.onclick = action;
  return b;
}
const fraction = c => c.score + "/1";
const num = n => String(n).padStart(2, "0");
const status = p => p.review ? "Сверить" : p.counted ? "Раскрыто" : "Пропуск";
const group = c => ["S", "P", "K"][c.id - 1];
const ask = () => span("flag", icon("ask"), "Сверить");
const grades = report.criteria.map(c => {
  const line = button("grade" + (c.score ? "" : " zero"),
    c.id + ". " + c.title + ", " + fraction(c) + (c.review ? ", сверить" : ""),
    () => select(c.id), span("ordinal", num(c.id)), span("short", c.short));
  if (c.review) line.append(icon("ask"));
  line.append(span("fraction", fraction(c)));
  line.title = line.getAttribute("aria-label");
  $("grades").append(line);
  return line;
});
$("score").textContent = report.total;
$("name").parentElement.after(el("div", "mobileTotal",
  el("strong", "", report.total + "/10"), "Предварительно"));
$("name").textContent = report.name;
$("context").textContent = report.context || "";
$("revision").textContent = report.revision || "";
if (report.criteria.some(c => c.review)) $("flag").append(ask());
document.title = report.name + " · Проект 2 · Предварительно";
$("prev").append(icon("left"));
$("next").append(icon("right"));
$("dismiss").append(icon("close"));
document.querySelectorAll(".rules-open").forEach(b => {
  b.prepend(icon("book"));
  b.onclick = () => openBook(false);
});
if (report.links?.some(link => link.url)) {
  for (const id of ["materials", "smallFiles"]) {
    $(id).hidden = false;
    $(id).prepend(icon("link"));
    $(id).onclick = () => openBook(true);
  }
}

function ruleBody(c, full) {
  const area = el("div", "rules");
  c.rules.forEach((rule, i) => {
    const p = el("p", rule.kind);
    if (rule.label) p.append(el("strong", "", rule.label), " ");
    p.append(rule.text);
    area.append(p);
    if (full && i === 0 && c.points) {
      const list = el("ol", "");
      for (const point of c.points) list.append(el("li", "", point.text));
      area.append(list);
    }
  });
  return area;
}
function openBook(files) {
  const body = $("bookBody");
  $("dialogTitle").textContent = files ? "Материалы" : "Все правила";
  body.replaceChildren();
  if (files) {
    for (const link of report.links) {
      if (!link.url) {
        body.append(el("p", "muted", link.label + " · ссылка не указана"));
        continue;
      }
      const a = el("a", "external", link.label, icon("link"));
      a.href = link.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      body.append(a, el("p", "domain", new URL(link.url).host));
    }
  } else {
    const index = el("nav", "index");
    index.setAttribute("aria-label", "Перейти к правилу");
    body.append(index);
    for (const c of report.criteria) {
      const heading = el("h3", "", c.id + ". " + c.title);
      heading.tabIndex = -1;
      const link = button("", c.title, () => {
        heading.focus({preventScroll:true});
        heading.scrollIntoView({block:"start"});
      }, String(c.id));
      link.title = c.title;
      index.append(link);
      body.append(el("section", "chapter", heading, ruleBody(c, true)));
    }
  }
  library.showModal();
  body.scrollTop = 0;
}
$("dismiss").onclick = () => library.close();

let current, refs, active, undo, sourceMode = false;
const saved = new Map();
const kindLabel = {
  exact: "Цитата", question: "Сверить", nearby: "Ближайший фрагмент", context: "К ячейке"
};
function addRef(ref, id, point, sender) {
  const kind = point ? point.review ? "question" : point.counted ? "exact" : "nearby" : ref.kind;
  refs.set(id, {id, ref, point, kind, sender});
  sender.dataset.ref = id;
  sender.onclick = () => follow(id, true, sender);
}
function checklist(c) {
  const count = c.points.filter(p => p.counted).length;
  const section = el("section", "checklist",
    el("div", "sectionTitle", el("h3", "", "Обязательные пункты"),
       span("count", count + " из " + c.points.length + (c.minimum ? " · нужно " + c.minimum : ""))));
  c.points.forEach((p, index) => {
    const id = p.id || (group(c) + (index + 1));
    const tone = p.review ? "warn" : p.counted ? "yes" : "miss";
    const tag = span("tag", status(p));
    if (p.review) tag.append(span("decision", p.counted ? "Пока зачтено" : "Пока не зачтено"));
    const row = el(p.ref ? "button" : "div", "point " + tone,
      span("pointId", id), span("pointText", p.text), tag);
    if (p.ref) {
      tag.append(span("addr", p.ref.cell, icon("right")));
      row.setAttribute("aria-label", [id, p.text, status(p), p.counted ? "зачтено" : "не зачтено",
        "К ответу", p.ref.cell].join(". "));
      addRef(p.ref, id, p, row);
    }
    section.append(row);
    if (p.reason) section.append(el("p", "reason", p.reason));
  });
  return section;
}
function analysisPane(c) {
  const meta = el("div", "assessment",
    span(c.score ? "yes" : "miss", fraction(c), "  ·  ", c.score ? "Зачтено" : "Снижение"));
  if (c.review) meta.append(ask());
  const title = el("h2", "", c.id + ". " + c.title);
  const note = el("div", "note", ...c.note.map(t => el("p", "", t)));
  const links = el("div", "links");
  (c.refs || []).forEach((ref, i) => {
    const label = kindLabel[ref.kind] + " " + ref.cell;
    const b = button("cellLink " + ref.kind, label, null,
      (ref.kind === "question" ? "Сверить " : "") + ref.cell, icon("right"));
    addRef(ref, "r" + i, null, b);
    links.append(b);
  });
  read.append(title, meta, note);
  if (c.points) {
    meta.append(links);
    read.append(checklist(c));
  } else read.append(links);
  const rules = el("section", "how", el("h3", "", "Как оцениваем"), ruleBody(c, false));
  read.append(rules);
}
function originalPane(c) {
  const lead = el("div", "paperTitle", icon("paper"), el("h2", "", "Ответ студента"),
    span("answerName", c.id + ". " + c.short));
  const top = el("div", "paperHead", lead);
  top.id = "paperHead";
  answer.append(top);
  if (c.subtitle) answer.append(el("h3", "subtitle", c.subtitle));
  for (const group of c.answers) {
    const sheet = el("div", "sheet");
    for (const field of group) {
      const cell = el("section", "field");
      cell.id = "cell-" + field.cell;
      const heading = el("h3", "", span("coordinate", field.cell), field.label);
      const body = el("p", "verbatim", field.text);
      if (!field.text) body.append(span("muted", "Ячейка пуста"));
      const pointers = el("div", "pointers");
      const related = [...refs.values()].filter(item => item.ref.cell === field.cell);
      const hasPoints = related.some(item => item.point);
      for (const item of related) {
        const label = item.point ? item.id : (related.filter(x => !x.point).length > 1
          ? "К разбору " + (Number(item.id.slice(1)) + 1) : "К разбору");
        const description = item.point ? status(item.point) + " · " + item.point.text : kindLabel[item.kind];
        const reverse = button("pointer " + item.kind, label + " · " + description + " " + field.cell,
          () => follow(item.id, false, reverse), label);
        reverse.title = description;
        item.reverse = reverse;
        item.body = body;
        item.field = field;
        pointers.append(reverse);
      }
      if (hasPoints && related.every(item => item.point)) pointers.prepend(span("muted", "К пунктам"));
      cell.append(heading, body, pointers);
      sheet.append(cell);
    }
    answer.append(sheet);
  }
}

function mode(toSource) {
  sourceMode = toSource;
  document.querySelector("main").classList.toggle("sourceMode", sourceMode);
  $("showReading").setAttribute("aria-pressed", String(!toSource));
  $("showSource").setAttribute("aria-pressed", String(toSource));
}
function center(pane, node) {
  const box = pane.getBoundingClientRect(), dest = node.getBoundingClientRect();
  const head = pane === answer ? $("paperHead").offsetHeight : ($("toSource")?.offsetHeight || 0);
  const gap = Math.max(12, (pane.clientHeight - head - dest.height) / 2);
  pane.scrollTop += dest.top - box.top - head - gap;
}
function clearMark() {
  if (active) {
    const {sender, body, field, reverse} = active;
    if (body.querySelector("mark")) body.textContent = field.text;
    for (const n of [sender, reverse, body.parentNode]) n.classList.remove("chosen");
  }
  $("relation")?.remove();
  $("toSource")?.remove();
  active = null;
}
function markRef(item, toSource) {
  clearMark();
  active = item;
  const {id, ref, point, kind, sender, reverse, body, field} = item;
  for (const n of [sender, reverse, body.parentNode]) n.classList.add("chosen");
  let target = body.parentNode;
  if (ref.quote) {
    const t = field.text;
    let pos = -1;
    for (let n = 0; n < (ref.occurrence || 1); n++) pos = t.indexOf(ref.quote, pos + 1);
    const mark = el("mark", kind, ref.quote);
    body.replaceChildren(t.slice(0, pos), mark, t.slice(pos + ref.quote.length));
    target = mark;
  }
  const nearest = kind === "nearby" || (point && !point.counted);
  const summary = nearest ? "Ближайший фрагмент · не доказывает совпадение"
    : kind === "question" ? "Вопрос для сверки" : ref.quote ? "Дословная цитата" : "Контекст";
  const prefix = kind === "question" ? "Сверить" : point ? status(point) : "";
  const back = button("return", "Вернуться к месту чтения", restore, icon("back"), "Вернуться");
  const info = el("div", "relation " + kind,
    el("div", "", el("strong", "", [prefix, point ? id : "", ref.cell].filter(Boolean).join(" · ")),
      span("caption", summary)), back);
  if (toSource) {
    info.id = "relation";
    $("paperHead").append(info);
  } else {
    info.id = "toSource";
    read.prepend(info);
  }
  $("live").textContent = (point ? id + ". " : "") + ref.cell + ". " + summary;
  return {target, back};
}
function snapshot() {
  return {id:current.id, left:read.scrollTop, right:answer.scrollTop, source:sourceMode,
          ref:active?.id, dir:undo?.toSource, origin:undo?.origin};
}
function remember() {
  const state = snapshot();
  saved.set(current.id, state);
  history.replaceState(state, "");
}
function follow(id, toSource, sender) {
  const item = refs.get(id);
  remember();
  const origin = {left:read.scrollTop, right:answer.scrollTop, source:sourceMode};
  undo = {origin, toSource, sender};
  mode(toSource);
  const {target, back} = markRef(item, toSource);
  // Keep the initiating pane at the teacher's current position.
  if (toSource) center(answer, target);
  else center(read, item.sender);
  back.focus({preventScroll:true});
  history.pushState(snapshot(), "", "#k" + current.id);
}
function restore() {
  if (!undo) return;
  const {origin, sender} = undo;
  clearMark();
  undo = null;
  mode(origin.source);
  read.scrollTop = origin.left;
  answer.scrollTop = origin.right;
  sender.focus({preventScroll:true});
  history.replaceState(snapshot(), "");
  $("live").textContent = "Возврат к месту чтения";
}
function draw(i, state = {}) {
  current = report.criteria[i-1];
  refs = new Map();
  active = undo = null;
  read.replaceChildren();
  answer.replaceChildren();
  analysisPane(current);
  originalPane(current);
  grades.forEach((g, index) => {
    if (index === i-1) g.setAttribute("aria-current", "true");
    else g.removeAttribute("aria-current");
  });
  grades[i-1].scrollIntoView({block:"nearest"});
  $("prev").disabled = i === 1;
  $("next").disabled = i === grades.length;
  $("counter").textContent = i + " из " + grades.length;
  $("live").textContent = current.title + ", " + fraction(current);
  mode(state.source || false);
  if (state.ref && refs.has(state.ref)) {
    const item = refs.get(state.ref);
    markRef(item, state.dir);
    undo = {origin:state.origin, toSource:state.dir,
            sender:state.dir ? item.sender : item.reverse};
  }
  read.scrollTop = state.left || 0;
  answer.scrollTop = state.right || 0;
}
function select(i) {
  if (i < 1 || i > grades.length) return;
  if (current.id === i) {
    if (small.matches) mode(false);
    read.focus({preventScroll:true});
    return;
  }
  remember();
  draw(i, saved.get(i));
  history.pushState(snapshot(), "", "#k" + i);
  if (document.activeElement === document.body) read.focus({preventScroll:true});
}
document.querySelector(".skip").onclick = event => {
  event.preventDefault();
  mode(false);
  read.focus({preventScroll:true});
};
$("prev").onclick = () => select(current.id - 1);
$("next").onclick = () => select(current.id + 1);
$("showReading").onclick = () => mode(false);
$("showSource").onclick = () => mode(true);
$("grades").onkeydown = event => {
  const n = grades.indexOf(event.target);
  const i = {ArrowDown:n+1, ArrowUp:n-1, ArrowLeft:n-1, ArrowRight:n+1,
             Home:0, End:grades.length-1}[event.key];
  if (i !== undefined && grades[i]) {
    event.preventDefault();
    grades[i].focus({preventScroll:true});
    select(i + 1);
  }
};
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !library.open && undo) restore();
});
const hashId = () => /^#k([1-9]|10)$/.test(location.hash) ? Number(location.hash.slice(2)) : 1;
history.scrollRestoration = "manual";
window.onpopstate = event => {
  saved.set(current.id, snapshot());
  const i = hashId();
  draw(i, event.state?.id === i ? event.state : saved.get(i));
  (sourceMode ? answer : read).focus({preventScroll:true});
};
draw(hashId());
history.replaceState(snapshot(), "", "#k" + current.id);
