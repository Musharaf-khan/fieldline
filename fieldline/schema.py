"""Shared types. The JSON files the screen reads must match these exactly."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

CODES = (
    "Crack", "Corroded", "Break", "Device Displays Incorrect Message",
    "Display Difficult to Read", "Device Sensing Problem", "Failure to Read Input Signal",
    "Device Alarm System", "Contamination", "Physical Resistance/Sticking",
    "Display or Visual Feedback Problem", "Battery Problem", "Circuit Failure",
    "Failure to Calibrate", "Electrical /Electronic Property Problem", "No Display/Image",
    "Excess Flow or Over-Infusion", "False Alarm", "Deformation Due to Compressive Stress",
    "Premature Discharge of Battery", "Computer Software Problem",
    "Insufficient Flow or Under Infusion", "Communication or Transmission Problem",
    "Fluid/Blood Leak", "Other",
)
COMPONENTS = (
    "display", "keypad", "door_latch", "housing", "battery_power", "sensor", "alarm",
    "pump_mechanism", "tubing_set", "software", "circuit_board", "pole_clamp", "other",
)
OUTCOMES = ("death", "injury", "no_harm", "no_patient_involved", "not_stated")


def _one_of(allowed: tuple[str, ...]):
    def check(value: str) -> str:
        if value not in allowed:
            raise ValueError(f"{value!r} is not an allowed value")
        return value

    return AfterValidator(check)


Code = Annotated[str, _one_of(CODES)]
Component = Annotated[str, _one_of(COMPONENTS)]
Outcome = Annotated[str, _one_of(OUTCOMES)]


def utf16_slice(text: str, start: int, end: int) -> str:
    """Slice the way JavaScript does, so quote positions work in the browser."""
    return text.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le", errors="replace")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Quote(Strict):
    text: str = Field(min_length=1)
    start: int = Field(ge=0)
    end: int


class CodeFinding(Strict):
    code: Code
    quote: Quote | None


class Finding(Strict):
    value: str | None
    quote: Quote | None


class ComponentFinding(Finding):
    value: Component | None


class OutcomeFinding(Finding):
    value: Outcome


class Extraction(Strict):
    problem_codes: list[CodeFinding]
    component: ComponentFinding
    outcome: OutcomeFinding
    cause: Finding
    summary: str

    def quotes(self) -> list[Quote]:
        found = [*self.problem_codes, self.component, self.outcome, self.cause]
        return [f.quote for f in found if f.quote]


class ReportRow(Strict):
    id: str = Field(pattern=r"^\d+$")
    date_received: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    manufacturer: str
    brand: str
    event_type: str
    review_status: Literal["pending", "approved", "corrected"]
    problem_codes: list[Code]
    snippet: str


class Similar(Strict):
    id: str
    score: float


class ReportDetail(ReportRow):
    report_number: str
    narrative: str
    fda_problem_codes: list[str]
    extraction: Extraction | None
    extraction_error: str | None
    model: str
    similar: list[Similar]

    @model_validator(mode="after")
    def _consistent(self):
        if (self.extraction is None) != (self.extraction_error is not None):
            raise ValueError("exactly one of extraction and extraction_error must be set")
        for q in self.extraction.quotes() if self.extraction else []:
            if utf16_slice(self.narrative, q.start, q.end) != q.text:
                raise ValueError(f"quote {q.text!r} is not at its stated position")
        return self


class Meta(Strict):
    sample: bool
    snapshot_date: str
    report_count: int
    code_list: list[str]
    components: list[str]
    outcomes: list[str]


class Interval(Strict):
    value: float
    low: float
    high: float


class Scores(Strict):
    problem_codes: Interval | None
    component: Interval | None
    outcome: Interval | None
    cause_stated: Interval | None
    quote_exact: Interval | None
    valid_output: Interval | None


class SystemResult(Strict):
    id: str
    name: str
    kind: Literal["baseline", "small", "trained", "reference"]
    scores: Scores


class LabelCounts(Strict):
    """Who made the test labels. The Results page says this in words."""

    by_hand: int
    checked: int  # drafted by AI, then checked by a person
    ai_only: int


class Metrics(Strict):
    sample: bool
    golden_count: int
    labels: LabelCounts | None = None
    measured_at: str | None
    systems: list[SystemResult]


Status = Literal["shadowing", "promoted", "demoted"]


class Difference(Strict):
    value: float
    low: float


class StatusChange(Strict):
    at: str
    from_: Status = Field(alias="from")
    to: Status
    reason: str


class Check(Strict):
    name: str
    passed: bool | None  # None: not checked, which never counts as passed
    detail: str


class BoardTask(Strict):
    id: str
    name: str
    status: Status
    candidate: str
    reference: str
    golden_count: int
    difference: Difference | None
    required_low: float
    valid_rate: float | None
    checks: list[Check]
    history: list[StatusChange]


class Board(Strict):
    sample: bool
    labels: LabelCounts | None = None
    warning: str | None = None
    tasks: list[BoardTask]


class DrillRun(Strict):
    id: str
    name: str
    answers: int
    every: int | None  # one answer in this many is damaged
    fault_starts: int | None
    injected: int
    seen_by_alarm: int
    caught_by: Literal["alarm", "review"] | None
    caught_at: int | None
    bad_at_catch: int | None
    reason: str | None
    catch_chance: float | None  # how often one review would catch it, for faults the alarm can't see


class Drill(Strict):
    """Always simulated, so `sample` can't be false."""

    sample: Literal[True]
    task: str
    review_fails_at: int
    runs: list[DrillRun]


class Features(Strict):
    board: bool
    live: bool


class Live(Strict):
    kind: Literal["none", "api", "gradio"]
    url: str | None


class Config(Strict):
    mode: Literal["static", "local"]
    features: Features
    live: Live


class Changes(Strict):
    """Only fields the reviewer changed are set; null means "not stated"."""

    problem_codes: list[Code] = []
    component: Component | None = None
    outcome: Outcome = "not_stated"
    cause: str | None = Field(default=None, max_length=500)


class Correction(Strict):
    report_id: str = Field(pattern=r"^\d+$")
    action: Literal["approve", "correct"]
    changes: Changes
    note: str = Field(max_length=2000)

    @model_validator(mode="after")
    def _approve_changes_nothing(self):
        if self.action == "approve" and self.changes.model_fields_set:
            raise ValueError("an approval cannot include changes")
        return self
