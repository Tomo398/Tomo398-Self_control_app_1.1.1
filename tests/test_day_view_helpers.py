from ui.day_view import (
    _split_expired_tasks_for_results,
    _tasks_for_day,
    _task_total_minutes_for_input,
    _task_progress_values,
    _tasks_at_least_25_percent_over_estimate,
    _tasks_at_least_25_percent_under_estimate,
    _tasks_within_25_percent_of_estimate,
    _unfinished_tasks,
)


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
