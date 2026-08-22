from datetime import date

from ui.gantt_view import (
    allocation_overlaps_hour,
    period_bounds,
    stages_overlapping_range,
    task_color,
    task_scales_for_view,
    tasks_for_daily_gantt,
    timeline_slots,
    yearly_task_rows,
)


def test_month_period_handles_leap_year() -> None:
    assert period_bounds("monthly", date(2028, 2, 10)) == (
        date(2028, 2, 1),
        date(2028, 2, 29),
    )
    assert timeline_slots("monthly", date(2028, 2, 10)) == []


def test_day_period_and_target_task_scales() -> None:
    anchor = date(2026, 8, 22)
    assert period_bounds("daily", anchor) == (anchor, anchor)
    assert task_scales_for_view("daily") == {"weekly", "monthly", "other"}


def test_daily_allocation_overlaps_hour_axis() -> None:
    allocation = {"start_time": "09:30", "end_time": "11:15"}
    assert not allocation_overlaps_hour(allocation, 8)
    assert allocation_overlaps_hour(allocation, 9)
    assert allocation_overlaps_hour(allocation, 10)
    assert allocation_overlaps_hour(allocation, 11)
    assert not allocation_overlaps_hour(allocation, 12)


def test_daily_candidates_include_period_boundaries_and_over_estimate_tasks() -> None:
    tasks = [
        {
            "id": 1,
            "task_scale_label": "weekly",
            "start_date": "2026-08-22",
            "deadline_date": "2026-08-24",
            "remaining_minutes": 0,
            "actual_minutes": 180,
            "total_minutes": 120,
        },
        {
            "id": 2,
            "task_scale_label": "monthly",
            "start_date": "2026-08-20",
            "deadline_date": "2026-08-22",
            "remaining_minutes": 60,
        },
        {
            "id": 3,
            "task_scale_label": "yearly",
            "start_date": "2026-01-01",
            "deadline_date": "2026-12-31",
        },
    ]

    assert tasks_for_daily_gantt(tasks, date(2026, 8, 22)) == tasks[:2]


def test_year_view_uses_twelve_month_slots() -> None:
    slots = timeline_slots("yearly", date(2026, 8, 20))
    assert len(slots) == 12
    assert slots[0] == (date(2026, 1, 1), date(2026, 1, 31), "1月")
    assert slots[-1] == (date(2026, 12, 1), date(2026, 12, 31), "12月")


def test_multi_year_task_expands_to_vertical_year_rows() -> None:
    task = {
        "id": 1,
        "start_date": "2025-10-01",
        "deadline_date": "2027-03-31",
    }
    unrelated = {
        "id": 2,
        "start_date": "2028-01-01",
        "deadline_date": "2028-12-31",
    }

    assert yearly_task_rows([task, unrelated], 2026) == [
        (task, 2025),
        (task, 2026),
        (task, 2027),
    ]


def test_month_view_combines_weekly_and_monthly_tasks() -> None:
    assert task_scales_for_view("monthly") == {"weekly", "monthly"}
    assert task_scales_for_view("yearly") == {"yearly"}


def test_each_task_gets_a_stable_color_pair() -> None:
    assert task_color(1) != task_color(2)
    assert task_color(1) != task_color(1, child=True)
    assert task_color(1) == task_color(1)


def test_stages_are_written_into_the_overlapping_task_bar_segment() -> None:
    stages = [
        {"id": 1, "start_date": "2026-08-01", "end_date": "2026-08-10"},
        {"id": 2, "start_date": "2026-08-11", "end_date": "2026-08-20"},
        {"id": 3, "start_date": "invalid", "end_date": "2026-08-20"},
    ]

    assert stages_overlapping_range(
        stages, date(2026, 8, 10), date(2026, 8, 11)
    ) == stages[:2]
