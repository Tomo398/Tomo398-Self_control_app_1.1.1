import pytest

from data.db import (
    delete_task_stage,
    init_db,
    insert_a_task,
    insert_task_stage,
    list_task_stages,
    update_task_stage,
)


def _task(db_path):
    return insert_a_task(
        title="Webサイト公開",
        start_date="2026-08-01",
        deadline_date="2026-08-31",
        total_minutes=1200,
        task_scale_label="monthly",
        db_path=db_path,
    )


def test_task_stage_crud(tmp_path) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)

    stage_id = insert_task_stage(
        task_id,
        "要件整理",
        "2026-08-01",
        "2026-08-07",
        "関係者への確認を含む",
        "#10b981",
        db_path=db_path,
    )

    [stage] = list_task_stages(task_id, db_path=db_path)
    assert stage["id"] == stage_id
    assert stage["task_title"] == "Webサイト公開"
    assert stage["color"] == "#10B981"

    update_task_stage(
        stage_id,
        task_id,
        "設計",
        "2026-08-05",
        "2026-08-12",
        color="#3B82F6",
        db_path=db_path,
    )
    [updated] = list_task_stages(task_id, db_path=db_path)
    assert updated["title"] == "設計"
    assert updated["end_date"] == "2026-08-12"

    delete_task_stage(stage_id, db_path=db_path)
    assert list_task_stages(task_id, db_path=db_path) == []


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [("2026-07-31", "2026-08-07"), ("2026-08-20", "2026-09-01")],
)
def test_task_stage_must_stay_inside_parent_task(tmp_path, start_date, end_date) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)

    with pytest.raises(ValueError, match="inside the A task"):
        insert_task_stage(
            task_id,
            "範囲外工程",
            start_date,
            end_date,
            db_path=db_path,
        )


def test_deleting_parent_task_cascades_to_stages(tmp_path) -> None:
    from data.db import delete_a_task

    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    task_id = _task(db_path)
    insert_task_stage(
        task_id,
        "実装",
        "2026-08-10",
        "2026-08-20",
        db_path=db_path,
    )

    delete_a_task(task_id, db_path=db_path)

    assert list_task_stages(db_path=db_path) == []
