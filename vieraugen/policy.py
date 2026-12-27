"""Decide how much human checking an approval needs."""


def required(risk, state):
    """An unclear reading counts as tired: the system does not guess."""
    if risk == "high":
        return "single" if state == "alert" else "second_person"
    return "single" if state == "alert" else "check_question"


TEXT = {
    "single": "One approval is enough",
    "check_question": "One approval, plus a short check question",
    "second_person": "A second person must also approve",
}
