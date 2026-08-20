from datetime import date

from ui.gantt_view import period_bounds, task_color, task_scales_for_view, timeline_slots


def test_month_period_handles_leap_year() -> None:
    assert period_bounds("monthly", date(2028, 2, 10)) == (
        date(2028, 2, 1),
        date(2028, 2, 29),
    )
    assert timeline_slots("monthly", date(2028, 2, 10)) == []


def test_year_view_uses_twelve_month_slots() -> None:
    slots = timeline_slots("yearly", date(2026, 8, 20))
    assert len(slots) == 12
    assert slots[0] == (date(2026, 1, 1), date(2026, 1, 31), "1月")
    assert slots[-1] == (date(2026, 12, 1), date(2026, 12, 31), "12月")


def test_month_view_combines_weekly_and_monthly_tasks() -> None:
    assert task_scales_for_view("monthly") == {"weekly", "monthly"}
    assert task_scales_for_view("yearly") == {"yearly"}


def test_each_task_gets_a_stable_color_pair() -> None:
    assert task_color(1) != task_color(2)
    assert task_color(1) != task_color(1, child=True)
    assert task_color(1) == task_color(1)
