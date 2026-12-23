from .risk import HIGH, NO_TRAVEL, SEVERE

CRITERIA = (
    "Fewest No Travel miles",
    "Fewest Severe miles",
    "Fewest High miles",
    "Lowest average risk",
)


def miles_by_level(levels: list[int], miles: list[float]) -> list[float]:
    totals = [0.0] * 5
    for level, stretch in zip(levels, miles):
        totals[level] += stretch
    return [round(total, 2) for total in totals]


def average_risk(levels: list[int], miles: list[float]) -> float:
    weighted = sum(level * stretch for level, stretch in zip(levels, miles))
    return round(weighted / sum(miles), 2)


def sort_key(summary: dict) -> tuple:
    miles = summary["miles"]
    return (
        round(miles[NO_TRAVEL]),
        round(miles[SEVERE]),
        round(miles[HIGH]),
        round(summary["avg_risk"], 1),
        summary["duration_s"],
    )


def rank(summaries: list[dict]) -> list[dict]:
    return sorted(summaries, key=sort_key)


def recommendation(ranked: list[dict]) -> dict:
    return {"safe": ranked[0]["miles"][NO_TRAVEL] == 0, "reason": reason(ranked)}


def reason(ranked: list[dict]) -> str:
    if len(ranked) == 1:
        return "Only route available"
    for criterion, best, other in zip(CRITERIA, sort_key(ranked[0]), sort_key(ranked[1])):
        if best != other:
            return f"{criterion} ({best} vs {other})"
    return "Equal weather risk, shortest travel time"
