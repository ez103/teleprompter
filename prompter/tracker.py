"""Follow a speaker through a script by aligning recognised words with it."""

from difflib import SequenceMatcher
from functools import lru_cache

HEARD_WINDOW = 8  # recent words used to find the speaker
LOOK_BACK = 80  # script words searched behind the current position...
LOOK_AHEAD = 80  # ...and ahead of it

GAP = 1.0  # cost of a word skipped in the script or added by the speaker
DISTANCE_COST = 0.02  # breaks ties between repeated phrases in favour of the nearest
MIN_BACKTRACK = 3  # smaller backward moves are recogniser jitter, not a retake

_COMMON = frozenset(
    "a an and are as at be but by for from had has have he i if in is it its of on or our "
    "she so that the their they this to was we were will with you your".split()
)


@lru_cache(maxsize=50_000)
def similarity(heard: str, scripted: str) -> float:
    """Score a word pair: distinctive matches count most, mismatches count against."""
    if heard == scripted:
        return 1.0 if heard in _COMMON else 2.0
    if min(len(heard), len(scripted)) > 3 and SequenceMatcher(None, heard, scripted).ratio() >= 0.75:
        return 1.5
    return -1.0


def evidence_needed(distance: int) -> float:
    """The further the jump, the more matching speech it takes to believe it."""
    if distance < 0:
        return 5.0
    if distance <= 2:
        return 2.0
    return 4.0 if distance <= 8 else 6.0


class ScriptTracker:
    """Keeps `position`, the number of script words already spoken."""

    def __init__(self, words: list[str]):
        self.words = words
        self.jump(0)

    def jump(self, position: int) -> None:
        self.position = max(0, min(position, len(self.words)))
        self._settled: list[str] = []
        self._heard_total = 0
        self._heard_at_move = 0

    def hear(self, words: list[str], final: bool = False) -> int:
        """Update from the recogniser's hypothesis for the current utterance.

        Hypotheses are cumulative and may be revised until `final`.
        """
        heard = (self._settled + words)[-HEARD_WINDOW:]
        total = self._heard_total + len(words)
        if words:
            target = self._locate(heard)
            is_retake = total - self._heard_at_move >= MIN_BACKTRACK
            if target > self.position or (target <= self.position - MIN_BACKTRACK and is_retake):
                self.position = target
                self._heard_at_move = total
        if final:
            self._settled, self._heard_total = heard, total
        return self.position

    def _locate(self, heard: list[str]) -> int:
        """Smith-Waterman local alignment of `heard` against the script near `position`."""
        start = max(0, self.position - LOOK_BACK)
        window = self.words[start : self.position + LOOK_AHEAD]
        best_position, best_rank = self.position, 0.0
        previous = [0.0] * (len(window) + 1)
        for index, spoken in enumerate(heard):
            age = len(heard) - 1 - index
            row = [0.0]
            for column, scripted in enumerate(window, 1):
                match = previous[column - 1] + similarity(spoken, scripted)
                row.append(max(0.0, match, previous[column] - GAP, row[-1] - GAP))
                if match < row[-1] or match <= 0:
                    continue
                position = start + column
                distance = position - self.position
                score = match - age * GAP  # stale matches fade as speech moves on
                rank = score - abs(distance) * DISTANCE_COST
                if rank > best_rank and score >= evidence_needed(distance):
                    best_position, best_rank = position, rank
            previous = row
        return best_position
