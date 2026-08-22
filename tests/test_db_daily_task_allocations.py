import pytest

from data.db import (
    delete_a_task,
    delete_daily_task_allocation,
    init_db,
    insert_a_task,
    insert_daily_task_allocation,
    insert_routine_event,
    list_daily_task_allocations,
    update_daily_task_allocation,
)


def _task(db_path, scale="weekly") -> int:
    return insert_a_task(
        title="日別に配置するタスク",
        start_date="2026-08-01",
        deadline_date="2026-08-31",
        total_minutes=600,
        task_scale_label=scale,
        db_path=db_path,
    )


def test_daily_task_allocation_crud_and_day_view_shape(tmp_path) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)

    allocation_id = insert_daily_task_allocation(
        task_id, "2026-08-22", "09:00", "10:30", "午前枠", db_path=db_path
    )
    [allocation] = list_daily_task_allocations("2026-08-22", db_path=db_path)
    assert allocation["id"] == allocation_id
    assert allocation["title"] == "日別に配置するタスク"
    assert allocation["start"] == "2026-08-22T09:00:00"
    assert allocation["end"] == "2026-08-22T10:30:00"
    assert allocation["minutes"] == 90

    update_daily_task_allocation(
        allocation_id, task_id, "2026-08-22", "13:00", "14:00", db_path=db_path
    )
    [updated] = list_daily_task_allocations("2026-08-22", db_path=db_path)
    assert updated["start_time"] == "13:00"

    delete_daily_task_allocation(allocation_id, db_path=db_path)
    assert list_daily_task_allocations("2026-08-22", db_path=db_path) == []


def test_daily_allocations_reject_overlap_and_yearly_tasks(tmp_path) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)
    insert_daily_task_allocation(
        task_id, "2026-08-22", "09:00", "10:00", db_path=db_path
    )

    with pytest.raises(ValueError, match="must not overlap"):
        insert_daily_task_allocation(
            task_id, "2026-08-22", "09:30", "11:00", db_path=db_path
        )

    yearly_id = _task(db_path, scale="yearly")
    with pytest.raises(ValueError, match="yearly"):
        insert_daily_task_allocation(
            yearly_id, "2026-08-22", "11:00", "12:00", db_path=db_path
        )


def test_deleting_task_cascades_to_daily_allocations(tmp_path) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)
    insert_daily_task_allocation(
        task_id, "2026-08-22", "09:00", "10:00", db_path=db_path
    )

    delete_a_task(task_id, db_path=db_path)

    assert list_daily_task_allocations("2026-08-22", db_path=db_path) == []


def test_daily_allocation_cannot_overlap_matching_fixed_time_c(tmp_path) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)
    insert_routine_event(
        "昼食",
        "fixed_time",
        start_time="12:00",
        end_time="13:00",
        weekdays="5",
        db_path=db_path,
    )

    with pytest.raises(ValueError, match="fixed-time C"):
        insert_daily_task_allocation(
            task_id, "2026-08-22", "12:30", "13:30", db_path=db_path
        )

    insert_daily_task_allocation(
        task_id, "2026-08-22", "13:00", "14:00", db_path=db_path
    )
