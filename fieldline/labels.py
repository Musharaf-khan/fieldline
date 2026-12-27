"""Labels: storage, and the page where a person makes or checks them."""

import json
import os
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from fieldline.extract import CODE_HELP, COMPONENT_HELP
from fieldline.schema import CODES, COMPONENTS, Code, Component, Outcome, Strict

SETS = {"practice": "Practice", "test": "Test", "extra": "Extra test"}

OUTCOME_HELP = {
    "death": "A patient died during the event, even if the pump may not be the reason",
    "injury": "A patient was hurt, even if the pump may not be the reason",
    "no_harm": "A patient was or may have been involved, and the report says there was no harm",
    "no_patient_involved": "The report says no patient was involved, or it happened in testing or storage",
    "not_stated": "The report does not say. Harm that only could have happened does not count",
}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Draft(Strict):
    """An AI's suggested answer. It is never scored; a person must check and save it first."""

    report_id: str
    problem_codes: list[Code]
    component: Component | None
    outcome: Outcome
    cause_stated: bool
    note: str | None = None


class Label(Strict):
    report_id: str
    problem_codes: list[Code]
    component: Component | None
    outcome: Outcome
    cause_stated: bool
    source: Literal["hand", "checked", "ai"] = "hand"  # "checked": a person confirmed or fixed an AI draft
    skipped_reason: str | None = Field(default=None, min_length=1, max_length=300)
    labelled_at: str = Field(default_factory=now)

    @model_validator(mode="after")
    def _codes_once(self):
        if len(set(self.problem_codes)) != len(self.problem_codes):
            raise ValueError("a problem code is listed twice")
        return self


def load_labels(path: Path) -> dict[str, Label]:
    """Latest label per report. A line cut short by a crash is ignored; any other bad line is an error."""
    labels = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            data = json.loads(line)
        except ValueError:
            continue
        label = Label.model_validate(data)
        labels[label.report_id] = label
    return labels


def load_drafts(path: Path | None) -> dict[str, Draft]:
    if not path or not path.exists():
        return {}
    return {d.report_id: d for d in map(Draft.model_validate_json, path.read_text().splitlines())}


def answers(x: Label | Draft) -> tuple:
    return set(x.problem_codes), x.component, x.outcome, x.cause_stated


def append_line(path: Path, line: str) -> None:
    """Add one line and make sure it reaches the disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
        f.write(line.encode() + b"\n")
        f.flush()
        os.fsync(f.fileno())


def append_label(path: Path, label: Label) -> None:
    append_line(path, label.model_dump_json())


def label_to_form(label: Label | Draft) -> dict[str, list[str]]:
    if isinstance(label, Label) and label.skipped_reason:
        return {"skipped_reason": [label.skipped_reason]}
    return {
        "problem_codes": label.problem_codes or ["none"],
        "component": [label.component or "not_stated"],
        "outcome": [label.outcome],
        "cause": ["yes" if label.cause_stated else "no"],
    }


def form_to_label(form: dict[str, list[str]]) -> Label:
    """Turn a submitted form into a label, or raise ValueError with a message for the person."""
    report_id = form["report_id"][0]
    if form.get("action") == ["skip"]:
        reason = form.get("skipped_reason", [""])[0].strip()
        if not reason:
            raise ValueError("Write a short reason before skipping.")
        return Label(report_id=report_id, problem_codes=[], component=None, outcome="not_stated",
                     cause_stated=False, skipped_reason=reason)
    codes = form.get("problem_codes", [])
    if not codes:
        raise ValueError("Choose at least one problem, or “No device problem”.")
    if "none" in codes and len(codes) > 1:
        raise ValueError("“No device problem” can't be combined with other problems.")
    for field, message in (
        ("component", "Choose the component, or “Not stated”."),
        ("outcome", "Choose what happened to the patient."),
        ("cause", "Say whether the report gives a confirmed cause."),
    ):
        if not form.get(field):
            raise ValueError(message)
    component = form["component"][0]
    return Label(
        report_id=report_id,
        problem_codes=[c for c in codes if c != "none"],
        component=None if component == "not_stated" else component,
        outcome=form["outcome"][0],
        cause_stated=form["cause"][0] == "yes",
    )


STYLE = """
:root{color-scheme:light dark;--line:#8886;--soft:#8881;--accent:#0b57a4}
@media(prefers-color-scheme:dark){:root{--accent:#8ab8f0}}
*{box-sizing:border-box}body{font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1280px;padding:12px 20px 90px}
header{display:flex;gap:18px;align-items:baseline;flex-wrap:wrap}h1{font-size:18px;margin:0}
a{color:var(--accent)}nav a{margin-right:12px}nav a[aria-current]{font-weight:700;text-decoration:none}
.cols{display:grid;grid-template-columns:minmax(300px,5fr) 7fr;gap:24px;margin-top:12px}
.text{position:sticky;top:12px;align-self:start;max-height:calc(100vh - 110px);overflow:auto;border:1px solid var(--line);border-radius:4px;padding:14px;font-size:17px;line-height:1.6;white-space:pre-wrap;overflow-wrap:anywhere}
fieldset{border:1px solid var(--line);border-radius:4px;margin:0 0 12px;padding:8px 12px}legend{font-weight:700;padding:0 4px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:2px 12px}
label.o{display:flex;gap:7px;padding:3px 4px;border-radius:3px;align-items:baseline}label.o:has(:checked){background:var(--soft);outline:1px solid var(--accent)}
small{opacity:.75;display:block}kbd{font:12px ui-monospace,monospace;border:1px solid var(--line);border-radius:3px;padding:0 4px;min-width:1.6em;text-align:center}
.bar{position:fixed;inset:auto 0 0;background:Canvas;border-top:1px solid var(--line);padding:10px 20px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
button{font:inherit;padding:7px 14px;border-radius:4px;border:1px solid var(--line);cursor:pointer}button.go{background:#0b57a4;color:#fff;border-color:#0b57a4}
input[type=text]{font:inherit;padding:6px 8px;border:1px solid var(--line);border-radius:4px;width:220px}
.draft{border:1px solid var(--accent);border-radius:4px;padding:8px 12px;margin:10px 0}
.err{border:1px solid #c33;border-radius:4px;padding:8px 12px;margin:10px 0;font-weight:600}
@media(max-width:800px){.cols{grid-template-columns:1fr}.text{position:static;max-height:none}}
"""

SCRIPT = """
document.addEventListener('keydown',e=>{
  if(e.metaKey||e.ctrlKey||e.altKey||e.isComposing)return;
  if(e.target.type==='text'){if(e.key==='Enter'){e.preventDefault();document.getElementById('skip').click()}return}
  if(e.key==='Enter'){if(e.target.closest('a,button,summary'))return;e.preventDefault();document.getElementById('save').click();return}
  const key=(e.shiftKey&&/^[a-z]$/i.test(e.key)?'shift+':'')+e.key.toLowerCase();
  const box=document.querySelector('[data-key="'+CSS.escape(key)+'"]');
  if(box){e.preventDefault();box.click();box.focus({preventScroll:true})}
});
const boxes=[...document.querySelectorAll('[name=problem_codes]')];
boxes.forEach(b=>b.addEventListener('change',()=>{
  if(b.checked)boxes.forEach(o=>{if((b.value==='none')!==(o.value==='none'))o.checked=false})
}));
let sent=false;
document.querySelector('form')?.addEventListener('submit',e=>{if(sent)e.preventDefault();sent=true});
addEventListener('pageshow',()=>{sent=false});
"""


def _option(kind: str, name: str, value: str, key: str, title: str, help_text: str, form: dict) -> str:
    checked = " checked" if value in form.get(name, []) else ""
    shown = key.replace("shift+", "⇧").upper()
    note = f"<small>{escape(help_text)}</small>" if help_text else ""
    return (
        f'<label class="o"><input type="{kind}" name="{name}" value="{escape(value)}"{checked} data-key="{key}">'
        f"<kbd>{shown}</kbd><span>{escape(title)}{note}</span></label>"
    )


def _shell(group: str, progress: str, body: str) -> str:
    links = "".join(
        f'<a href="/label?set={k}"{" aria-current=page" if k == group else ""}>{v}</a>' for k, v in SETS.items()
    )
    return (
        '<!DOCTYPE html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Label reports</title><style>{STYLE}</style>"
        f"<header><h1>Label reports</h1><nav>{links}</nav><span>{escape(progress)}</span></header>{body}</html>"
    )


def done_page(group: str, total: int, previous: str | None) -> str:
    back = f'<p><a href="/label?set={group}&id={previous}">Change the last one</a></p>' if previous else ""
    return _shell(group, f"{total} of {total}", f"<h2>All {total} reports in this set are done.</h2>{back}")


def label_page(group: str, report_id: str, narrative: str, done: int, total: int,
               form: dict[str, list[str]], previous: str | None, error: str = "", draft: Draft | None = None) -> str:
    letters = "abcdefghijklmnopqrstuvwxyz"
    names = {"door_latch": "Door or latch", "battery_power": "Battery or power", "tubing_set": "Tubing set"}
    nice = lambda v: names.get(v, v.replace("_", " ").capitalize())  # noqa: E731
    codes = "".join(
        _option("checkbox", "problem_codes", c, k, c, CODE_HELP[c], form) for c, k in zip(CODES, letters)
    ) + _option("checkbox", "problem_codes", "none", "z", "No device problem", "nothing was wrong with the device", form)
    components = "".join(
        _option("radio", "component", c, f"shift+{k}", nice(c), COMPONENT_HELP.get(c, "the report names no part, or only says “pump” or “device”"), form)
        for c, k in zip((*COMPONENTS, "not_stated"), letters)
    )
    outcomes = "".join(
        _option("radio", "outcome", o, str(i), nice(o), text, form) for i, (o, text) in enumerate(OUTCOME_HELP.items(), 1)
    )
    causes = _option("radio", "cause", "yes", "6", "Yes", "the report gives a confirmed reason", form) + _option(
        "radio", "cause", "no", "7", "No", "missing, only suspected, or still being investigated", form)
    back = f'<a href="/label?set={group}&id={previous}">Previous</a>' if previous else ""
    alert = f'<p class="err" role="alert">{escape(error)}</p>' if error else ""
    if draft:
        note = f"<br><b>Look closely:</b> {escape(draft.note)}" if draft.note else ""
        alert += (f'<p class="draft">These answers were drafted by AI and can be wrong. Read the report first, '
                  f"then fix anything you disagree with.{note}</p>")
    reason = escape(form.get("skipped_reason", [""])[0])
    body = f"""{alert}
<form method="post" action="/label" autocomplete="off"><input type="hidden" name="report_id" value="{escape(report_id)}">
<input type="hidden" name="set" value="{group}">
<div class="cols"><section class="text" aria-label="Report text">{escape(narrative)}</section><div>
<p>Use only what the text says. Describe the main device. Ignore past events and problems the text says did not happen.</p>
<fieldset><legend>What was wrong? Choose all that apply</legend><div class="grid">{codes}</div></fieldset>
<fieldset><legend>Which part had the problem?</legend><div class="grid">{components}</div></fieldset>
<fieldset><legend>What happened to the patient?</legend>{outcomes}</fieldset>
<fieldset><legend>Is a confirmed cause given?</legend>{causes}</fieldset></div></div>
<div class="bar"><button class="go" id="save" name="action" value="save">Save and next</button><kbd>Enter</kbd>{back}
<input type="text" name="skipped_reason" value="{reason}" aria-label="Reason for skipping" placeholder="Why skip this one?" maxlength="300">
<button id="skip" name="action" value="skip">Skip</button></div></form><script>{SCRIPT}</script>"""
    return _shell(group, f"{done} of {total} done", body)
