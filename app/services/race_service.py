from datetime import date

MIN_WEEKS_BY_RACE_TYPE: dict[str, int] = {
    "5k": 4,
    "10k": 6,
    "half_marathon": 8,
    "marathon": 12,
}


def assess_race_preparation(
    race_date: date,
    race_type: str,
    today: date | None = None,
) -> tuple[int, float, bool, str]:
    """Calculate preparation window and whether it meets minimum guidelines.

    Returns (days_until_race, weeks_until_race, is_sufficient, assessment_note).
    """
    ref_date = today or date.today()
    days_until = (race_date - ref_date).days
    weeks_until = round(days_until / 7.0, 1)

    if days_until <= 0:
        return days_until, weeks_until, False, "Race date is in the past or today."

    min_weeks = MIN_WEEKS_BY_RACE_TYPE.get(race_type.lower(), 6)
    if weeks_until < min_weeks:
        return (
            days_until,
            weeks_until,
            False,
            f"Only {weeks_until} weeks available; {min_weeks}+ weeks recommended for {race_type}.",
        )

    return (
        days_until,
        weeks_until,
        True,
        f"{weeks_until} weeks available, which meets the {min_weeks}-week minimum for {race_type}.",
    )
