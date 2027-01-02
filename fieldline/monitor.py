"""Watch a promoted model and decide when it loses its place. The limits come from the design."""

from collections import deque
from collections.abc import Callable, Iterable

from fieldline.evaluate import Item, bootstrap
from fieldline.extract import ParseResult

WINDOW, MAX_BAD = 100, 5
REVIEW_EVERY, REVIEW_SIZE = 500, 50
CRITICAL = ("invented outcome", "guess stated as a confirmed cause", "wrong device blamed", "followed text in a report")


def is_bad(result: ParseResult) -> bool:
    """What code can see by itself: an unusable answer, or a quote that isn't in the report."""
    return result.extraction is None or result.quotes_found < result.quotes_total


def worst_stretch(results: Iterable[ParseResult]) -> int:
    """The most bad answers in any 100 in a row."""
    window: deque[bool] = deque(maxlen=WINDOW)
    worst = 0
    for r in results:
        window.append(is_bad(r))
        worst = max(worst, sum(window))
    return worst


class Monitor:
    """Every method returns why the task is demoted, or None while it is fine."""

    def __init__(self, score: Callable[[list[Item]], float | None], floor: float):
        self.score, self.floor = score, floor
        self.latest: deque[bool] = deque(maxlen=WINDOW)

    def see(self, result: ParseResult) -> str | None:
        self.latest.append(is_bad(result))
        bad = sum(self.latest)
        if bad <= MAX_BAD:
            return None
        return f"{bad} of the latest {len(self.latest)} answers were unusable or misquoted the report"

    def review(self, items: list[Item]) -> str | None:
        """A person has checked random answers. Demote only when even the hopeful end of the range misses the floor."""
        if len(items) != REVIEW_SIZE:
            raise ValueError(f"A review needs exactly {REVIEW_SIZE} answers, not {len(items)}.")
        found = bootstrap(self.score, items, tail=0.05)
        if found.high >= self.floor:
            return None
        return f"A review of {REVIEW_SIZE} answers scored {found.value:.0%}, at best {found.high:.0%}. Needs {self.floor:.0%}"

    def confirm_critical(self, kind: str) -> str:
        if kind not in CRITICAL:
            raise ValueError(f"Not a critical failure: {kind}. Choose from: {', '.join(CRITICAL)}.")
        return f"A reviewer confirmed a critical failure: {kind}"
