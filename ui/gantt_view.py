from __future__ import annotations

import calendar
from datetime import date, datetime, time, timedelta

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTimeEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from data.db import (
    delete_daily_task_allocation,
    delete_task_stage,
    insert_daily_task_allocation,
    insert_task_stage,
    list_a_tasks,
    list_daily_task_allocations,
    list_events_by_date,
    list_events_between,
    list_routine_event_rules,
    list_routine_events_for_date,
    list_schedule_exceptions,
    list_task_stages,
    update_daily_task_allocation,
    update_task_stage,
)


SCALE_BY_LABEL = {"日": "daily", "月": "monthly", "年": "yearly"}
TASK_COLORS = [
    ("#2563EB", "#60A5FA"),
    ("#059669", "#34D399"),
    ("#D97706", "#FBBF24"),
    ("#7C3AED", "#A78BFA"),
    ("#DC2626", "#F87171"),
    ("#0891B2", "#22D3EE"),
    ("#C026D3", "#E879F9"),
    ("#4D7C0F", "#A3E635"),
]
DAILY_ALLOCATION_ROLE = int(Qt.ItemDataRole.UserRole) + 1
DAILY_SLOT_MINUTES = 15


def format_task_time_memo(task: dict | None) -> str:
    if task is None:
        return "時間設定メモ: 対象タスクを選択してください。"
    content = str(task.get("multi_stage_content", "")).strip() or "（未入力）"
    return (
        f"複数工程内容: {content}\n"
        f"工程数: {int(task.get('stage_count', 0))}\n"
        f"1工程辺り時間: {int(task.get('minutes_per_stage', 0))}分\n"
        f"総工程目安時間: {int(task.get('estimated_stage_minutes', 0))}分"
    )


def calendar_markers_for_date(
    current: date,
    events: list[dict],
    exceptions: list[dict],
    routines: list[dict] | None = None,
) -> list[dict[str, str]]:
    markers: list[dict[str, str]] = []
    day_start = datetime.combine(current, time.min)
    day_end = day_start + timedelta(days=1)
    for event in events:
        if str(event.get("type", "")) != "B":
            continue
        try:
            start = datetime.fromisoformat(str(event["start_dt"]))
            end = datetime.fromisoformat(str(event["end_dt"]))
        except (KeyError, TypeError, ValueError):
            continue
        if start >= day_end or end <= day_start:
            continue
        if start.date() == end.date():
            period = f"{start:%H:%M}～{end:%H:%M}"
        else:
            period = (
                f"{start.month}/{start.day} {start:%H:%M}～"
                f"{end.month}/{end.day} {end:%H:%M}"
            )
        title = str(event.get("title", "")).strip() or "名称なし"
        note = str(event.get("note", "")).strip()
        tooltip = f"B予定\n時間帯: {period}\n内容: {title}"
        if note:
            tooltip += f"\nメモ: {note}"
        markers.append({"kind": "B", "color": "#EA580C", "tooltip": tooltip})

    for routine in routines or []:
        weekdays = {
            part.strip()
            for part in str(routine.get("weekdays", "")).split(",")
            if part.strip()
        }
        if (
            str(routine.get("mode", "")) != "fixed_time"
            or weekdays == {str(day) for day in range(7)}
            or str(current.weekday()) not in weekdays
        ):
            continue
        start_time = str(routine.get("start_time", "")).strip()
        end_time = str(routine.get("end_time", "")).strip()
        if not start_time or not end_time:
            continue
        title = str(routine.get("title", "")).strip() or "名称なし"
        note = str(routine.get("note", "")).strip()
        tooltip = f"C予定（毎週）\n時間帯: {start_time}～{end_time}\n内容: {title}"
        if note:
            tooltip += f"\nメモ: {note}"
        markers.append({"kind": "C", "color": "#2563EB", "tooltip": tooltip})

    for exception in exceptions:
        start_text = str(exception.get("start_date", ""))
        end_text = str(exception.get("end_date", ""))
        try:
            start = date.fromisoformat(start_text)
            end = date.fromisoformat(end_text)
        except ValueError:
            continue
        if not start <= current <= end:
            continue
        title = str(exception.get("title", "")).strip() or "名称なし"
        note = str(exception.get("note", "")).strip()
        tooltip = f"例外日\n時間帯: 終日\n内容: {title}"
        if start != end:
            tooltip += f"\n期間: {start_text} ～ {end_text}"
        if note:
            tooltip += f"\nメモ: {note}"
        markers.append(
            {"kind": "exception", "color": "#DC2626", "tooltip": tooltip}
        )
    return markers


def period_bounds(scale: str, anchor: date) -> tuple[date, date]:
    if scale == "daily":
        return anchor, anchor
    if scale == "monthly":
        start = anchor.replace(day=1)
        return start, anchor.replace(day=calendar.monthrange(anchor.year, anchor.month)[1])
    if scale == "yearly":
        start = anchor.replace(month=1, day=1)
        return start, anchor.replace(month=12, day=31)
    raise ValueError(f"unsupported Gantt scale: {scale}")


def timeline_slots(scale: str, anchor: date) -> list[tuple[date, date, str]]:
    start, end = period_bounds(scale, anchor)
    if scale == "yearly":
        return [
            (
                date(anchor.year, month, 1),
                date(anchor.year, month, calendar.monthrange(anchor.year, month)[1]),
                f"{month}月",
            )
            for month in range(1, 13)
        ]
    return []


def task_scales_for_view(scale: str) -> set[str]:
    if scale == "daily":
        return {"weekly", "monthly", "other"}
    if scale == "monthly":
        return {"weekly", "monthly"}
    if scale == "yearly":
        return {"yearly"}
    raise ValueError(f"unsupported Gantt scale: {scale}")


def tasks_for_daily_gantt(tasks: list[dict], target_date: date) -> list[dict]:
    """Keep in-period daily candidates regardless of estimated-time progress."""
    target_text = target_date.isoformat()
    accepted_scales = task_scales_for_view("daily")
    return [
        task for task in tasks
        if str(task.get("task_scale_label", "")) in accepted_scales
        and str(task["start_date"]) <= target_text <= str(task["deadline_date"])
    ]


def yearly_task_rows(
    tasks: list[dict],
    anchor_year: int,
) -> list[tuple[dict, int]]:
    """Expand each task touching the anchor year into one vertical row per year."""
    anchor_start = date(anchor_year, 1, 1)
    anchor_end = date(anchor_year, 12, 31)
    rows: list[tuple[dict, int]] = []
    for task in tasks:
        try:
            task_start = date.fromisoformat(str(task["start_date"]))
            task_end = date.fromisoformat(str(task["deadline_date"]))
        except (KeyError, TypeError, ValueError):
            continue
        if task_start > anchor_end or task_end < anchor_start:
            continue
        rows.extend(
            (task, year)
            for year in range(task_start.year, task_end.year + 1)
        )
    return rows


def task_color(task_id: int, child: bool = False) -> str:
    """Return a stable parent/child color pair for an A task."""
    pair = TASK_COLORS[(int(task_id) - 1) % len(TASK_COLORS)]
    return pair[1 if child else 0]


def stages_overlapping_range(
    stages: list[dict],
    range_start: date,
    range_end: date,
) -> list[dict]:
    """Return stages that should be written inside a task bar segment."""
    overlapping = []
    for stage in stages:
        try:
            stage_start = date.fromisoformat(str(stage["start_date"]))
            stage_end = date.fromisoformat(str(stage["end_date"]))
        except (KeyError, TypeError, ValueError):
            continue
        if stage_start <= range_end and stage_end >= range_start:
            overlapping.append(stage)
    return overlapping


def allocation_overlaps_hour(allocation: dict, hour: int) -> bool:
    return allocation_overlaps_slot(
        allocation,
        hour * 60,
        slot_minutes=60,
    )


def allocation_overlaps_slot(
    allocation: dict,
    slot_start_minutes: int,
    *,
    slot_minutes: int = DAILY_SLOT_MINUTES,
) -> bool:
    start_minutes = _time_text_to_minutes(str(allocation["start_time"]))
    end_minutes = _time_text_to_minutes(str(allocation["end_time"]))
    slot_end_minutes = slot_start_minutes + slot_minutes
    return start_minutes < slot_end_minutes and end_minutes > slot_start_minutes


def _time_text_to_minutes(value: str) -> int:
    hour_text, minute_text = value.split(":", 1)
    return int(hour_text) * 60 + int(minute_text)


def daily_time_slot_labels() -> list[str]:
    return [
        f"{minutes // 60:02d}:{minutes % 60:02d}"
        for minutes in range(0, 24 * 60, DAILY_SLOT_MINUTES)
    ]


def daily_time_header_labels() -> list[str]:
    """Label each hour while retaining four visual slots per hour."""
    return [
        f"{minutes // 60:02d}" if minutes % 60 == 0 else ""
        for minutes in range(0, 24 * 60, DAILY_SLOT_MINUTES)
    ]


def daily_fixed_timeline_items(
    target_date: date,
    events: list[dict],
    routines: list[dict],
) -> list[dict]:
    """Build read-only B and fixed-time C rows for the daily timeline."""
    day_start = datetime.combine(target_date, time.min)
    day_end = day_start + timedelta(days=1)
    source_items = [
        ("B", event) for event in events if str(event.get("type", "")) == "B"
    ] + [
        ("C", routine)
        for routine in routines
        if str(routine.get("mode", "")) == "fixed_time"
    ]
    items = []
    for kind, record in source_items:
        try:
            start = datetime.fromisoformat(str(record["start_dt"]))
            end = datetime.fromisoformat(str(record["end_dt"]))
        except (KeyError, TypeError, ValueError):
            continue
        if start >= day_end or end <= day_start:
            continue
        clipped_start = max(start, day_start)
        clipped_end = min(end, day_end)
        start_minutes = int((clipped_start - day_start).total_seconds() // 60)
        end_seconds = int((clipped_end - day_start).total_seconds())
        end_minutes = min((end_seconds + 59) // 60, 24 * 60)
        items.append(
            {
                "kind": kind,
                "title": str(record.get("title", "")),
                "start_minutes": start_minutes,
                "end_minutes": end_minutes,
                "start_time": start.strftime("%H:%M"),
                "end_time": end.strftime("%H:%M"),
                "note": str(record.get("note", "")),
            }
        )
    return sorted(items, key=lambda item: (int(item["start_minutes"]), str(item["kind"])))


def overlapping_daily_fixed_items(
    fixed_items: list[dict],
    start_time: str,
    end_time: str,
) -> list[dict]:
    """Return B/C timeline items that overlap a proposed A allocation."""
    start_minutes = _time_text_to_minutes(start_time)
    end_minutes = _time_text_to_minutes(end_time)
    if end_minutes <= start_minutes:
        return []
    return [
        item
        for item in fixed_items
        if int(item["start_minutes"]) < end_minutes
        and int(item["end_minutes"]) > start_minutes
    ]


class GanttView(QWidget):
    """Calendar-style Gantt chart for weekly, monthly and yearly A tasks."""

    def __init__(self) -> None:
        super().__init__()
        self.selected_stage_id: int | None = None
        self.selected_allocation_id: int | None = None
        self.tasks: list[dict] = []
        self.stages: list[dict] = []
        self.daily_allocations: list[dict] = []
        self.daily_fixed_items: list[dict] = []
        self.monthly_events: list[dict] = []
        self.monthly_routines: list[dict] = []
        self.monthly_exceptions: list[dict] = []

        self.scale_input = QComboBox()
        self.scale_input.addItems(["日", "月", "年"])
        self.anchor_input = QDateEdit(QDate.currentDate())
        self.anchor_input.setCalendarPopup(True)
        self.anchor_input.setDisplayFormat("yyyy-MM-dd")
        self.previous_button = QPushButton("◀ 前へ")
        self.today_button = QPushButton("今日")
        self.next_button = QPushButton("次へ ▶")
        self.refresh_button = QPushButton("更新")
        self.editor_toggle_button = QPushButton("工程編集を表示")
        self.editor_toggle_button.setCheckable(True)
        self.period_label = QLabel()

        self.month_calendar = QTableWidget()
        self.month_calendar.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.month_calendar.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.month_calendar.verticalHeader().setVisible(False)
        self.month_calendar.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.month_calendar.horizontalHeader().setVisible(True)
        self.month_calendar.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.month_calendar.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.month_calendar.setStyleSheet(
            "QTableWidget { background: white; gridline-color: #CBD5E1; }"
            "QTableWidget::item { background: white; }"
            "QHeaderView::section { background: white; color: #0F172A; "
            "border: 1px solid #CBD5E1; font-weight: 700; }"
            "QToolTip { background-color: #0F172A; color: #FFFFFF; "
            "border: 1px solid #020617; padding: 6px; }"
        )

        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(False)
        self.table.verticalHeader().setVisible(False)

        self.task_input = QComboBox()
        self.task_time_memo_label = QLabel()
        self.task_time_memo_label.setWordWrap(True)
        self.task_time_memo_label.setStyleSheet(
            "color: #334155; background: #F8FAFC; border: 1px solid #CBD5E1; "
            "border-radius: 5px; padding: 6px;"
        )
        self.stage_title_input = QLineEdit()
        self.stage_start_input = self._date_edit()
        self.stage_end_input = self._date_edit()
        self.stage_note_input = QLineEdit()
        self.add_button = QPushButton("工程を追加")
        self.update_button = QPushButton("選択工程を更新")
        self.delete_button = QPushButton("選択工程を削除")
        self.clear_button = QPushButton("入力をクリア")
        self.update_button.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)

        self.daily_task_input = QComboBox()
        self.daily_start_input = QTimeEdit(QTime(9, 0))
        self.daily_start_input.setDisplayFormat("HH:mm")
        self.daily_end_input = QTimeEdit(QTime(10, 0))
        self.daily_end_input.setDisplayFormat("HH:mm")
        self.daily_note_input = QLineEdit()
        self.daily_add_button = QPushButton("日別割当を追加")
        self.daily_update_button = QPushButton("選択割当を更新")
        self.daily_delete_button = QPushButton("選択割当を削除")
        self.daily_clear_button = QPushButton("入力をクリア")
        self.daily_update_button.setEnabled(False)
        self.daily_delete_button.setEnabled(False)
        self.daily_message_label = QLabel()
        self.daily_message_label.setWordWrap(True)

        self._build_layout()
        self._connect_signals()
        self.refresh()

    def _date_edit(self) -> QDateEdit:
        editor = QDateEdit(QDate.currentDate())
        editor.setCalendarPopup(True)
        editor.setDisplayFormat("yyyy-MM-dd")
        return editor

    def _build_layout(self) -> None:
        root = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("表示単位:"))
        controls.addWidget(self.scale_input)
        controls.addWidget(self.previous_button)
        controls.addWidget(self.today_button)
        controls.addWidget(self.next_button)
        controls.addWidget(QLabel("基準日:"))
        controls.addWidget(self.anchor_input)
        controls.addWidget(self.refresh_button)
        controls.addWidget(self.editor_toggle_button)
        controls.addStretch()
        controls.addWidget(self.period_label)
        root.addLayout(controls)

        self.hint_label = QLabel()
        self.hint_label.setWordWrap(True)
        self.hint_label.setStyleSheet(
            "color: #0F172A; background: #E2E8F0; font-weight: 600; "
            "border: 1px solid #94A3B8; border-radius: 5px; padding: 7px;"
        )
        root.addWidget(self.hint_label)
        root.addWidget(self.month_calendar, 1)
        root.addWidget(self.table, 1)

        self.editor_group = QGroupBox("業務工程の追加・編集")
        editor_layout = QVBoxLayout(self.editor_group)
        self.stage_editor_widget = QWidget()
        stage_editor_layout = QVBoxLayout(self.stage_editor_widget)
        stage_editor_layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        form.addRow("対象タスク", self.task_input)
        form.addRow("Aタスク時間設定メモ", self.task_time_memo_label)
        form.addRow("工程名", self.stage_title_input)
        dates = QHBoxLayout()
        dates.addWidget(self.stage_start_input)
        dates.addWidget(QLabel("～"))
        dates.addWidget(self.stage_end_input)
        form.addRow("期間", dates)
        form.addRow("メモ", self.stage_note_input)
        stage_editor_layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.update_button)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.clear_button)
        buttons.addStretch()
        stage_editor_layout.addLayout(buttons)
        stage_editor_layout.addWidget(self.message_label)
        editor_layout.addWidget(self.stage_editor_widget)

        self.daily_editor_widget = QWidget()
        daily_editor_layout = QVBoxLayout(self.daily_editor_widget)
        daily_editor_layout.setContentsMargins(0, 0, 0, 0)
        daily_form = QFormLayout()
        daily_form.addRow("対象タスク", self.daily_task_input)
        times = QHBoxLayout()
        times.addWidget(self.daily_start_input)
        times.addWidget(QLabel("～"))
        times.addWidget(self.daily_end_input)
        daily_form.addRow("割当時刻", times)
        daily_form.addRow("メモ", self.daily_note_input)
        daily_editor_layout.addLayout(daily_form)
        daily_buttons = QHBoxLayout()
        daily_buttons.addWidget(self.daily_add_button)
        daily_buttons.addWidget(self.daily_update_button)
        daily_buttons.addWidget(self.daily_delete_button)
        daily_buttons.addWidget(self.daily_clear_button)
        daily_buttons.addStretch()
        daily_editor_layout.addLayout(daily_buttons)
        daily_editor_layout.addWidget(self.daily_message_label)
        self.daily_editor_widget.hide()
        editor_layout.addWidget(self.daily_editor_widget)
        self.editor_group.setMaximumHeight(290)
        self.editor_group.hide()
        root.addWidget(self.editor_group)

    def _connect_signals(self) -> None:
        self.scale_input.currentTextChanged.connect(self.refresh)
        self.anchor_input.dateChanged.connect(self.refresh)
        self.previous_button.clicked.connect(lambda: self._move_period(-1))
        self.next_button.clicked.connect(lambda: self._move_period(1))
        self.today_button.clicked.connect(lambda: self.anchor_input.setDate(QDate.currentDate()))
        self.refresh_button.clicked.connect(self.refresh)
        self.editor_toggle_button.toggled.connect(self._set_editor_visible)
        self.table.itemClicked.connect(self._load_clicked_record)
        self.task_input.currentIndexChanged.connect(self._apply_task_dates)
        self.add_button.clicked.connect(self._add_stage)
        self.update_button.clicked.connect(self._update_stage)
        self.delete_button.clicked.connect(self._delete_stage)
        self.clear_button.clicked.connect(self._clear_editor)
        self.daily_add_button.clicked.connect(self._add_daily_allocation)
        self.daily_update_button.clicked.connect(self._update_daily_allocation)
        self.daily_delete_button.clicked.connect(self._delete_daily_allocation)
        self.daily_clear_button.clicked.connect(self._clear_daily_editor)

    def _set_editor_visible(self, visible: bool) -> None:
        self.editor_group.setVisible(visible)
        target = "日別割当" if self._scale() == "daily" else "工程編集"
        self.editor_toggle_button.setText(
            f"{target}を閉じる" if visible else f"{target}を表示"
        )

    def _scale(self) -> str:
        return SCALE_BY_LABEL[self.scale_input.currentText()]

    def _anchor(self) -> date:
        value = self.anchor_input.date()
        return date(value.year(), value.month(), value.day())

    def _move_period(self, direction: int) -> None:
        current = self._anchor()
        scale = self._scale()
        if scale == "daily":
            moved = current + timedelta(days=direction)
        elif scale == "monthly":
            month_index = current.year * 12 + current.month - 1 + direction
            year, month_zero = divmod(month_index, 12)
            moved = date(year, month_zero + 1, 1)
        else:
            moved = date(current.year + direction, 1, 1)
        self.anchor_input.setDate(QDate(moved.year, moved.month, moved.day))

    def refresh(self, *_args) -> None:
        scale = self._scale()
        anchor = self._anchor()
        view_start, view_end = period_bounds(scale, anchor)
        all_tasks = list_a_tasks()
        accepted_scales = task_scales_for_view(scale)
        self.tasks = [
            task for task in all_tasks if task["task_scale_label"] in accepted_scales
        ]
        if scale == "daily":
            self.tasks = tasks_for_daily_gantt(all_tasks, anchor)
        task_ids = {int(task["id"]) for task in self.tasks}
        self.stages = [
            stage for stage in list_task_stages() if int(stage["a_task_id"]) in task_ids
        ]
        visible_stage_ids = {int(stage["id"]) for stage in self.stages}
        if self.selected_stage_id not in visible_stage_ids:
            self.selected_stage_id = None
            self.stage_title_input.clear()
            self.stage_note_input.clear()
            self.update_button.setEnabled(False)
            self.delete_button.setEnabled(False)
        self.daily_allocations = (
            list_daily_task_allocations(anchor.isoformat()) if scale == "daily" else []
        )
        self.daily_fixed_items = (
            daily_fixed_timeline_items(
                anchor,
                list_events_by_date(anchor.isoformat()),
                list_routine_events_for_date(anchor.isoformat()),
            )
            if scale == "daily"
            else []
        )
        if scale == "monthly":
            self.monthly_events = list_events_between(
                view_start.isoformat(), view_end.isoformat()
            )
            self.monthly_routines = list_routine_event_rules()
            self.monthly_exceptions = [
                exception
                for exception in list_schedule_exceptions()
                if str(exception["start_date"]) <= view_end.isoformat()
                and str(exception["end_date"]) >= view_start.isoformat()
            ]
        else:
            self.monthly_events = []
            self.monthly_routines = []
            self.monthly_exceptions = []
        visible_allocation_ids = {
            int(allocation["id"]) for allocation in self.daily_allocations
        }
        if self.selected_allocation_id not in visible_allocation_ids:
            self._clear_daily_editor()
        self._refill_task_input()
        self._refill_daily_task_input()
        self._apply_task_dates()
        self.stage_editor_widget.setVisible(scale != "daily")
        self.daily_editor_widget.setVisible(scale == "daily")
        self.editor_group.setTitle(
            "日別Aタスク割当の追加・編集" if scale == "daily" else "業務工程の追加・編集"
        )
        self._set_editor_visible(self.editor_group.isVisible())
        if scale == "daily":
            self.month_calendar.hide()
            self.table.show()
            self._render_day_table(view_start)
            self.hint_label.setText(
                "週単位・月単位・その他のAタスクを時刻軸へ手動配置します。"
                "B予定と固定時刻Cは読み取り専用で表示します。"
                "時刻表示は1時間ごと、バーの区切りは15分ごとです。"
                "ここで保存した時間割が日次管理のAタスク割当になります。"
            )
        elif scale == "monthly":
            self.month_calendar.show()
            self.table.hide()
            self._render_month_calendar(view_start, view_end)
            self.hint_label.setText(
                "週・月単位タスクを1段ずつ色付きバーで表示し、工程名のクリックで編集できます。"
                "オレンジ点はB予定、青い点は毎週C予定、赤い点は例外日です。"
                "点にカーソルを合わせると詳細を確認できます。"
            )
        else:
            self.month_calendar.hide()
            self.table.show()
            self._render_year_table(view_start, view_end)
            self.hint_label.setText(
                "年単位タスクを1年につき1段で表示します。"
                "複数年にわたるタスクは年ごとのガントを縦に並べます。"
            )
        self.period_label.setText(
            f"{view_start.isoformat()} ～ {view_end.isoformat()} / "
            f"{len(self.tasks)}タスク"
        )

    def _refill_task_input(self) -> None:
        selected_id = self.task_input.currentData()
        self.task_input.blockSignals(True)
        self.task_input.clear()
        for task in self.tasks:
            self.task_input.addItem(
                f'{task["title"]}  ({task["start_date"]} ～ {task["deadline_date"]})',
                int(task["id"]),
            )
        if selected_id is not None:
            index = self.task_input.findData(selected_id)
            if index >= 0:
                self.task_input.setCurrentIndex(index)
        self.task_input.blockSignals(False)
        enabled = self.task_input.count() > 0
        self.add_button.setEnabled(enabled)
        if not enabled:
            self.message_label.setText("この表示単位のAタスクがありません。先にAタスクを登録してください。")

    def _refill_daily_task_input(self) -> None:
        selected_id = self.daily_task_input.currentData()
        self.daily_task_input.blockSignals(True)
        self.daily_task_input.clear()
        for task in self.tasks:
            self.daily_task_input.addItem(str(task["title"]), int(task["id"]))
        if selected_id is not None:
            index = self.daily_task_input.findData(selected_id)
            if index >= 0:
                self.daily_task_input.setCurrentIndex(index)
        self.daily_task_input.blockSignals(False)
        enabled = self.daily_task_input.count() > 0
        self.daily_add_button.setEnabled(enabled)
        if not enabled and self._scale() == "daily":
            self.daily_message_label.setText(
                "この日に配置できる週単位・月単位・その他のAタスクがありません。"
            )

    def _render_day_table(self, target_date: date) -> None:
        self.table.clearSpans()
        self.table.clear()
        fixed_row_count = len(self.daily_fixed_items)
        self.table.setRowCount(fixed_row_count + len(self.tasks))
        slot_labels = daily_time_slot_labels()
        header_labels = daily_time_header_labels()
        self.table.setColumnCount(1 + len(slot_labels))
        self.table.setHorizontalHeaderLabels(
            ["予定 / Aタスク"] + header_labels
        )
        allocations_by_task: dict[int, list[dict]] = {}
        for allocation in self.daily_allocations:
            allocations_by_task.setdefault(int(allocation["a_task_id"]), []).append(
                allocation
            )

        for row, fixed_item in enumerate(self.daily_fixed_items):
            kind = str(fixed_item["kind"])
            base_color = "#EA580C" if kind == "B" else "#64748B"
            title_item = QTableWidgetItem(
                f'{kind}｜{fixed_item["title"]}'
            )
            title_item.setBackground(QColor(base_color).lighter(185))
            title_font = title_item.font()
            title_font.setBold(True)
            title_item.setFont(title_font)
            self.table.setItem(row, 0, title_item)
            for slot_index in range(len(slot_labels)):
                self.table.setItem(row, slot_index + 1, QTableWidgetItem())

            start_minutes = int(fixed_item["start_minutes"])
            end_minutes = int(fixed_item["end_minutes"])
            start_slot = start_minutes // DAILY_SLOT_MINUTES
            end_slot = (end_minutes + DAILY_SLOT_MINUTES - 1) // DAILY_SLOT_MINUTES
            span = max(end_slot - start_slot, 1)
            start_column = start_slot + 1
            bar_item = QTableWidgetItem(
                f'{fixed_item["start_time"]}–{fixed_item["end_time"]}'
            )
            bar_item.setBackground(QColor(base_color))
            bar_item.setForeground(QColor("white"))
            bar_item.setToolTip(
                f'{kind}予定（読み取り専用）\n{fixed_item["title"]}\n'
                f'{fixed_item["start_time"]} ～ {fixed_item["end_time"]}\n'
                f'{fixed_item["note"]}'
            )
            self.table.setItem(row, start_column, bar_item)
            self.table.setSpan(row, start_column, 1, span)

        for task_index, task in enumerate(self.tasks):
            row = fixed_row_count + task_index
            task_id = int(task["id"])
            base_color = task_color(task_id)
            title_item = QTableWidgetItem(str(task["title"]))
            title_item.setBackground(QColor(base_color).lighter(185))
            title_font = title_item.font()
            title_font.setBold(True)
            title_item.setFont(title_font)
            self.table.setItem(row, 0, title_item)

            for slot_index in range(len(slot_labels)):
                self.table.setItem(row, slot_index + 1, QTableWidgetItem())

            for allocation in allocations_by_task.get(task_id, []):
                start_minutes = _time_text_to_minutes(
                    str(allocation["start_time"])
                )
                end_minutes = _time_text_to_minutes(str(allocation["end_time"]))
                start_slot = start_minutes // DAILY_SLOT_MINUTES
                end_slot = (end_minutes + DAILY_SLOT_MINUTES - 1) // DAILY_SLOT_MINUTES
                span = max(end_slot - start_slot, 1)
                start_column = start_slot + 1
                item = QTableWidgetItem(
                    f'{allocation["start_time"]}–{allocation["end_time"]}'
                )
                item.setBackground(QColor(base_color))
                item.setForeground(QColor("white"))
                item.setToolTip(
                    f'{task["title"]}\n{target_date.isoformat()} '
                    f'{allocation["start_time"]} ～ {allocation["end_time"]}\n'
                    f'{allocation.get("note", "")}'
                )
                item.setData(DAILY_ALLOCATION_ROLE, int(allocation["id"]))
                self.table.setItem(row, start_column, item)
                self.table.setSpan(row, start_column, 1, span)

        self.table.setColumnWidth(0, 220)
        self.table.horizontalHeader().setMinimumSectionSize(16)
        for column in range(1, 1 + len(slot_labels)):
            self.table.setColumnWidth(column, 22)
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, 42)

    def _render_month_calendar(self, view_start: date, view_end: date) -> None:
        weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(
            self._anchor().year, self._anchor().month
        )
        visible_tasks = [
            task for task in self.tasks
            if task["start_date"] <= view_end.isoformat()
            and task["deadline_date"] >= view_start.isoformat()
        ]
        visible_ids = {int(task["id"]) for task in visible_tasks}
        stages_by_task: dict[int, list[dict]] = {}
        for stage in self.stages:
            task_id = int(stage["a_task_id"])
            if task_id in visible_ids:
                stages_by_task.setdefault(task_id, []).append(stage)
        self.month_calendar.clear()
        self.month_calendar.setColumnCount(7)
        self.month_calendar.setRowCount(len(weeks))
        self.month_calendar.setHorizontalHeaderLabels(
            ["月", "火", "水", "木", "金", "土", "日"]
        )
        self.month_calendar.horizontalHeader().setStretchLastSection(True)
        for column in range(7):
            self.month_calendar.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.Stretch
            )

        today = date.today()
        for row, week in enumerate(weeks):
            for column, current in enumerate(week):
                cell = QFrame()
                cell.setFrameShape(QFrame.Shape.NoFrame)
                cell.setStyleSheet("background: white;")
                layout = QVBoxLayout(cell)
                layout.setContentsMargins(3, 2, 3, 2)
                layout.setSpacing(1)
                day_label = QLabel(str(current.day))
                day_style = "font-weight: 700; color: #0F172A;"
                if current.month != self._anchor().month:
                    day_style = "font-weight: 600; color: #94A3B8;"
                elif current == today:
                    day_style += (
                        " color: #B45309; border: 2px solid #F59E0B; "
                        "border-radius: 8px; padding: 1px;"
                    )
                day_label.setStyleSheet(day_style)
                layout.addWidget(day_label)

                if current.month == self._anchor().month:
                    for task in visible_tasks:
                        task_start = date.fromisoformat(task["start_date"])
                        task_end = date.fromisoformat(task["deadline_date"])
                        task_id = int(task["id"])
                        base_color = task_color(task_id)
                        if task_start <= current <= task_end:
                            active_stages = stages_overlapping_range(
                                stages_by_task.get(task_id, []), current, current
                            )
                            stage_titles = [str(stage["title"]) for stage in active_stages]
                            title = " / ".join(stage_titles) if stage_titles else str(task["title"])
                            show_title = (
                                current == task_start
                                or current.weekday() == 0
                                or current.day == 1
                                or any(
                                    str(stage["start_date"]) == current.isoformat()
                                    for stage in active_stages
                                )
                            )
                            stage_details = "\n".join(
                                f'{stage["title"]}: {stage["start_date"]} ～ {stage["end_date"]}'
                                for stage in active_stages
                            )
                            tooltip = (
                                f'{task["title"]}\n{task["start_date"]} ～ {task["deadline_date"]}'
                            )
                            if stage_details:
                                tooltip += f"\n工程: {stage_details}"
                            layout.addWidget(
                                self._calendar_bar(
                                    current,
                                    task_start,
                                    task_end,
                                    title,
                                    base_color,
                                    int(active_stages[0]["id"]) if active_stages else None,
                                    tooltip,
                                    bold=True,
                                    show_title=show_title,
                                )
                            )
                        else:
                            layout.addWidget(self._calendar_spacer())
                layout.addStretch()
                if current.month == self._anchor().month:
                    markers = calendar_markers_for_date(
                        current,
                        self.monthly_events,
                        self.monthly_exceptions,
                        self.monthly_routines,
                    )
                    if markers:
                        marker_container = QWidget()
                        marker_layout = QHBoxLayout(marker_container)
                        marker_layout.setContentsMargins(0, 0, 0, 0)
                        marker_layout.setSpacing(3)
                        for marker in markers:
                            marker_layout.addWidget(self._calendar_marker(marker))
                        marker_layout.addStretch(1)
                        layout.addWidget(marker_container)
                self.month_calendar.setCellWidget(row, column, cell)

    @staticmethod
    def _calendar_marker(marker: dict[str, str]) -> QToolButton:
        dot = QToolButton()
        dot.setFixedSize(13, 13)
        dot.setToolTip(marker["tooltip"])
        dot.setStyleSheet(
            f"QToolButton {{ background: {marker['color']}; border: none; "
            "border-radius: 6px; padding: 0; }}"
            "QToolButton:hover { border: 2px solid #0F172A; }"
            "QToolTip { background-color: #0F172A; color: #FFFFFF; "
            "border: 1px solid #020617; padding: 6px; }"
        )
        return dot

    def _calendar_bar(
        self,
        current: date,
        range_start: date,
        range_end: date,
        title: str,
        color: str,
        stage_id: int | None,
        tooltip: str,
        bold: bool = False,
        show_title: bool | None = None,
    ) -> QToolButton:
        bar = QToolButton()
        if show_title is None:
            show_title = current == range_start or current.weekday() == 0 or current.day == 1
        bar.setText(title if show_title else " ")
        bar.setToolTip(tooltip)
        bar.setFixedHeight(20)
        bar.setMinimumWidth(20)
        bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        left_radius = 7 if current == range_start or current.weekday() == 0 else 1
        right_radius = 7 if current == range_end or current.weekday() == 6 else 1
        weight = "700" if bold else "500"
        bar.setStyleSheet(
            f"QToolButton {{ background: {color}; color: white; border: none; "
            f"border-top-left-radius: {left_radius}px; border-bottom-left-radius: {left_radius}px; "
            f"border-top-right-radius: {right_radius}px; border-bottom-right-radius: {right_radius}px; "
            f"font-weight: {weight}; font-size: 10px; text-align: left; padding: 0 3px; }}"
            f"QToolButton:hover {{ border: 2px solid #0F172A; }}"
        )
        if stage_id is not None:
            bar.clicked.connect(lambda _checked=False, value=stage_id: self._select_stage(value))
        return bar

    @staticmethod
    def _calendar_spacer() -> QWidget:
        spacer = QWidget()
        spacer.setFixedHeight(20)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return spacer

    def _render_year_table(self, view_start: date, view_end: date) -> None:
        rows = yearly_task_rows(self.tasks, self._anchor().year)
        self.table.clear()
        self.table.setRowCount(len(rows))
        self.table.setColumnCount(14)
        self.table.setHorizontalHeaderLabels(
            ["タスク", "年 / タスク期間"]
            + [f"{month}月" for month in range(1, 13)]
        )
        today = date.today()
        for row, (task, display_year) in enumerate(rows):
            slots = timeline_slots("yearly", date(display_year, 1, 1))
            task_id = int(task["id"])
            name = str(task["title"])
            base_color = task_color(task_id)
            bar_color = QColor(base_color)
            title_item = QTableWidgetItem(name)
            title_item.setBackground(QColor(base_color).lighter(185))
            font = title_item.font()
            font.setBold(True)
            title_item.setFont(font)
            start_text, end_text = task["start_date"], task["deadline_date"]
            self.table.setItem(row, 0, title_item)
            self.table.setItem(
                row,
                1,
                QTableWidgetItem(
                    f"{display_year}\n{start_text} ～ {end_text}"
                ),
            )
            range_start = date.fromisoformat(start_text)
            range_end = date.fromisoformat(end_text)
            task_stages = [
                stage for stage in self.stages
                if int(stage["a_task_id"]) == task_id
            ]
            for offset, (slot_start, slot_end, _label) in enumerate(slots, start=2):
                item = QTableWidgetItem()
                if slot_start <= today <= slot_end:
                    item.setBackground(QColor("#FEF3C7"))
                elif slot_start.weekday() >= 5 and self._scale() != "yearly":
                    item.setBackground(QColor("#F8FAFC"))
                if range_start <= slot_end and range_end >= slot_start:
                    item.setBackground(bar_color)
                    active_stages = stages_overlapping_range(
                        task_stages, slot_start, slot_end
                    )
                    if active_stages:
                        item.setText(" / ".join(str(stage["title"]) for stage in active_stages))
                        item.setData(Qt.ItemDataRole.UserRole, int(active_stages[0]["id"]))
                    elif slot_start <= range_start <= slot_end:
                        item.setText(name)
                    item.setForeground(QColor("white"))
                    stage_details = "\n".join(
                        f'{stage["title"]}: {stage["start_date"]} ～ {stage["end_date"]}'
                        for stage in active_stages
                    )
                    tooltip = f"{name}\n{start_text} ～ {end_text}"
                    if stage_details:
                        tooltip += f"\n工程: {stage_details}"
                    item.setToolTip(tooltip)
                self.table.setItem(row, offset, item)

        self.table.setColumnWidth(0, 220)
        self.table.setColumnWidth(1, 210)
        timeline_width = 78
        for column in range(2, self.table.columnCount()):
            self.table.setColumnWidth(column, timeline_width)
        for row in range(self.table.rowCount()):
            self.table.setRowHeight(row, 38)

    def _task_by_id(self, task_id: int | None) -> dict | None:
        return next((task for task in self.tasks if int(task["id"]) == task_id), None)

    def _apply_task_dates(self, *_args) -> None:
        task = self._task_by_id(self.task_input.currentData())
        self.task_time_memo_label.setText(format_task_time_memo(task))
        if task is None or self.selected_stage_id is not None:
            return
        self.stage_start_input.setDate(QDate.fromString(task["start_date"], "yyyy-MM-dd"))
        self.stage_end_input.setDate(QDate.fromString(task["deadline_date"], "yyyy-MM-dd"))

    def _load_clicked_record(self, item: QTableWidgetItem) -> None:
        allocation_id = item.data(DAILY_ALLOCATION_ROLE)
        if allocation_id is not None:
            self._select_daily_allocation(int(allocation_id))
            return
        stage_id = item.data(Qt.ItemDataRole.UserRole)
        if stage_id is not None:
            self._select_stage(int(stage_id))

    def _select_daily_allocation(self, allocation_id: int) -> None:
        allocation = next(
            allocation for allocation in self.daily_allocations
            if int(allocation["id"]) == allocation_id
        )
        self.editor_toggle_button.setChecked(True)
        self.selected_allocation_id = allocation_id
        self.daily_task_input.setCurrentIndex(
            self.daily_task_input.findData(int(allocation["a_task_id"]))
        )
        self.daily_start_input.setTime(
            QTime.fromString(str(allocation["start_time"]), "HH:mm")
        )
        self.daily_end_input.setTime(
            QTime.fromString(str(allocation["end_time"]), "HH:mm")
        )
        self.daily_note_input.setText(str(allocation.get("note", "")))
        self.daily_update_button.setEnabled(True)
        self.daily_delete_button.setEnabled(True)
        self.daily_message_label.setText(
            f'「{allocation["title"]}」の割当を編集中です。'
        )

    def _select_stage(self, stage_id: int) -> None:
        stage = next(stage for stage in self.stages if int(stage["id"]) == stage_id)
        self.editor_toggle_button.setChecked(True)
        self.selected_stage_id = stage_id
        self.task_input.setCurrentIndex(self.task_input.findData(int(stage["a_task_id"])))
        self.stage_title_input.setText(str(stage["title"]))
        self.stage_start_input.setDate(QDate.fromString(stage["start_date"], "yyyy-MM-dd"))
        self.stage_end_input.setDate(QDate.fromString(stage["end_date"], "yyyy-MM-dd"))
        self.stage_note_input.setText(str(stage["note"]))
        self.update_button.setEnabled(True)
        self.delete_button.setEnabled(True)
        self.message_label.setText(f'「{stage["title"]}」を編集中です。')

    def _form_values(self) -> tuple[int, str, str, str, str, str]:
        task_id = self.task_input.currentData()
        if task_id is None:
            raise ValueError("対象タスクを選択してください")
        base_color = task_color(int(task_id))
        return (
            int(task_id),
            self.stage_title_input.text(),
            self.stage_start_input.date().toString("yyyy-MM-dd"),
            self.stage_end_input.date().toString("yyyy-MM-dd"),
            self.stage_note_input.text(),
            base_color,
        )

    def _add_stage(self) -> None:
        try:
            insert_task_stage(*self._form_values())
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "工程を追加できません", self._friendly_error(exc))
            return
        self._clear_editor()
        self.refresh()
        self.message_label.setText("業務工程を追加しました。")

    def _update_stage(self) -> None:
        if self.selected_stage_id is None:
            return
        try:
            update_task_stage(self.selected_stage_id, *self._form_values())
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "工程を更新できません", self._friendly_error(exc))
            return
        self._clear_editor()
        self.refresh()
        self.message_label.setText("業務工程を更新しました。")

    def _delete_stage(self) -> None:
        if self.selected_stage_id is None:
            return
        answer = QMessageBox.question(
            self,
            "工程の削除",
            "選択した業務工程を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        delete_task_stage(self.selected_stage_id)
        self._clear_editor()
        self.refresh()
        self.message_label.setText("業務工程を削除しました。")

    def _clear_editor(self) -> None:
        self.selected_stage_id = None
        self.stage_title_input.clear()
        self.stage_note_input.clear()
        self.update_button.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.table.clearSelection()
        self._apply_task_dates()
        self.message_label.clear()

    def _daily_form_values(self) -> tuple[int, str, str, str, str]:
        task_id = self.daily_task_input.currentData()
        if task_id is None:
            raise ValueError("対象タスクを選択してください")
        return (
            int(task_id),
            self._anchor().isoformat(),
            self.daily_start_input.time().toString("HH:mm"),
            self.daily_end_input.time().toString("HH:mm"),
            self.daily_note_input.text(),
        )

    def _add_daily_allocation(self) -> None:
        try:
            values = self._daily_form_values()
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(
                self, "日別割当を追加できません", self._friendly_error(exc)
            )
            return
        if not self._confirm_daily_fixed_overlap(values[2], values[3]):
            return
        try:
            insert_daily_task_allocation(*values)
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(
                self, "日別割当を追加できません", self._friendly_error(exc)
            )
            return
        self._clear_daily_editor()
        self.refresh()
        self.daily_message_label.setText("日別Aタスク割当を追加しました。")

    def _update_daily_allocation(self) -> None:
        if self.selected_allocation_id is None:
            return
        try:
            values = self._daily_form_values()
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(
                self, "日別割当を更新できません", self._friendly_error(exc)
            )
            return
        if not self._confirm_daily_fixed_overlap(values[2], values[3]):
            return
        try:
            update_daily_task_allocation(
                self.selected_allocation_id, *values
            )
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(
                self, "日別割当を更新できません", self._friendly_error(exc)
            )
            return
        self._clear_daily_editor()
        self.refresh()
        self.daily_message_label.setText("日別Aタスク割当を更新しました。")

    def _confirm_daily_fixed_overlap(self, start_time: str, end_time: str) -> bool:
        conflicts = overlapping_daily_fixed_items(
            self.daily_fixed_items, start_time, end_time
        )
        if not conflicts:
            return True

        conflict_lines = "\n".join(
            f'・{item["kind"]}予定「{item["title"]}」 '
            f'({item["start_time"]}～{item["end_time"]})'
            for item in conflicts
        )
        answer = QMessageBox.warning(
            self,
            "予定との重複警告",
            "Aタスクの時間が次の予定と重複しています。\n\n"
            f"{conflict_lines}\n\n重複したまま保存しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _delete_daily_allocation(self) -> None:
        if self.selected_allocation_id is None:
            return
        answer = QMessageBox.question(
            self,
            "日別割当の削除",
            "選択した日別Aタスク割当を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        delete_daily_task_allocation(self.selected_allocation_id)
        self._clear_daily_editor()
        self.refresh()
        self.daily_message_label.setText("日別Aタスク割当を削除しました。")

    def _clear_daily_editor(self) -> None:
        self.selected_allocation_id = None
        self.daily_start_input.setTime(QTime(9, 0))
        self.daily_end_input.setTime(QTime(10, 0))
        self.daily_note_input.clear()
        self.daily_update_button.setEnabled(False)
        self.daily_delete_button.setEnabled(False)
        self.table.clearSelection()
        self.daily_message_label.clear()

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        messages = {
            "title is required": "工程名を入力してください。",
            "start_date must be on or before end_date": "開始日は終了日以前にしてください。",
            "stage dates must be inside the A task date range": "工程期間は対象タスクの開始日から期限内にしてください。",
            "start_time must be before end_time": "開始時刻は終了時刻より前にしてください。",
            "daily allocation times must not overlap": "同じ日のAタスク割当と時刻が重複しています。",
            "allocation date must be inside the A task date range": "割当日は対象タスクの期間内にしてください。",
            "yearly tasks cannot use daily allocations": "年単位タスクは日別割当の対象外です。",
        }
        return messages.get(str(exc), str(exc))
