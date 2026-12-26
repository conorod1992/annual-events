"""Cross-check recurrence on the 400-year Gregorian cycle."""

import calendar
from datetime import date, timedelta

from custom_components.annual_events.calculations import (
    LeapDayPolicy,
    next_occurrence,
    occurrence_date,
    occurrences_between,
)
from custom_components.annual_events.models import AnnualEvent


def expected(month, day, y, policy):
    if day <= calendar.monthrange(y, month)[1]:
        return date(y, month, day)
    return {
        "feb_28": date(y, 2, 28),
        "mar_1": date(y, 3, 1),
        "leap_only": None,
    }[policy.value]


def test_full_gregorian_cycle():
    dates_checked, next_checked, ranges_checked, concrete = 0, 0, 0, 0
    for month in range(1, 13):
        for day in range(1, calendar.monthrange(2000, month)[1] + 1):
            row = AnnualEvent.create({"name": "Annual", "month": month, "day": day})
            for policy in LeapDayPolicy:
                candidates = [expected(month, day, y, policy) for y in range(2000, 2409)]
                valid = [item for item in candidates if item is not None]
                expanded = occurrences_between([row], date(2000, 1, 1), date(2399, 12, 31), policy)
                assert [o.occurrence_date for o in expanded] == [d for d in valid if d.year < 2400]
                assert all(o.occurrence_number is None for o in expanded)
                ranges_checked += 1
                concrete += len(expanded)
                i = 0
                for y in range(2000, 2400):
                    result = candidates[y - 2000]
                    assert occurrence_date(row, y, policy) == result
                    dates_checked += 1
                    assert next_occurrence(row, date(y, 1, 1), policy).occurrence_date == valid[i]
                    next_checked += 1
                    if result is None:
                        continue
                    assert next_occurrence(row, result, policy).occurrence_date == result
                    tomorrow = result + timedelta(days=1)
                    assert next_occurrence(row, tomorrow, policy).occurrence_date == valid[i + 1]
                    next_checked += 2
                    i += 1
    assert (dates_checked, next_checked, ranges_checked, concrete) == (
        439200,
        1316994,
        1098,
        438897,
    )
