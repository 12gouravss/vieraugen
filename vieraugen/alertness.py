"""How attentive is the reviewer? Estimated from behaviour, with room for another signal such as EEG."""
from dataclasses import dataclass
from statistics import median

BASELINE = 5
STEADY = "Steady pace, no warning signs"


@dataclass
class Reading:
    state: str          # alert, tired or unclear
    score: int
    reasons: list


def from_behaviour(events):
    """events: one reviewer's decisions, oldest first, with seconds, approved, test_missed, answer_wrong, at."""
    if len(events) < BASELINE:
        return Reading("unclear", 0, [f"Learning your normal pace ({len(events)} of {BASELINE} decisions)"])
    score, reasons = 100, []

    def minus(points, why):
        nonlocal score
        score -= points
        reasons.append(why)

    normal = max(median(e["seconds"] for e in events[:BASELINE]), 1)
    if len(events) >= BASELINE + 3:
        recent = [e["seconds"] for e in events[-5:] if e is not None][-min(5, len(events) - BASELINE):]
        if median(recent) < 0.45 * normal:
            minus(35, "Decisions are much faster than your normal pace")
        slow = sum(s > 2.5 * normal for s in recent)
        if slow:
            minus(min(30, 15 * slow), "Long pauses during recent decisions")
    streak = 0
    for e in reversed(events):
        if not e["approved"]:
            break
        streak += 1
    if streak >= 12:
        minus(20, f"{streak} approvals in a row")
    start = events[-1]["at"]
    for a, b in zip(reversed(events[:-1]), reversed(events)):
        if b["at"] - a["at"] > 600:      # a ten-minute break resets time on task
            break
        start = a["at"]
    if events[-1]["at"] - start > 45 * 60:
        minus(20, "More than 45 minutes without a break")
    if any(e["test_missed"] for e in events[-10:]):
        minus(45, "Approved a test case with a planted mistake")
    if any(e["answer_wrong"] for e in events[-5:]):
        minus(30, "Wrong answer to a check question")
    return Reading("alert" if score >= 60 else "tired", max(score, 0), reasons or [STEADY])


def combine(behaviour, other=None):
    """Join behaviour with a second signal given as (chance_of_being_tired, signal_quality), both 0 to 1.

    A poor signal is ignored. The more cautious reading wins, so a second signal can never relax the rules.
    """
    if other is None or other[1] < 0.6:
        return behaviour
    if other[0] >= 0.5:
        return Reading("tired", min(behaviour.score, round(100 * (1 - other[0]))),
                       [*(r for r in behaviour.reasons if r != STEADY), "The second signal indicates tiredness"])
    return behaviour
