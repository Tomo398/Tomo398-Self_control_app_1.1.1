from __future__ import annotations

import sqlite3
import re
from datetime import date, datetime, time
from pathlib import Path

from typing import Optional, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "app.db"
DEFAULT_SCHEMA_PATH = PROJECT_ROOT / "data" / "schema.sql"
A_TASK_STATUSES = {"active", "completed", "incomplete"}
A_TASK_SCALE_LABELS = {"weekly", "monthly", "yearly", "other"}


def connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(
    db_path: Path = DEFAULT_DB_PATH,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> None:
    if not schema_path.exists():
        raise FileNotFoundError(f"schema.sql not found: {schema_path}")

    conn = connect(db_path)
    try:
        _ensure_a_tasks_status_column(conn)
        _ensure_a_tasks_start_date_column(conn)
        _ensure_a_tasks_scale_label_column(conn)
        _ensure_a_task_time_memo_columns(conn)
        sql = schema_path.read_text(encoding="utf-8")
        conn.executescript(sql)
        _ensure_a_tasks_status_column(conn)
        _ensure_a_tasks_start_date_column(conn)
        _ensure_a_tasks_scale_label_column(conn)
        _ensure_a_task_time_memo_columns(conn)
        _ensure_daily_logs_allows_duplicates(conn)
        _ensure_a_task_candidates_table(conn)
        _ensure_schedule_exceptions_table(conn)
        _ensure_settings_table(conn)
        conn.commit()
    finally:
        conn.close()


def insert_a_task(
    title: str,
    deadline_date: str,   # "YYYY-MM-DD"
    total_minutes: int,
    db_path: Path = DEFAULT_DB_PATH,
    start_date: str | None = None,   # "YYYY-MM-DD"
    task_scale_label: str = "other",
    multi_stage_content: str = "",
    stage_count: int = 0,
    minutes_per_stage: int = 0,
    estimated_stage_minutes: int | None = None,
) -> int:
    if total_minutes < 0:
        raise ValueError("total_minutes must be >= 0")
    normalized_start_date, normalized_deadline_date = _normalize_a_task_date_range(
        start_date=start_date,
        deadline_date=deadline_date,
    )
    task_scale_label = _normalize_task_scale_label(task_scale_label)
    stage_count = int(stage_count)
    minutes_per_stage = int(minutes_per_stage)
    if stage_count < 0 or minutes_per_stage < 0:
        raise ValueError("stage time memo values must be >= 0")
    if estimated_stage_minutes is None:
        estimated_stage_minutes = stage_count * minutes_per_stage
    estimated_stage_minutes = int(estimated_stage_minutes)
    if estimated_stage_minutes < 0:
        raise ValueError("estimated_stage_minutes must be >= 0")

    conn = connect(db_path)
    try:
        _ensure_a_tasks_start_date_column(conn)
        _ensure_a_tasks_scale_label_column(conn)
        _ensure_a_task_time_memo_columns(conn)
        cur = conn.execute(
            """
            INSERT INTO a_tasks (
              title, start_date, deadline_date, total_minutes,
              remaining_minutes, task_scale_label, multi_stage_content,
              stage_count, minutes_per_stage, estimated_stage_minutes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                normalized_start_date,
                normalized_deadline_date,
                total_minutes,
                total_minutes,
                task_scale_label,
                multi_stage_content.strip(),
                stage_count,
                minutes_per_stage,
                estimated_stage_minutes,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_a_tasks(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    conn = connect(db_path)
    try:
        _ensure_a_tasks_status_column(conn)
        _ensure_a_tasks_start_date_column(conn)
        _ensure_a_tasks_scale_label_column(conn)
        _ensure_a_task_time_memo_columns(conn)
        rows = conn.execute(
            """
            SELECT
              id, title, start_date, deadline_date, total_minutes,
              remaining_minutes, task_scale_label, multi_stage_content,
              stage_count, minutes_per_stage, estimated_stage_minutes,
              status, created_at,
              (
                SELECT COALESCE(SUM(daily_logs.actual_minutes), 0)
                FROM daily_logs
                WHERE daily_logs.a_task_id = a_tasks.id
              ) AS actual_minutes
            FROM a_tasks
            WHERE status = 'active'
            ORDER BY deadline_date ASC, id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def insert_task_stage(
    a_task_id: int,
    title: str,
    start_date: str,
    end_date: str,
    note: str = "",
    color: str = "#3B82F6",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Add a broad work stage inside an A task's date range."""
    normalized_title, normalized_start, normalized_end, normalized_color = (
        _normalize_task_stage_values(title, start_date, end_date, color)
    )
    conn = connect(db_path)
    try:
        _validate_stage_task_range(conn, a_task_id, normalized_start, normalized_end)
        cur = conn.execute(
            """
            INSERT INTO task_stages (
              a_task_id, title, start_date, end_date, note, color
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (a_task_id, normalized_title, normalized_start, normalized_end,
             note.strip(), normalized_color),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_task_stages(
    a_task_id: int | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    conn = connect(db_path)
    try:
        params: tuple[int, ...] = ()
        where = ""
        if a_task_id is not None:
            where = "WHERE task_stages.a_task_id = ?"
            params = (a_task_id,)
        rows = conn.execute(
            f"""
            SELECT
              task_stages.id, task_stages.a_task_id, task_stages.title,
              task_stages.start_date, task_stages.end_date,
              task_stages.note, task_stages.color,
              a_tasks.title AS task_title
            FROM task_stages
            JOIN a_tasks ON a_tasks.id = task_stages.a_task_id
            {where}
            ORDER BY task_stages.start_date ASC, task_stages.id ASC
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def update_task_stage(
    stage_id: int,
    a_task_id: int,
    title: str,
    start_date: str,
    end_date: str,
    note: str = "",
    color: str = "#3B82F6",
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    normalized_title, normalized_start, normalized_end, normalized_color = (
        _normalize_task_stage_values(title, start_date, end_date, color)
    )
    conn = connect(db_path)
    try:
        _validate_stage_task_range(conn, a_task_id, normalized_start, normalized_end)
        cur = conn.execute(
            """
            UPDATE task_stages
            SET a_task_id = ?, title = ?, start_date = ?, end_date = ?,
                note = ?, color = ?
            WHERE id = ?
            """,
            (a_task_id, normalized_title, normalized_start, normalized_end,
             note.strip(), normalized_color, stage_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"task_stage_id not found: {stage_id}")
        conn.commit()
    finally:
        conn.close()


def delete_task_stage(stage_id: int, db_path: Path = DEFAULT_DB_PATH) -> None:
    conn = connect(db_path)
    try:
        cur = conn.execute("DELETE FROM task_stages WHERE id = ?", (stage_id,))
        if cur.rowcount == 0:
            raise ValueError(f"task_stage_id not found: {stage_id}")
        conn.commit()
    finally:
        conn.close()


def insert_daily_task_allocation(
    a_task_id: int,
    allocation_date: str,
    start_time: str,
    end_time: str,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    allocation_date, start_time, end_time = _normalize_daily_allocation_values(
        allocation_date, start_time, end_time
    )
    conn = connect(db_path)
    try:
        _validate_daily_allocation_task(conn, a_task_id, allocation_date)
        _validate_daily_allocation_fixed_c_overlap(
            conn, allocation_date, start_time, end_time
        )
        _validate_daily_allocation_overlap(
            conn, allocation_date, start_time, end_time
        )
        cur = conn.execute(
            """
            INSERT INTO daily_task_allocations (
              a_task_id, allocation_date, start_time, end_time, note
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (a_task_id, allocation_date, start_time, end_time, note.strip()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_daily_task_allocations(
    allocation_date: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    conn = connect(db_path)
    try:
        params: tuple[str, ...] = ()
        where = ""
        if allocation_date is not None:
            normalized_date = date.fromisoformat(allocation_date).isoformat()
            where = "WHERE allocations.allocation_date = ?"
            params = (normalized_date,)
        rows = conn.execute(
            f"""
            SELECT
              allocations.id, allocations.a_task_id,
              allocations.allocation_date, allocations.start_time,
              allocations.end_time, allocations.note,
              a_tasks.title, a_tasks.task_scale_label
            FROM daily_task_allocations AS allocations
            JOIN a_tasks ON a_tasks.id = allocations.a_task_id
            {where}
            ORDER BY allocations.allocation_date, allocations.start_time,
                     allocations.id
            """,
            params,
        ).fetchall()
        return [_daily_allocation_dict(dict(row)) for row in rows]
    finally:
        conn.close()


def update_daily_task_allocation(
    allocation_id: int,
    a_task_id: int,
    allocation_date: str,
    start_time: str,
    end_time: str,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    allocation_date, start_time, end_time = _normalize_daily_allocation_values(
        allocation_date, start_time, end_time
    )
    conn = connect(db_path)
    try:
        _validate_daily_allocation_task(conn, a_task_id, allocation_date)
        _validate_daily_allocation_fixed_c_overlap(
            conn, allocation_date, start_time, end_time
        )
        _validate_daily_allocation_overlap(
            conn, allocation_date, start_time, end_time,
            excluded_allocation_id=allocation_id,
        )
        cur = conn.execute(
            """
            UPDATE daily_task_allocations
            SET a_task_id = ?, allocation_date = ?, start_time = ?,
                end_time = ?, note = ?
            WHERE id = ?
            """,
            (
                a_task_id, allocation_date, start_time, end_time,
                note.strip(), allocation_id,
            ),
        )
        if cur.rowcount == 0:
            raise ValueError(f"daily_allocation_id not found: {allocation_id}")
        conn.commit()
    finally:
        conn.close()


def delete_daily_task_allocation(
    allocation_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM daily_task_allocations WHERE id = ?", (allocation_id,)
        )
        if cur.rowcount == 0:
            raise ValueError(f"daily_allocation_id not found: {allocation_id}")
        conn.commit()
    finally:
        conn.close()


def list_completed_a_tasks(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    conn = connect(db_path)
    try:
        _ensure_a_tasks_status_column(conn)
        _ensure_a_tasks_start_date_column(conn)
        _ensure_a_tasks_scale_label_column(conn)
        _ensure_a_task_time_memo_columns(conn)
        rows = conn.execute(
            """
            SELECT
              id, title, start_date, deadline_date, total_minutes,
              remaining_minutes, task_scale_label, multi_stage_content,
              stage_count, minutes_per_stage, estimated_stage_minutes,
              status, created_at,
              (
                SELECT COALESCE(SUM(daily_logs.actual_minutes), 0)
                FROM daily_logs
                WHERE daily_logs.a_task_id = a_tasks.id
              ) AS actual_minutes
            FROM a_tasks
            WHERE status = 'completed'
            ORDER BY deadline_date DESC, id DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_expired_active_a_tasks(
    target_date: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    date.fromisoformat(target_date)

    conn = connect(db_path)
    try:
        _ensure_a_tasks_status_column(conn)
        _ensure_a_tasks_start_date_column(conn)
        _ensure_a_tasks_scale_label_column(conn)
        _ensure_a_task_time_memo_columns(conn)
        rows = conn.execute(
            """
            SELECT
              id, title, start_date, deadline_date, total_minutes,
              remaining_minutes, task_scale_label, multi_stage_content,
              stage_count, minutes_per_stage, estimated_stage_minutes,
              status, created_at,
              (
                SELECT COALESCE(SUM(daily_logs.actual_minutes), 0)
                FROM daily_logs
                WHERE daily_logs.a_task_id = a_tasks.id
              ) AS actual_minutes
            FROM a_tasks
            WHERE status = 'active'
              AND deadline_date < ?
            ORDER BY deadline_date ASC, id ASC
            """,
            (target_date,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def upsert_daily_log(
    log_date: str,      # "YYYY-MM-DD"
    a_task_id: int,
    actual_minutes: int,
    reflection: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    if actual_minutes < 0:
        raise ValueError("actual_minutes must be >= 0")

    conn = connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO daily_logs (log_date, a_task_id, actual_minutes, reflection)
            VALUES (?, ?, ?, ?)
            """,
            (log_date, a_task_id, actual_minutes, reflection),
        )
        conn.commit()
    finally:
        conn.close()


def recompute_remaining_minutes(
    a_task_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """
    daily_logs の合計から remaining_minutes を更新して返す
    remaining = max(total - sum(actual), 0)
    """
    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT total_minutes, status FROM a_tasks WHERE id = ?",
            (a_task_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"a_task_id not found: {a_task_id}")

        total = int(row["total_minutes"])

        sum_row = conn.execute(
            "SELECT COALESCE(SUM(actual_minutes), 0) AS s FROM daily_logs WHERE a_task_id = ?",
            (a_task_id,),
        ).fetchone()
        done = int(sum_row["s"])
        remaining = max(total - done, 0)

        status = _status_after_remaining_update(str(row["status"]), remaining)
        conn.execute(
            "UPDATE a_tasks SET remaining_minutes = ?, status = ? WHERE id = ?",
            (remaining, status, a_task_id),
        )
        conn.commit()
        return remaining
    finally:
        conn.close()


def update_a_task_total_minutes(
    a_task_id: int,
    new_total_minutes: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    if new_total_minutes <= 0:
        raise ValueError("new_total_minutes must be >= 1")

    conn = connect(db_path)
    try:
        _ensure_a_tasks_status_column(conn)
        row = conn.execute(
            "SELECT id, status FROM a_tasks WHERE id = ?",
            (a_task_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"a_task_id not found: {a_task_id}")

        sum_row = conn.execute(
            "SELECT COALESCE(SUM(actual_minutes), 0) AS s FROM daily_logs WHERE a_task_id = ?",
            (a_task_id,),
        ).fetchone()
        done = int(sum_row["s"])
        remaining = max(int(new_total_minutes) - done, 0)

        status = _status_after_remaining_update(str(row["status"]), remaining)
        conn.execute(
            """
            UPDATE a_tasks
            SET total_minutes = ?, remaining_minutes = ?, status = ?
            WHERE id = ?
            """,
            (int(new_total_minutes), remaining, status, a_task_id),
        )
        conn.commit()
        return remaining
    finally:
        conn.close()


def update_a_task_deadline_date(
    a_task_id: int,
    new_deadline_date: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    update_a_task_dates(
        a_task_id=a_task_id,
        new_deadline_date=new_deadline_date,
        db_path=db_path,
    )


def update_a_task_dates(
    a_task_id: int,
    new_start_date: str | None = None,
    new_deadline_date: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    if new_start_date is None and new_deadline_date is None:
        raise ValueError("new_start_date or new_deadline_date is required")

    conn = connect(db_path)
    try:
        _ensure_a_tasks_start_date_column(conn)
        row = conn.execute(
            "SELECT id, start_date, deadline_date FROM a_tasks WHERE id = ?",
            (a_task_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"a_task_id not found: {a_task_id}")

        start_date = new_start_date if new_start_date is not None else str(row["start_date"])
        deadline_date = (
            new_deadline_date
            if new_deadline_date is not None
            else str(row["deadline_date"])
        )
        parsed_start = date.fromisoformat(start_date)
        parsed_deadline = date.fromisoformat(deadline_date)
        if parsed_start > parsed_deadline:
            raise ValueError("start_date must be on or before deadline_date")

        conn.execute(
            """
            UPDATE a_tasks
            SET start_date = ?, deadline_date = ?
            WHERE id = ?
            """,
            (parsed_start.isoformat(), parsed_deadline.isoformat(), a_task_id),
        )
        conn.commit()
    finally:
        conn.close()


def update_a_task_status(
    a_task_id: int,
    status: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    if status not in A_TASK_STATUSES:
        raise ValueError("status must be active, completed, or incomplete")

    conn = connect(db_path)
    try:
        _ensure_a_tasks_status_column(conn)
        cur = conn.execute(
            "UPDATE a_tasks SET status = ? WHERE id = ?",
            (status, a_task_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"a_task_id not found: {a_task_id}")
        conn.commit()
    finally:
        conn.close()


def update_a_task_scale_label(
    a_task_id: int,
    task_scale_label: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    task_scale_label = _normalize_task_scale_label(task_scale_label)

    conn = connect(db_path)
    try:
        _ensure_a_tasks_scale_label_column(conn)
        cur = conn.execute(
            "UPDATE a_tasks SET task_scale_label = ? WHERE id = ?",
            (task_scale_label, a_task_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"a_task_id not found: {a_task_id}")
        conn.commit()
    finally:
        conn.close()


def insert_a_task_candidate(
    title: str,
    memo: str = "",
    category: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    title = title.strip()
    if not title:
        raise ValueError("title is required")

    conn = connect(db_path)
    try:
        _ensure_a_task_candidates_table(conn)
        cur = conn.execute(
            """
            INSERT INTO a_task_candidates (title, memo, category)
            VALUES (?, ?, ?)
            """,
            (title, memo.strip(), category.strip()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_a_task_candidates(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    conn = connect(db_path)
    try:
        _ensure_a_task_candidates_table(conn)
        rows = conn.execute(
            """
            SELECT id, title, memo, category, is_converted, created_at
            FROM a_task_candidates
            ORDER BY is_converted ASC, created_at DESC, id DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def mark_a_task_candidate_converted(
    candidate_id: int,
    is_converted: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        _ensure_a_task_candidates_table(conn)
        cur = conn.execute(
            """
            UPDATE a_task_candidates
            SET is_converted = ?
            WHERE id = ?
            """,
            (1 if is_converted else 0, candidate_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"a_task_candidate_id not found: {candidate_id}")
        conn.commit()
    finally:
        conn.close()

def delete_a_task_candidate(
    candidate_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        _ensure_a_task_candidates_table(conn)
        cur = conn.execute(
            """
            DELETE FROM a_task_candidates
            WHERE id = ?
            """,
            (candidate_id,),
        )
        if cur.rowcount == 0:
            raise ValueError(f"a_task_candidate_id not found: {candidate_id}")
        conn.commit()
    finally:
        conn.close()

def get_setting(
    key: str,
    default: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> str | None:
    conn = connect(db_path)
    try:
        _ensure_settings_table(conn)
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return default
        return str(row["value"])
    finally:
        conn.close()


def set_setting(
    key: str,
    value: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        _ensure_settings_table(conn)
        conn.execute(
            """
            INSERT INTO settings (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET
              value = excluded.value
            """,
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()


def insert_schedule_exception(
    start_date: str,
    end_date: str,
    title: str = "",
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    normalized_start, normalized_end = _normalize_exception_date_range(
        start_date=start_date,
        end_date=end_date,
    )

    conn = connect(db_path)
    try:
        _ensure_schedule_exceptions_table(conn)
        cur = conn.execute(
            """
            INSERT INTO schedule_exceptions (title, start_date, end_date, note)
            VALUES (?, ?, ?, ?)
            """,
            (title.strip(), normalized_start, normalized_end, note.strip()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_schedule_exceptions(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    conn = connect(db_path)
    try:
        _ensure_schedule_exceptions_table(conn)
        rows = conn.execute(
            """
            SELECT id, title, start_date, end_date, note, created_at
            FROM schedule_exceptions
            ORDER BY start_date ASC, end_date ASC, id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_schedule_exceptions_for_date(
    target_date: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    target = date.fromisoformat(target_date).isoformat()

    conn = connect(db_path)
    try:
        _ensure_schedule_exceptions_table(conn)
        rows = conn.execute(
            """
            SELECT id, title, start_date, end_date, note, created_at
            FROM schedule_exceptions
            WHERE start_date <= ? AND end_date >= ?
            ORDER BY start_date ASC, end_date ASC, id ASC
            """,
            (target, target),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_schedule_exception(
    exception_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        _ensure_schedule_exceptions_table(conn)
        cur = conn.execute(
            "DELETE FROM schedule_exceptions WHERE id = ?",
            (exception_id,),
        )
        if cur.rowcount == 0:
            raise ValueError(f"schedule_exception_id not found: {exception_id}")
        conn.commit()
    finally:
        conn.close()


def get_daily_logs(
    a_task_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT log_date, a_task_id, actual_minutes, reflection, created_at
            FROM daily_logs
            WHERE a_task_id = ?
            ORDER BY log_date ASC
            """,
            (a_task_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def list_daily_logs_by_date(
    log_date: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    date.fromisoformat(log_date)

    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
              dl.id,
              dl.log_date,
              dl.a_task_id,
              at.title AS task_title,
              dl.actual_minutes,
              dl.reflection,
              dl.created_at
            FROM daily_logs dl
            JOIN a_tasks at
              ON at.id = dl.a_task_id
            WHERE dl.log_date = ?
            ORDER BY dl.created_at ASC, dl.id ASC
            """,
            (log_date,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def has_daily_log(
    log_date: str,
    a_task_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> bool:
    conn = connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT 1
            FROM daily_logs
            WHERE log_date = ? AND a_task_id = ?
            LIMIT 1
            """,
            (log_date, a_task_id),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def insert_routine_event(
    title: str,
    mode: str,
    start_time: str | None = None,       # "HH:MM", fixed_time用
    end_time: str | None = None,         # "HH:MM", fixed_time用
    duration_minutes: int | None = None, # duration_only用
    weekdays: str = "0,1,2,3,4,5,6",
    remind_start: int = 0,
    remind_end: int = 0,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    if not title:
        raise ValueError("title is required")
    if mode not in ("fixed_time", "duration_only"):
        raise ValueError("mode must be 'fixed_time' or 'duration_only'")

    weekdays = _normalize_weekdays(weekdays)
    normalized_start_time: str | None = None
    normalized_end_time: str | None = None
    normalized_duration: int | None = None

    if mode == "fixed_time":
        start = _parse_hhmm(start_time)
        end = _parse_hhmm(end_time)
        if start is None or end is None:
            raise ValueError("start_time and end_time are required for fixed_time")
        if start >= end:
            raise ValueError("start_time must be before end_time")

        normalized_start_time = _format_hhmm(start)
        normalized_end_time = _format_hhmm(end)

    if mode == "duration_only":
        if duration_minutes is None or int(duration_minutes) <= 0:
            raise ValueError("duration_minutes must be > 0 for duration_only")
        normalized_duration = int(duration_minutes)

    conn = connect(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO routine_events (
              title, mode, start_time, end_time, duration_minutes,
              weekdays, remind_start, remind_end, note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                mode,
                normalized_start_time,
                normalized_end_time,
                normalized_duration,
                weekdays,
                remind_start,
                remind_end,
                note,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_routine_events_for_date(
    target_date: str,     # "YYYY-MM-DD"
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    target = date.fromisoformat(target_date)
    target_weekday = target.weekday()

    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
              id, title, mode, start_time, end_time, duration_minutes,
              weekdays, remind_start, remind_end, note
            FROM routine_events
            ORDER BY id ASC
            """
        ).fetchall()
    finally:
        conn.close()

    routine_events: list[dict] = []
    for row in rows:
        routine = dict(row)
        if not _weekday_applies(str(routine["weekdays"]), target_weekday):
            continue

        if routine["mode"] == "fixed_time":
            routine_events.append(
                {
                    "type": "C",
                    "source": "routine",
                    "routine_id": int(routine["id"]),
                    "mode": "fixed_time",
                    "title": routine["title"],
                    "start_dt": f'{target_date}T{routine["start_time"]}:00',
                    "end_dt": f'{target_date}T{routine["end_time"]}:00',
                    "weekdays": routine["weekdays"],
                    "remind_start": routine["remind_start"],
                    "remind_end": routine["remind_end"],
                    "note": routine["note"],
                }
            )
            continue

        routine_events.append(
            {
                "type": "C",
                "source": "routine",
                "routine_id": int(routine["id"]),
                "mode": "duration_only",
                "title": routine["title"],
                "duration_minutes": int(routine["duration_minutes"]),
                "weekdays": routine["weekdays"],
                "note": routine["note"],
            }
        )

    return routine_events


def list_routine_event_rules(
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
              id, title, mode, start_time, end_time, duration_minutes,
              weekdays, remind_start, remind_end, note
            FROM routine_events
            ORDER BY id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_routine_event(
    routine_event_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        conn.execute(
            "DELETE FROM routine_events WHERE id = ?",
            (routine_event_id,),
        )
        conn.commit()
    finally:
        conn.close()


#追加
def insert_event(
    event_type: str,      # "B" or "C"
    title: str,
    start_dt: str,        # "YYYY-MM-DDTHH:MM:SS"
    end_dt: str,          # "YYYY-MM-DDTHH:MM:SS"
    remind_start: int = 0,
    remind_end: int = 0,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    if event_type not in ("B", "C"):
        raise ValueError("event_type must be 'B' or 'C'")

    if start_dt >= end_dt:
        raise ValueError("start_dt must be before end_dt")

    conn = connect(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO events (
              type, title, start_dt, end_dt, remind_start, remind_end, note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (event_type, title, start_dt, end_dt, remind_start, remind_end, note),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def _ensure_a_tasks_status_column(conn: sqlite3.Connection) -> None:
    table = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = 'a_tasks'
        """
    ).fetchone()
    if table is None:
        return

    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(a_tasks)").fetchall()
    }
    if "status" in columns:
        return

    conn.execute(
        "ALTER TABLE a_tasks ADD COLUMN status TEXT NOT NULL DEFAULT 'active'"
    )
    conn.commit()


def _ensure_a_tasks_start_date_column(conn: sqlite3.Connection) -> None:
    table = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = 'a_tasks'
        """
    ).fetchone()
    if table is None:
        return

    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(a_tasks)").fetchall()
    }
    if "start_date" not in columns:
        conn.execute(
            "ALTER TABLE a_tasks ADD COLUMN start_date TEXT NOT NULL DEFAULT ''"
        )

    if "created_at" in columns:
        conn.execute(
            """
            UPDATE a_tasks
            SET start_date = COALESCE(NULLIF(substr(created_at, 1, 10), ''), deadline_date)
            WHERE start_date = ''
            """
        )
    else:
        conn.execute(
            """
            UPDATE a_tasks
            SET start_date = deadline_date
            WHERE start_date = ''
            """
        )
    conn.commit()


def _ensure_a_tasks_scale_label_column(conn: sqlite3.Connection) -> None:
    table = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = 'a_tasks'
        """
    ).fetchone()
    if table is None:
        return

    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(a_tasks)").fetchall()
    }
    if "task_scale_label" not in columns:
        conn.execute(
            """
            ALTER TABLE a_tasks
            ADD COLUMN task_scale_label TEXT NOT NULL DEFAULT 'other'
            """
        )

    conn.execute(
        """
        UPDATE a_tasks
        SET task_scale_label = 'other'
        WHERE task_scale_label NOT IN ('weekly', 'monthly', 'yearly', 'other')
        """
    )
    conn.commit()


def _ensure_a_task_time_memo_columns(conn: sqlite3.Connection) -> None:
    table = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = 'a_tasks'
        """
    ).fetchone()
    if table is None:
        return

    columns = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(a_tasks)").fetchall()
    }
    definitions = {
        "multi_stage_content": "TEXT NOT NULL DEFAULT ''",
        "stage_count": "INTEGER NOT NULL DEFAULT 0",
        "minutes_per_stage": "INTEGER NOT NULL DEFAULT 0",
        "estimated_stage_minutes": "INTEGER NOT NULL DEFAULT 0",
    }
    for column, definition in definitions.items():
        if column not in columns:
            conn.execute(f"ALTER TABLE a_tasks ADD COLUMN {column} {definition}")
    conn.commit()


def _ensure_daily_logs_allows_duplicates(conn: sqlite3.Connection) -> None:
    table = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = 'daily_logs'
        """
    ).fetchone()
    if table is None:
        return

    indexes = conn.execute("PRAGMA index_list(daily_logs)").fetchall()
    has_unique_log_task_index = False

    for index in indexes:
        index_name = str(index["name"])
        is_unique = int(index["unique"]) == 1
        if not is_unique:
            continue

        columns = [
            str(row["name"])
            for row in conn.execute(f"PRAGMA index_info({index_name})").fetchall()
        ]
        if columns == ["log_date", "a_task_id"]:
            has_unique_log_task_index = True
            break

    if not has_unique_log_task_index:
        return

    conn.execute("ALTER TABLE daily_logs RENAME TO daily_logs_old")
    conn.execute(
        """
        CREATE TABLE daily_logs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          log_date TEXT NOT NULL,
          a_task_id INTEGER NOT NULL,
          actual_minutes INTEGER NOT NULL CHECK(actual_minutes >= 0),
          reflection TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          FOREIGN KEY(a_task_id) REFERENCES a_tasks(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        INSERT INTO daily_logs (
          id, log_date, a_task_id, actual_minutes, reflection, created_at
        )
        SELECT
          id, log_date, a_task_id, actual_minutes, reflection, created_at
        FROM daily_logs_old
        ORDER BY id ASC
        """
    )
    conn.execute("DROP TABLE daily_logs_old")
    conn.commit()

def _ensure_settings_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _ensure_a_task_candidates_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS a_task_candidates (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL,
          memo TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT '',
          is_converted INTEGER NOT NULL DEFAULT 0 CHECK(is_converted IN (0, 1)),
          created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_task_candidates_converted
        ON a_task_candidates(is_converted, created_at)
        """
    )
    conn.commit()


def _ensure_schedule_exceptions_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule_exceptions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL DEFAULT '',
          start_date TEXT NOT NULL,
          end_date TEXT NOT NULL,
          note TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL DEFAULT (datetime('now')),
          CHECK(start_date <= end_date)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_schedule_exceptions_range
        ON schedule_exceptions(start_date, end_date)
        """
    )
    conn.commit()


def _normalize_a_task_date_range(
    start_date: str | None,
    deadline_date: str,
) -> tuple[str, str]:
    deadline = date.fromisoformat(deadline_date)
    start = date.fromisoformat(start_date) if start_date else date.today()
    if start > deadline:
        raise ValueError("start_date must be on or before deadline_date")
    return start.isoformat(), deadline.isoformat()


def _normalize_exception_date_range(
    start_date: str,
    end_date: str,
) -> tuple[str, str]:
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    return start.isoformat(), end.isoformat()


def _normalize_task_stage_values(
    title: str,
    start_date: str,
    end_date: str,
    color: str,
) -> tuple[str, str, str, str]:
    normalized_title = title.strip()
    if not normalized_title:
        raise ValueError("title is required")
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    normalized_color = color.strip().upper()
    if re.fullmatch(r"#[0-9A-F]{6}", normalized_color) is None:
        raise ValueError("color must be #RRGGBB")
    return normalized_title, start.isoformat(), end.isoformat(), normalized_color


def _normalize_daily_allocation_values(
    allocation_date: str,
    start_time: str,
    end_time: str,
) -> tuple[str, str, str]:
    normalized_date = date.fromisoformat(allocation_date).isoformat()
    start = time.fromisoformat(start_time)
    end = time.fromisoformat(end_time)
    normalized_start = start.strftime("%H:%M")
    normalized_end = end.strftime("%H:%M")
    if normalized_start >= normalized_end:
        raise ValueError("start_time must be before end_time")
    return normalized_date, normalized_start, normalized_end


def _validate_daily_allocation_task(
    conn: sqlite3.Connection,
    a_task_id: int,
    allocation_date: str,
) -> None:
    task = conn.execute(
        """
        SELECT start_date, deadline_date, task_scale_label
        FROM a_tasks WHERE id = ?
        """,
        (a_task_id,),
    ).fetchone()
    if task is None:
        raise ValueError(f"a_task_id not found: {a_task_id}")
    if str(task["task_scale_label"]) == "yearly":
        raise ValueError("yearly tasks cannot use daily allocations")
    if not (str(task["start_date"]) <= allocation_date <= str(task["deadline_date"])):
        raise ValueError("allocation date must be inside the A task date range")


def _validate_daily_allocation_overlap(
    conn: sqlite3.Connection,
    allocation_date: str,
    start_time: str,
    end_time: str,
    *,
    excluded_allocation_id: int | None = None,
) -> None:
    params: list[object] = [allocation_date, end_time, start_time]
    excluded_sql = ""
    if excluded_allocation_id is not None:
        excluded_sql = "AND id != ?"
        params.append(excluded_allocation_id)
    overlap = conn.execute(
        f"""
        SELECT id FROM daily_task_allocations
        WHERE allocation_date = ?
          AND start_time < ?
          AND end_time > ?
          {excluded_sql}
        LIMIT 1
        """,
        tuple(params),
    ).fetchone()
    if overlap is not None:
        raise ValueError("daily allocation times must not overlap")


def _validate_daily_allocation_fixed_c_overlap(
    conn: sqlite3.Connection,
    allocation_date: str,
    start_time: str,
    end_time: str,
) -> None:
    target_weekday = date.fromisoformat(allocation_date).weekday()
    routines = conn.execute(
        """
        SELECT title, start_time, end_time, weekdays
        FROM routine_events
        WHERE mode = 'fixed_time'
        """
    ).fetchall()
    for routine in routines:
        if not _weekday_applies(str(routine["weekdays"]), target_weekday):
            continue
        if str(routine["start_time"]) < end_time and str(routine["end_time"]) > start_time:
            raise ValueError(
                f'daily allocation overlaps fixed-time C: {routine["title"]}'
            )


def _daily_allocation_dict(allocation: dict) -> dict:
    allocation_date = str(allocation["allocation_date"])
    start_time = str(allocation["start_time"])
    end_time = str(allocation["end_time"])
    start_value = datetime.fromisoformat(f"{allocation_date}T{start_time}:00")
    end_value = datetime.fromisoformat(f"{allocation_date}T{end_time}:00")
    return {
        **allocation,
        "start": start_value.isoformat(),
        "end": end_value.isoformat(),
        "minutes": int((end_value - start_value).total_seconds() // 60),
    }


def _validate_stage_task_range(
    conn: sqlite3.Connection,
    a_task_id: int,
    start_date: str,
    end_date: str,
) -> None:
    task = conn.execute(
        "SELECT start_date, deadline_date FROM a_tasks WHERE id = ?",
        (a_task_id,),
    ).fetchone()
    if task is None:
        raise ValueError(f"a_task_id not found: {a_task_id}")
    if start_date < str(task["start_date"]) or end_date > str(task["deadline_date"]):
        raise ValueError("stage dates must be inside the A task date range")


def _normalize_task_scale_label(task_scale_label: str) -> str:
    label = task_scale_label.strip()
    if label not in A_TASK_SCALE_LABELS:
        raise ValueError("task_scale_label must be weekly, monthly, yearly, or other")
    return label


def _status_after_remaining_update(current_status: str, remaining_minutes: int) -> str:
    if current_status == "incomplete":
        return "incomplete"
    if current_status == "completed" and remaining_minutes > 0:
        return "active"
    return current_status


def _parse_hhmm(value: str | None) -> time | None:
    if value is None:
        return None

    try:
        return datetime.strptime(value.strip(), "%H:%M").time()
    except ValueError:
        return None


def _format_hhmm(value: time) -> str:
    return value.strftime("%H:%M")


def _normalize_weekdays(weekdays: str) -> str:
    parts = [part.strip() for part in weekdays.split(",") if part.strip()]
    if not parts:
        raise ValueError("weekdays is required")

    normalized = []
    for part in parts:
        try:
            weekday = int(part)
        except ValueError as exc:
            raise ValueError("weekdays must contain integers from 0 to 6") from exc

        if weekday < 0 or weekday > 6:
            raise ValueError("weekdays must contain integers from 0 to 6")

        normalized.append(str(weekday))

    return ",".join(normalized)


def _weekday_applies(weekdays: str, target_weekday: int) -> bool:
    parts = {part.strip() for part in weekdays.split(",") if part.strip()}
    return str(target_weekday) in parts


def list_events_by_date(
    target_date: str,     # "YYYY-MM-DD"
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    """
    指定日のB/C予定を取得する。
    MVPでは「その日内に開始する予定」を対象にする。
    """
    start = f"{target_date}T00:00:00"
    end = f"{target_date}T23:59:59"

    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, type, title, start_dt, end_dt, remind_start, remind_end, note
            FROM events
            WHERE start_dt BETWEEN ? AND ?
            ORDER BY start_dt ASC, id ASC
            """,
            (start, end),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_events_between(
    start_date: str,
    end_date: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict]:
    """Return B/C events whose time range overlaps the requested date range."""
    normalized_start = date.fromisoformat(start_date).isoformat()
    normalized_end = date.fromisoformat(end_date).isoformat()
    if normalized_start > normalized_end:
        raise ValueError("start_date must be on or before end_date")

    range_start = f"{normalized_start}T00:00:00"
    range_end = f"{normalized_end}T23:59:59"
    conn = connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, type, title, start_dt, end_dt, remind_start, remind_end, note
            FROM events
            WHERE start_dt <= ? AND end_dt >= ?
            ORDER BY start_dt ASC, id ASC
            """,
            (range_end, range_start),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


#重複タスク削除機能
def delete_a_task(
    a_task_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        conn.execute(
            "DELETE FROM a_tasks WHERE id = ?",
            (a_task_id,),
        )
        conn.commit()
    finally:
        conn.close()


def delete_event(
    event_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    conn = connect(db_path)
    try:
        conn.execute(
            "DELETE FROM events WHERE id = ?",
            (event_id,),
        )
        conn.commit()
    finally:
        conn.close()


def delete_daily_log_by_id(
    log_id: int,
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    conn = connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT a_task_id
            FROM daily_logs
            WHERE id = ?
            """,
            (log_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"daily_log_id not found: {log_id}")

        a_task_id = int(row["a_task_id"])

        conn.execute(
            """
            DELETE FROM daily_logs
            WHERE id = ?
            """,
            (log_id,),
        )
        conn.commit()
        return a_task_id
    finally:
        conn.close()
