from datetime import date

from ui.gantt_view import (
    allocation_overlaps_hour,
    allocation_overlaps_slot,
    daily_time_slot_labels,
    daily_time_header_labels,
    daily_fixed_timeline_items,
    format_task_time_memo,
    calendar_markers_for_date,
    overlapping_daily_fixed_items,
    period_bounds,
    stages_overlapping_range,
    task_color,
    task_scales_for_view,
    tasks_for_daily_gantt,
    timeline_slots,
    yearly_task_rows,
)


def test_daily_fixed_overlap_detects_b_and_c_but_not_adjacent_items() -> None:
    fixed_items = [
        {
            "kind": "B",
            "title": "Meeting",
            "start_minutes": 9 * 60,
            "end_minutes": 10 * 60,
        },
        {
            "kind": "C",
            "title": "Lunch",
            "start_minutes": 12 * 60,
            "end_minutes": 13 * 60,
        },
    ]

    assert overlapping_daily_fixed_items(fixed_items, "09:30", "12:30") == fixed_items
    assert overlapping_daily_fixed_items(fixed_items, "10:00", "12:00") == []


def test_task_time_memo_format_is_visible_in_stage_editor() -> None:
    task = {
        "multi_stage_content": "Research and writing",
        "stage_count": 2,
        "minutes_per_stage": 45,
        "estimated_stage_minutes": 100,
    }

    assert format_task_time_memo(task) == (
        "複数工程内容: Research and writing\n"
        "工程数: 2\n"
        "1工程辺り時間: 45分\n"
        "総工程目安時間: 100分"
    )


def test_calendar_markers_show_b_event_and_exception_details() -> None:
    events = [
        {
            "type": "B",
            "title": "Meeting",
            "start_dt": "2026-08-03T10:00:00",
            "end_dt": "2026-08-03T11:30:00",
            "note": "Room A",
        },
        {
            "type": "C",
            "title": "Not shown",
            "start_dt": "2026-08-04T09:00:00",
            "end_dt": "2026-08-04T10:00:00",
        },
    ]
    exceptions = [
        {
            "title": "Vacation",
            "start_date": "2026-08-10",
            "end_date": "2026-08-12",
            "note": "No regular planning",
        }
    ]

    event_markers = calendar_markers_for_date(date(2026, 8, 3), events, exceptions)
    exception_markers = calendar_markers_for_date(
        date(2026, 8, 11), events, exceptions
    )

    assert event_markers == [
        {
            "kind": "B",
            "color": "#EA580C",
            "tooltip": "B予定\n時間帯: 10:00～11:30\n内容: Meeting\nメモ: Room A",
        }
    ]
    assert exception_markers == [
        {
            "kind": "exception",
            "color": "#DC2626",
            "tooltip": (
                "例外日\n時間帯: 終日\n内容: Vacation\n"
                "期間: 2026-08-10 ～ 2026-08-12\nメモ: No regular planning"
            ),
        }
    ]


def test_calendar_markers_show_only_weekly_fixed_time_c_on_matching_day() -> None:
    routines = [
        {
            "mode": "fixed_time",
            "title": "Weekly lesson",
            "start_time": "18:00",
            "end_time": "19:30",
            "weekdays": "0,2",
            "note": "Bring materials",
        },
        {
            "mode": "fixed_time",
            "title": "Everyday routine",
            "start_time": "07:00",
            "end_time": "08:00",
            "weekdays": "0,1,2,3,4,5,6",
        },
        {
            "mode": "duration_only",
            "title": "Duration only",
            "weekdays": "0",
        },
    ]

    monday_markers = calendar_markers_for_date(
        date(2026, 8, 3), [], [], routines
    )
    tuesday_markers = calendar_markers_for_date(
        date(2026, 8, 4), [], [], routines
    )

    assert monday_markers == [
        {
            "kind": "C",
            "color": "#2563EB",
            "tooltip": (
                "C予定（毎週）\n時間帯: 18:00～19:30\n内容: Weekly lesson\n"
                "メモ: Bring materials"
            ),
        }
    ]
    assert tuesday_markers == []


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


def test_daily_axis_uses_fifteen_minute_slots() -> None:
    labels = daily_time_slot_labels()
    headers = daily_time_header_labels()
    allocation = {"start_time": "09:10", "end_time": "09:35"}

    assert len(labels) == 96
    assert labels[:4] == ["00:00", "00:15", "00:30", "00:45"]
    assert labels[-1] == "23:45"
    assert headers[:5] == ["00", "", "", "", "01"]
    assert headers[-4:] == ["23", "", "", ""]
    assert allocation_overlaps_slot(allocation, 9 * 60)
    assert allocation_overlaps_slot(allocation, 9 * 60 + 15)
    assert allocation_overlaps_slot(allocation, 9 * 60 + 30)
    assert not allocation_overlaps_slot(allocation, 9 * 60 + 45)


def test_daily_timeline_includes_read_only_b_and_fixed_c_items() -> None:
    target = date(2026, 8, 22)
    events = [
        {
            "type": "B",
            "title": "打合せ",
            "start_dt": "2026-08-22T10:00:00",
            "end_dt": "2026-08-22T11:00:00",
            "note": "会議室",
        }
    ]
    routines = [
        {
            "mode": "fixed_time",
            "title": "昼食",
            "start_dt": "2026-08-22T12:00:00",
            "end_dt": "2026-08-22T13:00:00",
        },
        {"mode": "duration_only", "title": "運動"},
    ]

    items = daily_fixed_timeline_items(target, events, routines)

    assert [(item["kind"], item["title"]) for item in items] == [
        ("B", "打合せ"),
        ("C", "昼食"),
    ]
    assert items[0]["start_minutes"] == 10 * 60
    assert items[1]["end_minutes"] == 13 * 60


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
