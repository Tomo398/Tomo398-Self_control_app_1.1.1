from datetime import date, datetime
from types import SimpleNamespace

from ui.day_view import (
    DayView,
    _datetime_minute_key_before,
    _filter_items_overlapping_period,
    _has_date_passed,
    _normalize_b_event_reminder_minutes,
    _normalize_daily_gantt_reminder_minutes,
    _split_expired_tasks_for_results,
    _should_remind_missing_daily_gantt,
    _tasks_for_day,
    _tasks_past_target_period,
    _task_total_minutes_for_input,
    _task_progress_values,
    _tasks_at_least_25_percent_over_estimate,
    _tasks_at_least_25_percent_under_estimate,
    _tasks_within_25_percent_of_estimate,
    _unfinished_tasks,
)
from ui.progress_plot import build_progress_plot_points


def test_b_and_weekly_c_events_receive_minutes_before_reminders() -> None:
    view = SimpleNamespace(b_event_reminder_minutes=15)
    events = [
        {
            "id": 1,
            "source": "event",
            "type": "B",
            "title": "Meeting",
            "start_dt": "2026-08-22T10:00:00",
            "end_dt": "2026-08-22T11:00:00",
        },
        {
            "routine_id": 2,
            "source": "routine",
            "type": "C",
            "title": "Weekly lesson",
            "start_dt": "2026-08-22T18:00:00",
            "end_dt": "2026-08-22T19:00:00",
            "weekdays": "5",
        },
        {
            "routine_id": 3,
            "source": "routine",
            "type": "C",
            "title": "Everyday breakfast",
            "start_dt": "2026-08-22T07:00:00",
            "end_dt": "2026-08-22T08:00:00",
            "weekdays": "0,1,2,3,4,5,6",
        },
    ]

    targets = DayView._make_reminder_targets(view, events, [])

    assert [(target["start_minute"], target["message"]) for target in targets] == [
        ("2026-08-22T09:45", "B予定「Meeting」の開始15分前です。"),
        ("2026-08-22T17:45", "C予定「Weekly lesson」の開始15分前です。"),
    ]


def test_date_passed_only_when_current_date_is_later() -> None:
    assert _has_date_passed("2026-08-23", "2026-08-24")
    assert not _has_date_passed("2026-08-24", "2026-08-24")
    assert not _has_date_passed("2026-08-25", "2026-08-24")


def test_b_event_reminder_minute_key_can_cross_midnight() -> None:
    assert (
        _datetime_minute_key_before("2026-08-22T00:05:00", 10)
        == "2026-08-21T23:55"
    )


def test_b_event_reminder_minutes_falls_back_for_invalid_settings() -> None:
    assert _normalize_b_event_reminder_minutes("30") == 30
    assert _normalize_b_event_reminder_minutes("0") == 10
    assert _normalize_b_event_reminder_minutes("invalid") == 10


def test_daily_gantt_reminder_interval_and_exclusions() -> None:
    monday = datetime(2026, 8, 24, 9, 30)
    sunday = datetime(2026, 8, 23, 9, 30)
    assert _normalize_daily_gantt_reminder_minutes("45") == 45
    assert _normalize_daily_gantt_reminder_minutes("0") == 30
    assert _should_remind_missing_daily_gantt(
        monday, 30, has_daily_gantt=False, is_exception_day=False
    )
    assert not _should_remind_missing_daily_gantt(
        monday, 30, has_daily_gantt=True, is_exception_day=False
    )
    assert not _should_remind_missing_daily_gantt(
        monday, 30, has_daily_gantt=False, is_exception_day=True
    )
    assert not _should_remind_missing_daily_gantt(
        sunday, 30, has_daily_gantt=False, is_exception_day=False
    )


def test_progress_plot_builds_hoverable_task_points_and_stacks_nearby_values() -> None:
    points = build_progress_plot_points(
        [
            {
                "title": "Task A",
                "start_date": "2026-08-01",
                "deadline_date": "2026-08-10",
                "total_minutes": 100,
                "actual_minutes": 41,
            },
            {
                "title": "Task B",
                "start_date": "2026-08-11",
                "deadline_date": "2026-08-20",
                "total_minutes": 200,
                "actual_minutes": 98,
            },
            {
                "title": "No estimate",
                "total_minutes": 0,
                "actual_minutes": 30,
            },
        ]
    )

    assert [(point["title"], point["progress"], point["count"]) for point in points] == [
        ("Task A", 41.0, 1),
        ("Task B", 49.0, 2),
    ]
    assert points[0]["start_date"] == "2026-08-01"
    assert points[0]["deadline_date"] == "2026-08-10"


def test_results_plot_only_uses_tasks_past_their_target_period() -> None:
    tasks = [
        {"id": 1, "deadline_date": "2026-08-19"},
        {"id": 2, "deadline_date": "2026-08-20"},
        {"id": 3, "deadline_date": "2026-08-21"},
        {"id": 4, "deadline_date": "invalid"},
    ]

    assert _tasks_past_target_period(tasks, "2026-08-20") == [tasks[0]]


def test_display_period_filter_includes_overlapping_date_ranges() -> None:
    items = [
        {"id": 1, "start": "2026-08-01", "end": "2026-08-07"},
        {"id": 2, "start": "2026-08-10", "end": "2026-08-20"},
        {"id": 3, "start": "2026-08-16", "end": "2026-08-18"},
        {"id": 4, "start": "invalid", "end": "2026-08-12"},
    ]

    filtered = _filter_items_overlapping_period(
        items,
        date(2026, 8, 8),
        7,
        item_start_key="start",
        item_end_key="end",
    )

    assert [item["id"] for item in filtered] == [2]


def test_yearly_task_input_does_not_require_minutes() -> None:
    assert _task_total_minutes_for_input("yearly", "") == 0
    assert _task_total_minutes_for_input("monthly", "120") == 120


def test_exception_day_skips_allocation_but_keeps_manual_log_input() -> None:
    task = {
        "id": 1,
        "status": "active",
        "deadline_date": "2026-08-31",
        "remaining_minutes": 120,
    }

    allocation_tasks, loggable_tasks = _tasks_for_day(
        [task], "2026-08-20", is_exception_day=True
    )

    assert allocation_tasks == []
    assert loggable_tasks == [task]


def test_split_expired_tasks_moves_week_old_tasks_to_results() -> None:
    recent_task = {
        "id": 1,
        "title": "Recent expired",
        "deadline_date": "2026-04-14",
        "remaining_minutes": 30,
    }
    result_task = {
        "id": 2,
        "title": "Week old expired",
        "deadline_date": "2026-04-13",
        "remaining_minutes": 30,
    }

    recent_tasks, result_tasks = _split_expired_tasks_for_results(
        [recent_task, result_task],
        "2026-04-20",
    )

    assert recent_tasks == [recent_task]
    assert result_tasks == [result_task]


def test_task_progress_values_keeps_actual_minutes_above_total() -> None:
    progress = _task_progress_values(
        {
            "total_minutes": 50,
            "remaining_minutes": 0,
            "actual_minutes": 100,
        }
    )

    assert progress == (100, 50, 200.0, 100)


def test_active_task_remains_available_when_estimated_time_is_reached() -> None:
    task = {
        "status": "active",
        "remaining_minutes": 0,
    }

    assert _unfinished_tasks([task]) == [task]


def test_estimate_deviation_filters_use_inclusive_25_percent_threshold() -> None:
    tasks = [
        {"id": 1, "total_minutes": 100, "actual_minutes": 124},
        {"id": 2, "total_minutes": 100, "actual_minutes": 125},
        {"id": 3, "total_minutes": 100, "actual_minutes": 76},
        {"id": 4, "total_minutes": 100, "actual_minutes": 75},
    ]

    assert _tasks_at_least_25_percent_over_estimate(tasks) == [tasks[1]]
    assert _tasks_at_least_25_percent_under_estimate(tasks) == [tasks[3]]


def test_tasks_within_25_percent_of_estimate_includes_boundaries() -> None:
    tasks = [
        {"id": 1, "total_minutes": 100, "actual_minutes": 74},
        {"id": 2, "total_minutes": 100, "actual_minutes": 75},
        {"id": 3, "total_minutes": 100, "actual_minutes": 100},
        {"id": 4, "total_minutes": 100, "actual_minutes": 125},
        {"id": 5, "total_minutes": 100, "actual_minutes": 126},
    ]

    assert _tasks_within_25_percent_of_estimate(tasks) == tasks[1:4]
