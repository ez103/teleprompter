import pytest

from prompter.tracker import ScriptTracker

SCRIPT = (
    "good morning everyone today i want to talk about why small teams ship better software "
    "most of our success came from one simple habit we wrote everything down before we built it "
    "writing forces clear thinking and clear thinking leads to better decisions"
).split()
SECOND = SCRIPT.index("most")
THIRD = SCRIPT.index("writing")


@pytest.fixture
def tracker():
    return ScriptTracker(SCRIPT)


def say(tracker, text):
    """Speak one utterance, growing word by word as a recogniser reports it."""
    words = text.split()
    positions = [tracker.hear(words[: i + 1]) for i in range(len(words))]
    tracker.hear(words, final=True)
    return positions


def test_follows_word_by_word(tracker):
    assert say(tracker, " ".join(SCRIPT)) == list(range(1, len(SCRIPT) + 1))


def test_tolerates_misheard_and_missing_words(tracker):
    say(tracker, "good mourning everyone today want to walk about why small seams ship better software")
    assert tracker.position == SECOND


def test_waits_during_ad_libs_then_resumes(tracker):
    say(tracker, " ".join(SCRIPT[:SECOND]))
    say(tracker, "oh and by the way it was a lovely day for my dog and the neighbours")
    assert tracker.position == SECOND
    say(tracker, "most of our success")
    assert tracker.position == SECOND + 4


def test_jumps_ahead_when_a_sentence_is_skipped(tracker):
    say(tracker, " ".join(SCRIPT[:SECOND]))
    say(tracker, "writing forces clear thinking")
    assert tracker.position == THIRD + 4


def test_goes_back_for_a_retake(tracker):
    say(tracker, " ".join(SCRIPT[:THIRD]))
    say(tracker, "most of our success came")
    assert tracker.position == SECOND + 5


def test_ignores_revised_hypotheses(tracker):
    tracker.hear(SCRIPT[:10])
    assert tracker.hear(SCRIPT[:6]) == 10


def test_a_common_word_alone_does_not_move_the_script(tracker):
    say(tracker, "to")
    assert tracker.position == 0


def test_jump_is_clamped_and_forgets_what_was_heard(tracker):
    say(tracker, " ".join(SCRIPT[:SECOND]))
    tracker.jump(999)
    assert tracker.position == len(SCRIPT)
    tracker.jump(0)
    say(tracker, "good morning")
    assert tracker.position == 2
