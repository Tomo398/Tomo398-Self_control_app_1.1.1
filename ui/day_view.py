from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.scheduler import (
    DEFAULT_GRANULARITY_MINUTES,
    attach_daily_targets_to_tasks,
    build_busy_blocks,
    build_capacity_summary,
    build_free_blocks,
)
from data.db import (
    delete_a_task,
    delete_event,
    delete_a_task_candidate,
    delete_daily_log_by_id,
    delete_routine_event,
    delete_schedule_exception,
    get_setting,
    insert_a_task,
    insert_a_task_candidate,
    insert_event,
    insert_routine_event,
    insert_schedule_exception,
    has_daily_log,
    list_a_tasks,
    list_a_task_candidates,
    list_completed_a_tasks,
    list_daily_logs_by_date,
    list_daily_task_allocations,
    list_events_by_date,
    list_expired_active_a_tasks,
    list_routine_event_rules,
    list_routine_events_for_date,
    list_schedule_exceptions,
    list_schedule_exceptions_for_date,
    mark_a_task_candidate_converted,
    recompute_remaining_minutes,
    set_setting,
    update_a_task_dates,
    update_a_task_status,
    upsert_daily_log,
)
from ui.progress_plot import ProgressPlot


EVERYDAY_WEEKDAYS = "0,1,2,3,4,5,6"
WEEKDAY_LABELS = ["月", "火", "水", "木", "金", "土", "日"]
MORNING_CHECK_TIME_KEY = "morning_check_time"
NIGHT_LOG_TIME_KEY = "night_log_time"
B_EVENT_REMINDER_MINUTES_KEY = "b_event_reminder_minutes"
DAILY_GANTT_REMINDER_MINUTES_KEY = "daily_gantt_reminder_minutes"
DEFAULT_MORNING_CHECK_TIME = "08:00"
DEFAULT_NIGHT_LOG_TIME = "23:00"
DEFAULT_B_EVENT_REMINDER_MINUTES = 10
DEFAULT_DAILY_GANTT_REMINDER_MINUTES = 30
MAX_B_EVENT_REMINDER_MINUTES = 1440
MAX_DAILY_GANTT_REMINDER_MINUTES = 1440
EXPIRED_TASK_RESULTS_AFTER_DAYS = 7
TASK_SCALE_LABELS = {
    "weekly": "週単位",
    "monthly": "月単位",
    "yearly": "年単位",
    "other": "その他",
}


class DayView(QWidget):
    reminder_triggered = Signal(str)
    gantt_requested = Signal()

    def __init__(self, target_date: str | None = None) -> None:
        super().__init__()
        self.target_date = target_date or date.today().isoformat()
        self.reminder_targets: list[dict[str, str]] = []
        self.notified_reminder_keys: set[str] = set()
        self.notified_check_reminder_keys: set[str] = set()
        self.displayed_event_refs: list[tuple[str, int]] = []
        self.displayed_schedule_overview_refs: list[tuple[str, int]] = []
        self.displayed_delete_task_ids: list[int] = []
        self.displayed_routine_rule_ids: list[int] = []
        self.displayed_exception_ids: list[int] = []
        self.displayed_missing_log_refs: list[tuple[str, int]] = []
        self.displayed_expired_task_ids: list[int] = []
        self.displayed_duration_only_routine_ids: list[int] = []
        self.displayed_completed_task_ids: list[int] = []
        self.displayed_candidate_ids: list[int] = []
        self.displayed_daily_log_refs: list[tuple[int, int]] = []
        self.copied_candidate_id: int | None = None

        self.date_label = QLabel()
        self.target_date_input = QLineEdit(self.target_date)
        self.change_date_button = QPushButton("日付変更")
        self.refresh_button = QPushButton("再計算")
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.candidate_title_input = QLineEdit()
        self.candidate_memo_input = QLineEdit()
        self.candidate_category_input = QLineEdit()
        self.add_candidate_button = QPushButton("候補メモ追加")
        self.copy_candidate_to_task_button = QPushButton("選択候補をA追加フォームへコピー")
        self.task_title_input = QLineEdit()
        self.task_start_input = QLineEdit()
        self.task_deadline_input = QLineEdit()
        self.task_minutes_input = QLineEdit()
        self.task_scale_label_input = QComboBox()
        self.task_multi_stage_content_input = QLineEdit()
        self.task_stage_count_input = QSpinBox()
        self.task_stage_count_input.setRange(0, 100000)
        self.task_minutes_per_stage_input = QSpinBox()
        self.task_minutes_per_stage_input.setRange(0, 1000000)
        self.task_minutes_per_stage_input.setSuffix(" 分")
        self.task_estimated_stage_minutes_input = QSpinBox()
        self.task_estimated_stage_minutes_input.setRange(0, 100000000)
        self.task_estimated_stage_minutes_input.setSuffix(" 分")
        self.task_time_memo_preview = QLabel()
        self.task_time_memo_preview.setWordWrap(True)
        self.add_task_button = QPushButton("Aタスク追加")
        self.task_start_update_input = QLineEdit()
        self.task_deadline_update_input = QLineEdit()
        self.update_task_deadline_button = QPushButton("A日付更新")
        self.event_title_input = QLineEdit()
        self.event_start_input = QLineEdit()
        self.event_end_input = QLineEdit()
        self.event_remind_start_input = QCheckBox()
        self.event_remind_end_input = QCheckBox()
        self.event_note_input = QLineEdit()
        self.add_event_button = QPushButton("B予定追加")
        self.routine_mode_input = QComboBox()
        self.routine_title_input = QLineEdit()
        self.routine_start_input = QLineEdit()
        self.routine_end_input = QLineEdit()
        self.routine_duration_input = QLineEdit()
        self.routine_everyday_input = QCheckBox("毎日繰り返す")
        self.routine_weekly_input = QCheckBox("毎週繰り返す")
        self.routine_repeat_hint_label = QLabel()
        self.routine_everyday_hint_label = QLabel("毎日このCルールを適用")
        self.routine_weekly_hint_label = QLabel("選択した曜日に毎週適用")
        self.routine_weekday_inputs = [
            QCheckBox(weekday_label) for weekday_label in WEEKDAY_LABELS
        ]
        self.routine_remind_start_input = QCheckBox()
        self.routine_remind_end_input = QCheckBox()
        self.routine_note_input = QLineEdit()
        self.add_routine_button = QPushButton("Cルール追加")
        self.exception_title_input = QLineEdit()
        self.exception_start_input = QLineEdit(self.target_date)
        self.exception_end_input = QLineEdit(self.target_date)
        self.exception_note_input = QLineEdit()
        self.add_exception_button = QPushButton("例外日追加")
        self.log_task_input = QComboBox()
        self.log_date_input = QLineEdit(self.target_date)
        self.log_minutes_input = QLineEdit()
        self.log_reflection_input = QLineEdit()
        self.save_log_button = QPushButton("日次ログ保存")
        self.delete_task_button = QPushButton("選択Aタスク削除")
        self.delete_event_button = QPushButton("選択B/C予定削除")
        self.delete_duration_only_button = QPushButton("選択Cルール削除")
        self.delete_exception_button = QPushButton("選択例外日削除")
        self.delete_candidate_button = QPushButton("選択候補メモ削除")
        self.delete_daily_log_button = QPushButton("選択入力済みログ削除")
        self.daily_logs_summary_label = QLabel()
        self.daily_logs_summary_label.setWordWrap(True)
        self.record_zero_missing_log_button = QPushButton("0分として記録")
        self.mark_expired_task_completed_button = QPushButton("完了にする")
        self.mark_expired_task_incomplete_button = QPushButton("未完了にする")
        self.granularity_label = QLabel(f"計算粒度: {DEFAULT_GRANULARITY_MINUTES}分")
        self.reminder_summary_label = QLabel()
        self.reminder_summary_label.setWordWrap(True)
        self.reminder_summary_label.setText("現在のリマインド対象: 0件")
        self.morning_check_time_input = QLineEdit()
        self.night_log_time_input = QLineEdit()
        self.b_event_reminder_minutes_input = QSpinBox()
        self.b_event_reminder_minutes_input.setRange(
            1,
            MAX_B_EVENT_REMINDER_MINUTES,
        )
        self.b_event_reminder_minutes_input.setSuffix(" 分前")
        self.daily_gantt_reminder_minutes_input = QSpinBox()
        self.daily_gantt_reminder_minutes_input.setRange(
            1, MAX_DAILY_GANTT_REMINDER_MINUTES
        )
        self.daily_gantt_reminder_minutes_input.setSuffix(" 分ごと")
        self.save_check_times_button = QPushButton("通知設定を保存")
        self.capacity_summary_label = QLabel()
        self.capacity_summary_label.setWordWrap(True)
        self.expired_tasks_summary_label = QLabel()
        self.expired_tasks_summary_label.setWordWrap(True)
        self.result_expired_tasks_summary_label = QLabel(
            "想定時間を25%以上下回ったAタスクなし"
        )
        self.result_expired_tasks_summary_label.setWordWrap(True)
        self.result_overrun_tasks_summary_label = QLabel(
            "想定時間を25%以上超過したAタスクなし"
        )
        self.result_overrun_tasks_summary_label.setWordWrap(True)
        self.missing_logs_summary_label = QLabel()
        self.missing_logs_summary_label.setWordWrap(True)
        self.duration_only_summary_label = QLabel()
        self.exception_summary_label = QLabel("例外日なし")
        self.exception_summary_label.setWordWrap(True)
        self.schedule_start_input = QLineEdit(self.target_date)
        self.schedule_period_input = QComboBox()
        self.update_schedule_button = QPushButton("更新")
        self.delete_schedule_overview_item_button = QPushButton("選択予定削除")
        self.schedule_overview_summary_label = QLabel(
            "固定使用時間Cは時刻がないため予定一覧対象外です。"
        )
        self.schedule_overview_summary_label.setWordWrap(True)
        self.completed_tasks_summary_label = QLabel(
            "想定時間±25%以内の完了済みAタスクなし"
        )
        self.completed_tasks_summary_label.setWordWrap(True)
        self.delete_tasks_summary_label = QLabel()
        self.delete_tasks_summary_label.setWordWrap(True)
        self.progress_plot = ProgressPlot()
        self.dashboard_date_label = QLabel()
        self.dashboard_date_label.setStyleSheet(
            "font-size: 22px; font-weight: 700; color: white; "
            "background: #1D4ED8; padding: 8px 16px; border-radius: 7px;"
        )
        self.dashboard_plan_value = QLabel("0件")
        self.dashboard_events_value = QLabel("0件")
        self.dashboard_logs_value = QLabel("0分")
        self.dashboard_alerts_value = QLabel("なし")
        self.dashboard_alert_label = QLabel("注意事項はありません")
        self.dashboard_alert_label.setWordWrap(True)
        self.dashboard_gantt_button = QPushButton("日別ガントを編集")
        self.dashboard_log_button = QPushButton("実績ログを入力")
        self.dashboard_gantt_button.setStyleSheet(
            "QPushButton { background: #2563EB; color: white; font-weight: 700; "
            "padding: 8px 18px; border-radius: 6px; }"
        )
        self.dashboard_log_button.setStyleSheet(
            "QPushButton { background: #059669; color: white; font-weight: 700; "
            "padding: 8px 18px; border-radius: 6px; }"
        )
        self.input_guide_label = QLabel(
            "確認したい項目をクリックすると、ここに用途が表示されます。"
        )
        self.input_guide_label.setWordWrap(True)
        self.input_guide_label.setStyleSheet(
            "background: #EFF6FF; color: #1E3A8A; padding: 10px; "
            "border: 1px solid #93C5FD; border-radius: 6px;"
        )

        self.events_table = self._create_table(["ID", "種別", "タイトル", "開始", "終了", "メモ"])
        self.schedule_overview_table = self._create_table(
            ["日付", "開始", "終了", "種別", "タイトル", "繰り返し種別", "メモ"]
        )
        self.completed_tasks_table = self._create_table(
            ["ID", "タイトル", "開始日", "締切日", "総時間(分)", "残り(分)", "進捗"]
        )
        self.delete_tasks_table = self._create_table(
            ["ID", "タイトル", "開始日", "締切日", "総時間(分)", "残り(分)", "進捗"]
        )
        self.routine_rules_table = self._create_table(
            ["ID", "種別", "タイトル", "時間", "繰り返し", "メモ"]
        )
        self.exceptions_table = self._create_table(
            ["ID", "タイトル", "開始日", "終了日", "メモ"]
        )
        self.expired_tasks_table = self._create_table(
            ["タスク名", "締切", "総時間", "残り時間", "進捗"]
        )
        self.result_expired_tasks_table = self._create_table(
            ["タスク名", "締切", "総時間", "残り時間", "進捗"]
        )
        self.result_overrun_tasks_table = self._create_table(
            ["タスク名", "締切", "総時間", "実績時間", "進捗"]
        )
        self.missing_logs_table = self._create_table(["日付", "Aタスク名", "予定分数"])
        self.duration_only_table = self._create_table(["ID", "タイトル", "所要時間(分)", "メモ"])
        self.candidates_table = self._create_table(
            ["ID", "タイトル", "カテゴリ", "メモ", "A化済み", "作成日"]
        )
        self.daily_logs_table = self._create_table(
            ["ID", "日付", "Aタスク名", "実績時間(分)", "反省", "作成日"]
        )
        self.tasks_table = self._create_table(
            [
                "ID",
                "タイトル",
                "タスク分類",
                "開始",
                "締切",
                "総時間(分)",
                "残り(分)",
                "進捗",
                "進捗バー",
                "今日の推奨(分)",
                "備考",
            ]
        )
        self.allocations_table = self._create_table(
            ["開始", "終了", "タスク名", "分数"]
        )
        self.candidates_table.setColumnHidden(0, True)
        self.daily_logs_table.setColumnHidden(0, True)
        self.events_table.setColumnHidden(0, True)
        self.completed_tasks_table.setColumnHidden(0, True)
        self.delete_tasks_table.setColumnHidden(0, True)
        self.routine_rules_table.setColumnHidden(0, True)
        self.exceptions_table.setColumnHidden(0, True)
        self.tasks_table.setColumnHidden(0, True)
        self._set_table_minimum_heights()
        self._load_check_reminder_settings()
        self._sync_target_date_inputs()

        self._build_layout()
        self.change_date_button.clicked.connect(self.refresh)
        self.refresh_button.clicked.connect(self.refresh)
        self.add_candidate_button.clicked.connect(self.add_a_task_candidate)
        self.copy_candidate_to_task_button.clicked.connect(
            self.copy_selected_candidate_to_task_form
        )
        self.add_task_button.clicked.connect(self.add_a_task)
        self.task_scale_label_input.currentIndexChanged.connect(
            self._update_task_minutes_input
        )
        self.task_stage_count_input.valueChanged.connect(
            self._recalculate_task_stage_estimate
        )
        self.task_minutes_per_stage_input.valueChanged.connect(
            self._recalculate_task_stage_estimate
        )
        self.task_multi_stage_content_input.textChanged.connect(
            self._update_task_time_memo_preview
        )
        self.task_estimated_stage_minutes_input.valueChanged.connect(
            self._update_task_time_memo_preview
        )
        self.update_task_deadline_button.clicked.connect(
            self.update_selected_task_deadline
        )
        self.add_event_button.clicked.connect(self.add_b_event)
        self.add_routine_button.clicked.connect(self.add_routine_event)
        self.add_exception_button.clicked.connect(self.add_schedule_exception)
        self.update_schedule_button.clicked.connect(self.refresh_schedule_overview)
        self.routine_mode_input.currentIndexChanged.connect(self._update_routine_mode_inputs)
        self.routine_everyday_input.toggled.connect(self._on_routine_everyday_toggled)
        self.routine_weekly_input.toggled.connect(self._on_routine_weekly_toggled)
        for weekday_input in self.routine_weekday_inputs:
            weekday_input.toggled.connect(
                lambda _checked=False: self._update_routine_repeat_hint()
            )
        self.save_log_button.clicked.connect(self.save_daily_log)
        self.delete_candidate_button.clicked.connect(self.delete_selected_candidate)
        self.delete_daily_log_button.clicked.connect(self.delete_selected_daily_log)
        self.delete_task_button.clicked.connect(self.delete_selected_task)
        self.delete_exception_button.clicked.connect(self.delete_selected_schedule_exception)
        self.delete_schedule_overview_item_button.clicked.connect(
            self.delete_selected_schedule_overview_item
        )
        self.delete_event_button.clicked.connect(self.delete_selected_event)
        self.delete_duration_only_button.clicked.connect(
            self.delete_selected_duration_only_routine
        )
        self.record_zero_missing_log_button.clicked.connect(
            self.record_selected_missing_log_as_zero
        )
        self.mark_expired_task_completed_button.clicked.connect(
            self.mark_selected_expired_task_completed
        )
        self.mark_expired_task_incomplete_button.clicked.connect(
            self.mark_selected_expired_task_incomplete
        )
        self.save_check_times_button.clicked.connect(self.save_check_reminder_settings)
        self.dashboard_gantt_button.clicked.connect(self.gantt_requested.emit)
        self.dashboard_log_button.clicked.connect(self._open_daily_log_input)
        self._update_routine_mode_inputs()
        self._update_routine_repeat_hint()
        self._update_task_minutes_input()
        self.refresh()
        self.reminder_timer = QTimer(self)
        # 60秒間隔だと起動した秒によって対象の1分間を飛び越すため、30秒ごとに確認する。
        self.reminder_timer.setInterval(30_000)
        self.reminder_timer.timeout.connect(self.check_reminders)
        self.reminder_timer.start()

        self.date_check_timer = QTimer(self)
        self.date_check_timer.setInterval(30 * 60 * 1000)
        self.date_check_timer.timeout.connect(self.update_target_date_if_passed)
        self.date_check_timer.start()

    def _build_layout(self) -> None:
        root = QVBoxLayout(self)

        self.tabs = QTabWidget()
        self.today_tab = self._build_today_tab()
        self.task_detail_tab = self._build_task_detail_tab()
        self.results_tab = self._build_results_tab()
        self.schedule_tab = self._build_schedule_tab()
        self.edit_tab = self._build_edit_tab()
        self.settings_tab = self._build_settings_tab()
        self.tabs.addTab(self.today_tab, "今日の確認")
        self.tabs.addTab(self.task_detail_tab, "タスク詳細")
        self.tabs.addTab(self.results_tab, "実績")
        self.tabs.addTab(self.schedule_tab, "確認・削除")
        self.tabs.addTab(self.edit_tab, "入力")
        self.tabs.addTab(self.settings_tab, "設定")
        root.addWidget(self.tabs)
        root.addWidget(self._wrap_message())

    def _open_daily_log_input(self) -> None:
        self.tabs.setCurrentWidget(self.edit_tab)
        self.log_task_input.setFocus()

    def _build_edit_tab(self) -> QWidget:
        return self._build_scroll_tab(
            [
                self._build_input_guide(),
                self._build_add_task_form(),
                self._build_add_event_form(),
                self._build_add_routine_form(),
                self._build_add_exception_form(),
                self._build_daily_log_form(),
            ]
        )

    def _build_input_guide(self) -> QGroupBox:
        group = QGroupBox("入力項目ガイド（クリックして説明を表示）")
        layout = QVBoxLayout(group)
        buttons = QHBoxLayout()
        guide_items = [
            ("Aタスク", "a_task"),
            ("Bタスク", "b_task"),
            ("Cタスク", "c_task"),
            ("固定時刻", "fixed_time"),
            ("固定使用時間", "duration_only"),
            ("例外日", "exception_day"),
        ]
        for label, guide_key in guide_items:
            button = QPushButton(label)
            button.clicked.connect(
                lambda _checked=False, key=guide_key: self._show_input_guide(key)
            )
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addWidget(self.input_guide_label)
        return group

    def _show_input_guide(self, guide_key: str) -> None:
        descriptions = {
            "a_task": (
                "Aタスク：締切までに作業時間を確保して進めるタスクです。"
                "開始日・締切日・必要時間を登録し、日別ガントで実施時刻を割り当てます。"
            ),
            "b_task": (
                "Bタスク：会議や通院など、その日に一度だけ発生する固定予定です。"
                "開始日時と終了日時を指定し、その時間はAタスクを配置できません。"
            ),
            "c_task": (
                "Cタスク：睡眠・食事・通勤・家事など、繰り返し発生する生活ルールです。"
                "固定時刻または固定使用時間のどちらかで登録します。"
            ),
            "fixed_time": (
                "固定時刻：開始時刻と終了時刻が決まっているCタスクです。"
                "日別ガントに読み取り専用で表示され、その時間にはAタスクを配置できません。"
            ),
            "duration_only": (
                "固定使用時間：実施時刻は決めず、1日に必要な時間だけを確保するCタスクです。"
                "日別ガントには固定バーを出さず、実質作業可能時間から所要時間を差し引きます。"
            ),
            "exception_day": (
                "例外日：旅行・休暇・体調不良など、通常の予定作成や通知を行わない日です。"
                "開始日から終了日までを登録すると、その期間は通常のA/B/C計算から除外され、"
                "日単位ガント未入力の定期通知も行いません。"
            ),
        }
        self.input_guide_label.setText(descriptions.get(guide_key, ""))

    def _build_schedule_tab(self) -> QWidget:
        return self._build_scroll_tab(
            [
                self._build_schedule_controls(),
                self._wrap_delete_tasks_table(),
                self._wrap_exceptions_table(),
                self._wrap_schedule_overview_table(),
                self._wrap_routine_rules_table(),
            ]
        )

    def _build_results_tab(self) -> QWidget:
        return self._build_scroll_tab(
            [
                self._wrap_progress_plot(),
                self._wrap_result_overrun_tasks_table(),
                self._wrap_result_expired_tasks_table(),
                self._wrap_completed_tasks_table(),
            ]
        )

    def _wrap_progress_plot(self) -> QGroupBox:
        group = QGroupBox("Aタスクの想定時間に対する実績進捗分布")
        layout = QVBoxLayout(group)
        description = QLabel(
            "対象期間を終了したAタスクだけを表示します。"
            "各点はAタスクです。10%幅の進捗帯ごとに縦方向へ積み上げています。"
            "点にカーソルを合わせると、対象期間とタスク名を確認できます。"
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        layout.addWidget(self.progress_plot)
        return group

    def _build_settings_tab(self) -> QWidget:
        return self._build_scroll_tab(
            [
                self._build_add_candidate_form(),
                self._wrap_candidates_table(),
                self._wrap_reminder_settings(),
            ]
        )

    def _build_scroll_tab(self, widgets: list[QWidget]) -> QWidget:
        tab = QWidget()
        tab_layout = QVBoxLayout(tab)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        tab_layout.addWidget(scroll_area)

        content = QWidget()
        scroll_area.setWidget(content)
        content_layout = QVBoxLayout(content)

        for widget in widgets:
            content_layout.addWidget(widget)
        content_layout.addStretch(1)
        return tab

    def refresh(self) -> None:
        error = self._apply_target_date_from_input()
        if error:
            self.status_label.setText(error)
            return

        self.date_label.setText(f"日付: {self.target_date}")
        dashboard_date = date.fromisoformat(self.target_date)
        self.dashboard_date_label.setText(
            f"{dashboard_date.year}年{dashboard_date.month}月{dashboard_date.day}日"
            f"（{WEEKDAY_LABELS[dashboard_date.weekday()]}）"
        )

        try:
            exceptions_today = list_schedule_exceptions_for_date(self.target_date)
            all_exceptions = list_schedule_exceptions()
            excluded_a_dates = _exception_date_set(all_exceptions)
            if exceptions_today:
                events = []
                routine_events = []
                fixed_time_routines = []
                duration_only_routines = []
            else:
                events = [
                    dict(event, source="event")
                    for event in list_events_by_date(self.target_date)
                    if event["type"] == "B"
                ]
                routine_events = list_routine_events_for_date(self.target_date)
                fixed_time_routines = [
                    event for event in routine_events
                    if event.get("mode") == "fixed_time"
                ]
                duration_only_routines = [
                    event for event in routine_events
                    if event.get("mode") == "duration_only"
                ]
            scheduled_events = sorted(
                events + fixed_time_routines,
                key=lambda event: (str(event.get("start_dt", "")), _event_display_id(event)),
            )
            busy_blocks = build_busy_blocks(scheduled_events)
            free_blocks = [] if exceptions_today else build_free_blocks(self.target_date, busy_blocks)
            active_tasks = list_a_tasks()
            unfinished_active_tasks = _unfinished_tasks(active_tasks)
            completed_tasks = list_completed_a_tasks()
            routine_rules = list_routine_event_rules()
            candidates = list_a_task_candidates()
            daily_logs = list_daily_logs_by_date(self.target_date)
            expired_tasks, result_expired_tasks = _split_expired_tasks_for_results(
                list_expired_active_a_tasks(self.target_date),
                self.target_date,
            )
            result_expired_tasks = _tasks_at_least_25_percent_under_estimate(
                result_expired_tasks
            )
            result_overrun_tasks = _tasks_at_least_25_percent_over_estimate(
                active_tasks + completed_tasks
            )
            progress_plot_tasks = _tasks_past_target_period(
                active_tasks + completed_tasks,
                self.target_date,
            )
            tasks, loggable_tasks = _tasks_for_day(
                unfinished_active_tasks,
                self.target_date,
                is_exception_day=bool(exceptions_today),
            )
            tasks_with_targets = attach_daily_targets_to_tasks(
                tasks,
                today=self.target_date,
                excluded_dates=excluded_a_dates,
            )
            allocations = self._build_allocations_for_date(
                self.target_date, tasks
            )
            capacity_summary = build_capacity_summary(
                free_blocks=free_blocks,
                duration_only_events=duration_only_routines,
                tasks_with_targets=tasks_with_targets,
                allocations=allocations,
                today=self.target_date,
            )
            if exceptions_today:
                capacity_summary["schedule_exception_message"] = _format_exception_summary(
                    exceptions_today
                )
            missing_logs = self._build_missing_logs_for_previous_day(
                unfinished_active_tasks
            )
        except Exception as exc:
            self._clear_tables()
            self.status_label.setText(f"読み込みに失敗しました: {exc}")
            return

        self._set_events(scheduled_events)
        self._set_missing_logs(missing_logs)
        self._set_daily_logs(daily_logs)
        self._set_expired_tasks(expired_tasks)
        self._set_result_overrun_tasks(result_overrun_tasks)
        self.progress_plot.set_tasks(progress_plot_tasks)
        self._set_result_expired_tasks(result_expired_tasks)
        self._set_capacity_summary(capacity_summary)
        self._set_duration_only_routines(
            duration_only_routines,
            int(capacity_summary["floating_c_minutes"]),
        )
        self._set_completed_tasks(
            _tasks_within_25_percent_of_estimate(completed_tasks)
        )
        self._set_routine_rules(routine_rules)
        self._set_candidates(candidates)
        self._set_tasks(tasks_with_targets)
        self._set_allocations(allocations)
        self._set_log_task_options(loggable_tasks)
        self._set_reminder_targets(scheduled_events, allocations)
        self._set_dashboard_summary(
            scheduled_events=scheduled_events,
            allocations=allocations,
            daily_logs=daily_logs,
            missing_logs=missing_logs,
            expired_tasks=expired_tasks,
            capacity_summary=capacity_summary,
            exceptions_today=exceptions_today,
        )
        self.refresh_schedule_overview(set_status=False)
        capacity_status = " / 過密警告" if capacity_summary["is_over_capacity"] else ""
        self.status_label.setText(
            f"B/C予定 {len(scheduled_events)}件 / 固定使用時間C 合計 "
            f"{capacity_summary['floating_c_minutes']}分 / Aタスク {len(tasks)}件 / "
            f"候補 {len(candidates)}件 / "
            f"割当 {len(allocations)}件 / 入力済みログ {len(daily_logs)}件 / "
            f"未入力ログ {len(missing_logs)}件 / "
            f"期限超過A {len(expired_tasks)}件 / "
            f"想定時間25%以上超過A {len(result_overrun_tasks)}件 / "
            f"想定時間25%以上下回りA {len(result_expired_tasks)}件{capacity_status}"
        )

    def _apply_target_date_from_input(self) -> str | None:
        target_date = self.target_date_input.text().strip()
        if not target_date:
            return "対象日付を入力してください。"

        try:
            date.fromisoformat(target_date)
        except ValueError:
            return "対象日付はYYYY-MM-DD形式で入力してください。"

        if target_date != self.target_date:
            old_target_date = self.target_date
            self.target_date = target_date
            self._sync_target_date_inputs(old_target_date)

        return None

    def update_target_date_if_passed(self) -> None:
        current_date = date.today().isoformat()
        if not _has_date_passed(self.target_date, current_date):
            return

        old_target_date = self.target_date
        self.target_date = current_date
        self.target_date_input.setText(current_date)
        self._sync_target_date_inputs(old_target_date)
        self.refresh()
        self.status_label.setText(
            f"日付が変わったため、対象日付を{current_date}へ自動更新しました。"
        )

    def refresh_schedule_overview(
        self,
        checked: bool = False,
        *,
        set_status: bool = True,
    ) -> None:
        del checked
        start_text = self.schedule_start_input.text().strip()
        if not start_text:
            self._set_schedule_overview_error("予定確認の開始日を入力してください。")
            if set_status:
                self.status_label.setText("予定確認の開始日を入力してください。")
            return

        try:
            start_date = date.fromisoformat(start_text)
        except ValueError:
            self._set_schedule_overview_error("開始日はYYYY-MM-DD形式で入力してください。")
            if set_status:
                self.status_label.setText("開始日はYYYY-MM-DD形式で入力してください。")
            return

        period_days = int(self.schedule_period_input.currentData() or 7)
        if period_days not in (7, 14, 30):
            period_days = 7

        try:
            entries = self._build_schedule_overview_entries(start_date, period_days)
            filtered_tasks = _filter_items_overlapping_period(
                list_a_tasks(),
                start_date,
                period_days,
                item_start_key="start_date",
                item_end_key="deadline_date",
            )
            filtered_exceptions = _filter_items_overlapping_period(
                list_schedule_exceptions(),
                start_date,
                period_days,
                item_start_key="start_date",
                item_end_key="end_date",
            )
        except Exception as exc:
            message = f"予定一覧の読み込みに失敗しました: {exc}"
            self._set_schedule_overview_error(message)
            if set_status:
                self.status_label.setText(message)
            return

        self._set_schedule_overview(entries, start_text, period_days)
        self._set_delete_tasks(filtered_tasks)
        self._set_schedule_exceptions(filtered_exceptions)
        period_summary = f"{start_text}から{period_days}日分"
        self.delete_tasks_summary_label.setText(
            f"{period_summary}に期間が重なるAタスク: {len(filtered_tasks)}件"
        )
        self.exception_summary_label.setText(
            f"{period_summary}に期間が重なる例外日: {len(filtered_exceptions)}件"
        )
        if set_status:
            self.status_label.setText(
                f"表示を更新しました: {period_summary} / 予定 {len(entries)}件 / "
                f"Aタスク {len(filtered_tasks)}件 / 例外日 {len(filtered_exceptions)}件"
            )

    def add_a_task_candidate(self) -> None:
        title = self.candidate_title_input.text().strip()
        memo = self.candidate_memo_input.text().strip()
        category = self.candidate_category_input.text().strip()

        error = self._validate_candidate_input(title)
        if error:
            self.status_label.setText(error)
            return

        try:
            insert_a_task_candidate(
                title=title,
                memo=memo,
                category=category,
            )
        except Exception as exc:
            self.status_label.setText(f"Aタスク候補メモの保存に失敗しました: {exc}")
            return

        self._clear_candidate_inputs()
        self.refresh()
        self.status_label.setText("Aタスク候補メモを追加しました。")

    def copy_selected_candidate_to_task_form(self) -> None:
        candidate_id = self._selected_candidate_id()
        if candidate_id is None:
            self.status_label.setText("A追加フォームへコピーする候補を選択してください。")
            return

        row = self.candidates_table.currentRow()
        title_item = self.candidates_table.item(row, 1)
        title = title_item.text().strip() if title_item is not None else ""
        if not title:
            self.status_label.setText("候補タイトルを読み取れませんでした。")
            return

        self.task_title_input.setText(title)
        self.task_start_input.setText(self.target_date)
        other_index = self.task_scale_label_input.findData("other")
        if other_index >= 0:
            self.task_scale_label_input.setCurrentIndex(other_index)
        self.copied_candidate_id = candidate_id
        self.status_label.setText(
            "候補タイトルをAタスク追加フォームへコピーしました。締切日と必要時間を入力してください。"
        )

    def add_a_task(self) -> None:
        title = self.task_title_input.text().strip()
        start_date = self.task_start_input.text().strip()
        deadline_date = self.task_deadline_input.text().strip()
        total_minutes_text = self.task_minutes_input.text().strip()
        task_scale_label = str(self.task_scale_label_input.currentData())

        error = self._validate_a_task_input(
            title,
            start_date,
            deadline_date,
            total_minutes_text,
            task_scale_label,
        )
        if error:
            self.status_label.setText(error)
            return

        try:
            total_minutes = _task_total_minutes_for_input(
                task_scale_label, total_minutes_text
            )
            insert_a_task(
                title=title,
                start_date=start_date,
                deadline_date=deadline_date,
                total_minutes=total_minutes,
                task_scale_label=task_scale_label,
                multi_stage_content=self.task_multi_stage_content_input.text(),
                stage_count=self.task_stage_count_input.value(),
                minutes_per_stage=self.task_minutes_per_stage_input.value(),
                estimated_stage_minutes=self.task_estimated_stage_minutes_input.value(),
            )
        except Exception as exc:
            self.status_label.setText(f"Aタスクの保存に失敗しました: {exc}")
            return

        status_message = "Aタスクを追加しました。"
        if self.copied_candidate_id is not None:
            try:
                mark_a_task_candidate_converted(self.copied_candidate_id)
                status_message = "Aタスクを追加し、候補メモをA化済みにしました。"
            except Exception as exc:
                status_message = f"Aタスクを追加しましたが、候補メモの更新に失敗しました: {exc}"

        self.copied_candidate_id = None
        self.task_title_input.clear()
        self.task_start_input.setText(self.target_date)
        self.task_deadline_input.setText(self.target_date)
        self.task_minutes_input.clear()
        self.task_multi_stage_content_input.clear()
        self.task_stage_count_input.setValue(0)
        self.task_minutes_per_stage_input.setValue(0)
        self.task_estimated_stage_minutes_input.setValue(0)
        self.task_scale_label_input.setCurrentIndex(
            max(self.task_scale_label_input.findData("other"), 0)
        )
        self.refresh()
        self.status_label.setText(status_message)

    def update_selected_task_deadline(self) -> None:
        a_task_id = self._selected_row_id(self.tasks_table)
        new_start_date = self.task_start_update_input.text().strip()
        new_deadline_date = self.task_deadline_update_input.text().strip()

        error = self._validate_task_date_update_input(
            a_task_id,
            new_start_date,
            new_deadline_date,
        )
        if error:
            self.status_label.setText(error)
            return

        answer = QMessageBox.warning(
            self,
            "Aタスク日付更新の確認",
            "基本的にAタスクの日付を更新することは許されていません。"
            "本当に更新してよろしいですか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.status_label.setText("Aタスクの日付更新をキャンセルしました。")
            return

        try:
            update_a_task_dates(
                a_task_id=int(a_task_id),
                new_start_date=new_start_date or None,
                new_deadline_date=new_deadline_date or None,
            )
        except Exception as exc:
            self.status_label.setText(f"A日付の更新に失敗しました: {exc}")
            return

        self.task_start_update_input.clear()
        self.task_deadline_update_input.clear()
        self.refresh()
        updated_dates = []
        if new_start_date:
            updated_dates.append(f"開始日 {new_start_date}")
        if new_deadline_date:
            updated_dates.append(f"締切日 {new_deadline_date}")
        self.status_label.setText("A日付を更新しました: " + " / ".join(updated_dates))

    def add_b_event(self) -> None:
        title = self.event_title_input.text().strip()
        start_dt = self.event_start_input.text().strip()
        end_dt = self.event_end_input.text().strip()
        note = self.event_note_input.text().strip()

        error = self._validate_b_event_input(title, start_dt, end_dt, note)
        if error:
            self.status_label.setText(error)
            return

        try:
            insert_event(
                event_type="B",
                title=title,
                start_dt=start_dt,
                end_dt=end_dt,
                remind_start=int(self.event_remind_start_input.isChecked()),
                remind_end=int(self.event_remind_end_input.isChecked()),
                note=note,
            )
        except Exception as exc:
            self.status_label.setText(f"B予定の保存に失敗しました: {exc}")
            return

        self._clear_event_inputs()
        self.refresh()
        self.status_label.setText("B予定を追加しました。")

    def add_routine_event(self) -> None:
        mode = str(self.routine_mode_input.currentData())
        title = self.routine_title_input.text().strip()
        start_time = self.routine_start_input.text().strip()
        end_time = self.routine_end_input.text().strip()
        duration_minutes_text = self.routine_duration_input.text().strip()
        note = self.routine_note_input.text().strip()

        error = self._validate_routine_event_input(
            title=title,
            mode=mode,
            start_time=start_time,
            end_time=end_time,
            duration_minutes_text=duration_minutes_text,
        )
        if error:
            self.status_label.setText(error)
            return

        repeat_error = self._validate_routine_repeat_setting()
        if repeat_error:
            self.status_label.setText(repeat_error)
            return

        duration_minutes = (
            int(duration_minutes_text)
            if mode == "duration_only"
            else None
        )
        weekdays = self._routine_weekdays_from_repeat_setting()

        try:
            insert_routine_event(
                title=title,
                mode=mode,
                start_time=start_time if mode == "fixed_time" else None,
                end_time=end_time if mode == "fixed_time" else None,
                duration_minutes=duration_minutes,
                weekdays=weekdays,
                remind_start=int(self.routine_remind_start_input.isChecked()),
                remind_end=int(self.routine_remind_end_input.isChecked()),
                note=note,
            )
        except Exception as exc:
            self.status_label.setText(f"Cルールの保存に失敗しました: {exc}")
            return

        self._clear_routine_inputs()
        self.refresh()
        self.status_label.setText("Cルールを追加しました。")

    def add_schedule_exception(self) -> None:
        title = self.exception_title_input.text().strip()
        start_date = self.exception_start_input.text().strip()
        end_date = self.exception_end_input.text().strip()
        note = self.exception_note_input.text().strip()

        error = self._validate_schedule_exception_input(start_date, end_date)
        if error:
            self.status_label.setText(error)
            return

        try:
            insert_schedule_exception(
                title=title,
                start_date=start_date,
                end_date=end_date,
                note=note,
            )
        except Exception as exc:
            self.status_label.setText(f"例外日の保存に失敗しました: {exc}")
            return

        self._clear_exception_inputs()
        self.refresh()
        self.status_label.setText("例外日を追加しました。")

    def save_daily_log(self) -> None:
        a_task_id = self.log_task_input.currentData()
        log_date = self.log_date_input.text().strip()
        actual_minutes_text = self.log_minutes_input.text().strip()
        reflection = self.log_reflection_input.text().strip()

        error = self._validate_daily_log_input(
            a_task_id,
            log_date,
            actual_minutes_text,
            reflection,
        )
        if error:
            self.status_label.setText(error)
            return

        try:
            actual_minutes = int(actual_minutes_text)
            upsert_daily_log(
                log_date=log_date,
                a_task_id=int(a_task_id),
                actual_minutes=actual_minutes,
                reflection=reflection,
            )
            recompute_remaining_minutes(int(a_task_id))
        except Exception as exc:
            self.status_label.setText(f"日次ログの保存に失敗しました: {exc}")
            return

        self._clear_daily_log_inputs()
        self.refresh()
        self.status_label.setText("日次ログを保存しました。")

    def record_selected_missing_log_as_zero(self) -> None:
        missing_log_ref = self._selected_missing_log_ref()
        if missing_log_ref is None:
            self.status_label.setText("0分として記録する未入力ログを選択してください。")
            return

        log_date, a_task_id = missing_log_ref
        try:
            upsert_daily_log(
                log_date=log_date,
                a_task_id=a_task_id,
                actual_minutes=0,
                reflection="未実施",
            )
            recompute_remaining_minutes(a_task_id)
        except Exception as exc:
            self.status_label.setText(f"0分ログの保存に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("0分ログを記録しました。")

    def mark_selected_expired_task_completed(self) -> None:
        self._update_selected_expired_task_status("completed", "完了")

    def mark_selected_expired_task_incomplete(self) -> None:
        self._update_selected_expired_task_status("incomplete", "未完了")

    def _update_selected_expired_task_status(self, status: str, label: str) -> None:
        a_task_id = self._selected_expired_task_id()
        if a_task_id is None:
            self.status_label.setText("期限超過Aタスクを選択してください。")
            return

        try:
            update_a_task_status(a_task_id, status)
        except Exception as exc:
            self.status_label.setText(f"期限超過Aタスクの更新に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText(f"期限超過Aタスクを{label}にしました。")

    def delete_selected_task(self) -> None:
        a_task_id = self._selected_delete_task_id()
        if a_task_id is None:
            self.status_label.setText("削除するAタスクを選択してください。")
            return

        if not self._confirm_delete("選択したAタスク"):
            return

        try:
            delete_a_task(a_task_id)
        except Exception as exc:
            self.status_label.setText(f"Aタスクの削除に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("Aタスクを削除しました。")

    def delete_selected_schedule_exception(self) -> None:
        exception_id = self._selected_exception_id()
        if exception_id is None:
            self.status_label.setText("削除する例外日を選択してください。")
            return

        if not self._confirm_delete("選択した例外日"):
            return

        try:
            delete_schedule_exception(exception_id)
        except Exception as exc:
            self.status_label.setText(f"例外日の削除に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("例外日を削除しました。")

    def delete_selected_candidate(self) -> None:
        candidate_id = self._selected_candidate_id()
        if candidate_id is None:
            self.status_label.setText("削除するAタスク候補メモを選択してください。")
            return

        if not self._confirm_delete("選択したAタスク候補メモ"):
            return

        try:
            delete_a_task_candidate(candidate_id)
        except Exception as exc:
            self.status_label.setText(f"Aタスク候補メモの削除に失敗しました: {exc}")
            return

        if self.copied_candidate_id == candidate_id:
            self.copied_candidate_id = None
 
        self.refresh()
        self.status_label.setText("Aタスク候補メモを削除しました。")

    def delete_selected_daily_log(self) -> None:
        daily_log_ref = self._selected_daily_log_ref()
        if daily_log_ref is None:
            self.status_label.setText("削除する入力済みAログを選択してください。")
            return

        log_id, a_task_id = daily_log_ref

        if not self._confirm_delete("選択した入力済みAログ"):
            return

        try:
            a_task_id = delete_daily_log_by_id(log_id)
            recompute_remaining_minutes(a_task_id)
        except Exception as exc:
            self.status_label.setText(f"入力済みAログの削除に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("入力済みAログを削除しました。")

    def delete_selected_event(self) -> None:
        event_ref = self._selected_event_ref()
        if event_ref is None:
            self.status_label.setText("削除するB/C予定を選択してください。")
            return

        source, item_id = event_ref
        target = "選択したCルール" if source == "routine" else "選択したB予定"
        if not self._confirm_delete(target):
            return

        try:
            if source == "routine":
                delete_routine_event(item_id)
            else:
                delete_event(item_id)
        except Exception as exc:
            self.status_label.setText(f"B/C予定の削除に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("B/C予定を削除しました。")

    def delete_selected_schedule_overview_item(self) -> None:
        event_ref = self._selected_schedule_overview_ref()
        if event_ref is None:
            self.status_label.setText("予定一覧から削除する予定を選択してください。")
            return

        source, item_id = event_ref
        target = "選択した毎週の固定時刻C" if source == "routine" else "選択したB予定"
        if not self._confirm_delete(target):
            return

        try:
            if source == "routine":
                delete_routine_event(item_id)
            else:
                delete_event(item_id)
        except Exception as exc:
            self.status_label.setText(f"予定一覧の予定削除に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("予定一覧から予定を削除しました。")

    def delete_selected_duration_only_routine(self) -> None:
        routine_id = self._selected_routine_rule_id()
        if routine_id is None:
            self.status_label.setText("削除するCルールを選択してください。")
            return

        if not self._confirm_delete("選択したCルール"):
            return

        try:
            delete_routine_event(routine_id)
        except Exception as exc:
            self.status_label.setText(f"Cルールの削除に失敗しました: {exc}")
            return

        self.refresh()
        self.status_label.setText("Cルールを削除しました。")

    def check_reminders(self) -> None:
        now = datetime.now()
        current_date = now.date().isoformat()
        current_time = now.strftime("%H:%M")
        current_minute = now.strftime("%Y-%m-%dT%H:%M")
        messages = []

        check_reminders = [
            (
                "morning",
                self.morning_check_time,
                "今日の予定を確認してください",
            ),
            (
                "night",
                self.night_log_time,
                "今日のAログを入力してください",
            ),
        ]
        for reminder_type, reminder_time, message in check_reminders:
            if current_time != reminder_time:
                continue

            key = f"{current_date}:{reminder_type}"
            if key in self.notified_check_reminder_keys:
                continue

            self.notified_check_reminder_keys.add(key)
            messages.append(message)

        try:
            has_daily_gantt = bool(list_daily_task_allocations(current_date))
            is_exception_day = bool(
                list_schedule_exceptions_for_date(current_date)
            )
            if _should_remind_missing_daily_gantt(
                now,
                self.daily_gantt_reminder_minutes,
                has_daily_gantt=has_daily_gantt,
                is_exception_day=is_exception_day,
            ):
                key = f"{current_date}:missing-daily-gantt:{current_time}"
                if key not in self.notified_check_reminder_keys:
                    self.notified_check_reminder_keys.add(key)
                    messages.append(
                        "今日の日単位ガントチャートを入力してください"
                    )
        except Exception as exc:
            self.status_label.setText(f"日別ガント通知の確認に失敗しました: {exc}")

        try:
            reminder_targets = self._load_reminder_targets_for_date(current_date)
            # 翌日未明のB/C予定は「n分前」が前日に入ることがある。
            next_date = (
                date.fromisoformat(current_date) + timedelta(days=1)
            ).isoformat()
            reminder_targets.extend(
                self._load_reminder_targets_for_date(next_date)
            )
        except Exception as exc:
            self.status_label.setText(f"リマインドの読み込みに失敗しました: {exc}")
            reminder_targets = []

        for target in reminder_targets:
            if target["start_minute"] != current_minute:
                continue
            if target["key"] in self.notified_reminder_keys:
                continue

            self.notified_reminder_keys.add(target["key"])
            messages.append(target["message"])

        if messages:
            message = " / ".join(messages)
            self.status_label.setText("リマインド: " + message)
            self.reminder_triggered.emit(message)

    def save_check_reminder_settings(self) -> None:
        morning_time = _normalize_hhmm(self.morning_check_time_input.text())
        night_time = _normalize_hhmm(self.night_log_time_input.text())
        b_event_reminder_minutes = self.b_event_reminder_minutes_input.value()
        daily_gantt_reminder_minutes = (
            self.daily_gantt_reminder_minutes_input.value()
        )

        if morning_time is None:
            self.status_label.setText("朝の予定確認時刻はHH:MM形式で入力してください。")
            return
        if night_time is None:
            self.status_label.setText("夜のログ入力確認時刻はHH:MM形式で入力してください。")
            return

        try:
            set_setting(MORNING_CHECK_TIME_KEY, morning_time)
            set_setting(NIGHT_LOG_TIME_KEY, night_time)
            set_setting(
                B_EVENT_REMINDER_MINUTES_KEY,
                str(b_event_reminder_minutes),
            )
            set_setting(
                DAILY_GANTT_REMINDER_MINUTES_KEY,
                str(daily_gantt_reminder_minutes),
            )
        except Exception as exc:
            self.status_label.setText(f"通知設定の保存に失敗しました: {exc}")
            return

        self.morning_check_time = morning_time
        self.night_log_time = night_time
        self.b_event_reminder_minutes = b_event_reminder_minutes
        self.daily_gantt_reminder_minutes = daily_gantt_reminder_minutes
        self.morning_check_time_input.setText(morning_time)
        self.night_log_time_input.setText(night_time)
        self._update_reminder_summary()
        self.refresh()
        self.status_label.setText("通知設定を保存しました。")

    def _build_date_controls(self) -> QGroupBox:
        group = QGroupBox("今日のダッシュボード")
        layout = QHBoxLayout(group)
        layout.addWidget(self.dashboard_date_label)
        layout.addStretch(1)
        layout.addWidget(QLabel("対象日付"))
        layout.addWidget(self.target_date_input)
        layout.addWidget(self.change_date_button)
        layout.addWidget(self.refresh_button)
        return group

    def _build_schedule_controls(self) -> QGroupBox:
        group = QGroupBox("表示条件")
        layout = QHBoxLayout(group)

        self.schedule_start_input.setPlaceholderText("YYYY-MM-DD")
        if self.schedule_period_input.count() == 0:
            self.schedule_period_input.addItem("7日", 7)
            self.schedule_period_input.addItem("14日", 14)
            self.schedule_period_input.addItem("30日", 30)

        layout.addWidget(QLabel("開始日"))
        layout.addWidget(self.schedule_start_input)
        layout.addWidget(QLabel("表示期間"))
        layout.addWidget(self.schedule_period_input)
        layout.addWidget(self.update_schedule_button)
        layout.addStretch(1)
        return group

    def _wrap_schedule_overview_table(self) -> QGroupBox:
        group = QGroupBox("予定一覧")
        layout = QVBoxLayout(group)
        layout.addWidget(self.schedule_overview_summary_label)
        layout.addWidget(self.schedule_overview_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.delete_schedule_overview_item_button)
        layout.addLayout(actions)
        return group

    def _wrap_completed_tasks_table(self) -> QGroupBox:
        group = QGroupBox("想定時間±25%以内の完了済みAタスク")
        layout = QVBoxLayout(group)
        layout.addWidget(self.completed_tasks_summary_label)
        layout.addWidget(self.completed_tasks_table)
        return group

    def _wrap_result_expired_tasks_table(self) -> QGroupBox:
        group = QGroupBox("想定時間を25%以上下回ったAタスク")
        layout = QVBoxLayout(group)
        layout.addWidget(self.result_expired_tasks_summary_label)
        layout.addWidget(self.result_expired_tasks_table)
        return group

    def _wrap_result_overrun_tasks_table(self) -> QGroupBox:
        group = QGroupBox("想定時間を25%以上超過したAタスク")
        layout = QVBoxLayout(group)
        layout.addWidget(self.result_overrun_tasks_summary_label)
        layout.addWidget(self.result_overrun_tasks_table)
        return group

    def _build_add_candidate_form(self) -> QGroupBox:
        group = QGroupBox("Aタスク候補メモ追加")
        form = QFormLayout(group)

        self.candidate_title_input.setPlaceholderText("例: 論文整理をAタスク化するか検討")
        self.candidate_memo_input.setPlaceholderText("例: 週末に必要時間を見積もる")
        self.candidate_category_input.setPlaceholderText("例: 研究")

        form.addRow("タイトル", self.candidate_title_input)
        form.addRow("メモ", self.candidate_memo_input)
        form.addRow("想定カテゴリ", self.candidate_category_input)
        form.addRow(self.add_candidate_button)
        return group

    def _build_add_task_form(self) -> QGroupBox:
        group = QGroupBox("Aタスク追加")
        form = QFormLayout(group)

        self.task_title_input.setPlaceholderText("例: レポート作成")
        self.task_start_input.setPlaceholderText("YYYY-MM-DD")
        self.task_deadline_input.setPlaceholderText("YYYY-MM-DD")
        self.task_minutes_input.setPlaceholderText("例: 120")
        if self.task_scale_label_input.count() == 0:
            self.task_scale_label_input.addItem("週単位タスク", "weekly")
            self.task_scale_label_input.addItem("月単位タスク", "monthly")
            self.task_scale_label_input.addItem("年単位タスク", "yearly")
            self.task_scale_label_input.addItem("その他", "other")
            self.task_scale_label_input.setCurrentIndex(
                self.task_scale_label_input.findData("other")
            )

        form.addRow("タイトル", self.task_title_input)
        form.addRow("タスク分類", self.task_scale_label_input)
        form.addRow("開始日 YYYY-MM-DD", self.task_start_input)
        form.addRow("締切日", self.task_deadline_input)
        form.addRow("必要時間(分)", self.task_minutes_input)
        self.task_multi_stage_content_input.setPlaceholderText("例: 調査、構成、執筆、校正")
        self.task_time_memo_preview.setStyleSheet(
            "color: #475569; background: #F8FAFC; border: 1px solid #CBD5E1; "
            "border-radius: 5px; padding: 6px;"
        )
        form.addRow("複数工程内容", self.task_multi_stage_content_input)
        form.addRow("工程数", self.task_stage_count_input)
        form.addRow("1工程あたり時間", self.task_minutes_per_stage_input)
        form.addRow("総工程目安時間", self.task_estimated_stage_minutes_input)
        form.addRow("時間設定メモ", self.task_time_memo_preview)
        self._update_task_time_memo_preview()
        form.addRow(self.add_task_button)
        return group

    def _recalculate_task_stage_estimate(self, *_args) -> None:
        estimate = (
            self.task_stage_count_input.value()
            * self.task_minutes_per_stage_input.value()
        )
        self.task_estimated_stage_minutes_input.setValue(estimate)
        self._update_task_time_memo_preview()

    def _update_task_time_memo_preview(self, *_args) -> None:
        self.task_time_memo_preview.setText(
            "複数工程内容: "
            f"{self.task_multi_stage_content_input.text().strip()}\n"
            f"工程数: {self.task_stage_count_input.value()}\n"
            f"1工程辺り時間: {self.task_minutes_per_stage_input.value()}分\n"
            f"総工程目安時間: {self.task_estimated_stage_minutes_input.value()}分"
        )

    def _update_task_minutes_input(self, *_args) -> None:
        is_yearly = self.task_scale_label_input.currentData() == "yearly"
        self.task_minutes_input.setEnabled(not is_yearly)
        if is_yearly:
            self.task_minutes_input.clear()
            self.task_minutes_input.setPlaceholderText("年単位タスクでは入力不要")
        else:
            self.task_minutes_input.setPlaceholderText("例: 120")

    def _build_update_task_dates_form(self) -> QGroupBox:
        group = QGroupBox("Aタスク日付更新")
        form = QFormLayout(group)

        self.task_start_update_input.setPlaceholderText("YYYY-MM-DD")
        self.task_deadline_update_input.setPlaceholderText("YYYY-MM-DD")

        form.addRow("新しい開始日", self.task_start_update_input)
        form.addRow("新しい締切日", self.task_deadline_update_input)
        form.addRow(self.update_task_deadline_button)
        return group

    def _build_add_event_form(self) -> QGroupBox:
        group = QGroupBox("B予定追加")
        form = QFormLayout(group)

        self.event_title_input.setPlaceholderText("例: ゼミ")
        self.event_start_input.setPlaceholderText("YYYY-MM-DDTHH:MM:SS")
        self.event_end_input.setPlaceholderText("YYYY-MM-DDTHH:MM:SS")
        self.event_note_input.setPlaceholderText("例: 研究室")

        form.addRow("タイトル", self.event_title_input)
        form.addRow("開始日時", self.event_start_input)
        form.addRow("終了日時", self.event_end_input)
        form.addRow("開始リマインド", self.event_remind_start_input)
        form.addRow("終了リマインド", self.event_remind_end_input)
        form.addRow("メモ", self.event_note_input)
        form.addRow(self.add_event_button)
        return group

    def _build_add_routine_form(self) -> QGroupBox:
        group = QGroupBox("Cルール追加")
        form = QFormLayout(group)

        self.routine_mode_input.addItem("固定時刻", "fixed_time")
        self.routine_mode_input.addItem("固定使用時間", "duration_only")
        self.routine_title_input.setPlaceholderText("例: 睡眠")
        self.routine_start_input.setPlaceholderText("HH:MM")
        self.routine_end_input.setPlaceholderText("HH:MM")
        self.routine_duration_input.setPlaceholderText("例: 45")
        self.routine_note_input.setPlaceholderText("例: 毎日")
        self.routine_everyday_input.setChecked(True)
        self.routine_weekly_input.setChecked(False)
        self._clear_routine_weekday_inputs()
        self._set_routine_weekday_inputs_enabled(False)
        self.routine_repeat_hint_label.setWordWrap(True)
        self.routine_everyday_hint_label.setWordWrap(True)
        self.routine_weekly_hint_label.setWordWrap(True)

        repeat_widget = QWidget()
        repeat_layout = QVBoxLayout(repeat_widget)
        repeat_layout.setContentsMargins(0, 0, 0, 0)

        everyday_row = QWidget()
        everyday_layout = QHBoxLayout(everyday_row)
        everyday_layout.setContentsMargins(0, 0, 0, 0)
        everyday_layout.addWidget(self.routine_everyday_input)
        everyday_layout.addWidget(self.routine_everyday_hint_label)
        everyday_layout.addStretch(1)

        weekly_row = QWidget()
        weekly_layout = QHBoxLayout(weekly_row)
        weekly_layout.setContentsMargins(0, 0, 0, 0)
        weekly_layout.addWidget(self.routine_weekly_input)
        weekly_layout.addWidget(self.routine_weekly_hint_label)
        weekly_layout.addStretch(1)

        weekday_row = QWidget()
        weekday_layout = QHBoxLayout(weekday_row)
        weekday_layout.setContentsMargins(16, 0, 0, 0)
        for weekday_input in self.routine_weekday_inputs:
            weekday_layout.addWidget(weekday_input)
        weekday_layout.addStretch(1)

        repeat_layout.addWidget(everyday_row)
        repeat_layout.addWidget(weekly_row)
        repeat_layout.addWidget(weekday_row)
        repeat_layout.addWidget(self.routine_repeat_hint_label)

        form.addRow("使用時間の指定方法", self.routine_mode_input)
        form.addRow("タイトル", self.routine_title_input)
        form.addRow("開始時刻", self.routine_start_input)
        form.addRow("終了時刻", self.routine_end_input)
        form.addRow("所要時間(分)", self.routine_duration_input)
        form.addRow("繰り返し", repeat_widget)
        form.addRow("開始リマインド", self.routine_remind_start_input)
        form.addRow("終了リマインド", self.routine_remind_end_input)
        form.addRow("メモ", self.routine_note_input)
        form.addRow(self.add_routine_button)
        return group

    def _build_add_exception_form(self) -> QGroupBox:
        group = QGroupBox("例外日追加")
        form = QFormLayout(group)

        explanation = QLabel(
            "旅行・休暇・体調不良など、通常の予定作成や通知を行わない期間を登録します。"
            "登録期間は通常のA/B/C計算から除外されます。"
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet("color: #475569; padding: 2px 0 6px 0;")

        self.exception_title_input.setPlaceholderText("例: 旅行")
        self.exception_start_input.setPlaceholderText("YYYY-MM-DD")
        self.exception_end_input.setPlaceholderText("YYYY-MM-DD")
        self.exception_note_input.setPlaceholderText("例: 通常のA/B/C計算から外す")

        form.addRow(explanation)
        form.addRow("タイトル", self.exception_title_input)
        form.addRow("開始日", self.exception_start_input)
        form.addRow("終了日", self.exception_end_input)
        form.addRow("メモ", self.exception_note_input)
        form.addRow(self.add_exception_button)
        return group

    def _build_daily_log_form(self) -> QGroupBox:
        group = QGroupBox("日次ログ入力")
        form = QFormLayout(group)

        self.log_date_input.setPlaceholderText("YYYY-MM-DD")
        self.log_minutes_input.setPlaceholderText("例: 45")
        self.log_reflection_input.setPlaceholderText("例: 集中できた")

        form.addRow("Aタスク", self.log_task_input)
        form.addRow("ログ日付", self.log_date_input)
        form.addRow("実績時間(分)", self.log_minutes_input)
        form.addRow("反省", self.log_reflection_input)
        form.addRow(self.save_log_button)
        return group

    def _create_table(self, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        return table

    def _set_table_minimum_heights(self) -> None:
        self.events_table.setMinimumHeight(210)
        self.schedule_overview_table.setMinimumHeight(360)
        self.completed_tasks_table.setMinimumHeight(150)
        self.delete_tasks_table.setMinimumHeight(180)
        self.routine_rules_table.setMinimumHeight(150)
        self.exceptions_table.setMinimumHeight(120)
        self.expired_tasks_table.setMinimumHeight(90)
        self.expired_tasks_table.setMaximumHeight(110)
        self.result_expired_tasks_table.setMinimumHeight(150)
        self.result_overrun_tasks_table.setMinimumHeight(150)
        self.missing_logs_table.setMinimumHeight(90)
        self.missing_logs_table.setMaximumHeight(110)
        self.duration_only_table.setMinimumHeight(120)
        self.candidates_table.setMinimumHeight(150)
        self.tasks_table.setMinimumHeight(190)
        self.allocations_table.setMinimumHeight(210)
        self.allocations_table.setMaximumHeight(260)

    def _wrap_table(
        self,
        title: str,
        table: QTableWidget,
        action_button: QPushButton | None = None,
    ) -> QGroupBox:
        group = QGroupBox(title)
        layout = QVBoxLayout(group)
        layout.addWidget(table)
        if action_button is not None:
            actions = QHBoxLayout()
            actions.addStretch(1)
            actions.addWidget(action_button)
            layout.addLayout(actions)
        return group

    def _wrap_capacity_summary(self) -> QGroupBox:
        group = QGroupBox("今日の状態サマリー")
        layout = QVBoxLayout(group)
        layout.addWidget(self.granularity_label)
        layout.addWidget(self.capacity_summary_label)
        return group

    def _wrap_expired_tasks(self) -> QGroupBox:
        group = QGroupBox("期限超過Aタスク")
        layout = QVBoxLayout(group)
        layout.addWidget(self.expired_tasks_summary_label)
        layout.addWidget(self.expired_tasks_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.mark_expired_task_completed_button)
        actions.addWidget(self.mark_expired_task_incomplete_button)
        layout.addLayout(actions)
        return group

    def _wrap_missing_logs(self) -> QGroupBox:
        group = QGroupBox("前日の未入力ログ")
        layout = QVBoxLayout(group)
        layout.addWidget(self.missing_logs_summary_label)
        layout.addWidget(self.missing_logs_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.record_zero_missing_log_button)
        layout.addLayout(actions)
        return group
    
    def _wrap_daily_logs(self) -> QGroupBox:
        group = QGroupBox("今日の入力済みAログ")
        layout = QVBoxLayout(group)
        layout.addWidget(self.daily_logs_summary_label)
        layout.addWidget(self.daily_logs_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.delete_daily_log_button)
        layout.addLayout(actions)

        return group
    
    def _build_today_tab(self) -> QWidget:
        tab = QWidget()
        root = QVBoxLayout(tab)
        root.addWidget(self._build_date_controls())

        summary_row = QHBoxLayout()
        summary_row.addWidget(
            self._dashboard_card("Aタスク割当", self.dashboard_plan_value, "#2563EB")
        )
        summary_row.addWidget(
            self._dashboard_card("固定予定", self.dashboard_events_value, "#7C3AED")
        )
        summary_row.addWidget(
            self._dashboard_card("今日の実績", self.dashboard_logs_value, "#059669")
        )
        summary_row.addWidget(
            self._dashboard_card("要確認", self.dashboard_alerts_value, "#D97706")
        )
        root.addLayout(summary_row)

        action_row = QHBoxLayout()
        action_row.addWidget(self.dashboard_gantt_button)
        action_row.addWidget(self.dashboard_log_button)
        action_row.addStretch(1)
        root.addLayout(action_row)

        alert_group = QGroupBox("今日の注意事項")
        alert_layout = QVBoxLayout(alert_group)
        alert_layout.addWidget(self.dashboard_alert_label)
        root.addWidget(alert_group)

        schedule_row = QHBoxLayout()
        schedule_row.addWidget(
            self._wrap_table("Aタスクの時間割", self.allocations_table), 1
        )
        schedule_row.addWidget(
                self._wrap_table("B予定・固定時刻C", self.events_table), 1
        )
        root.addLayout(schedule_row, 1)
        return tab

    def _build_task_detail_tab(self) -> QWidget:
        return self._build_scroll_tab(
            [
                self._wrap_capacity_summary(),
                self._wrap_missing_logs(),
                self._wrap_daily_logs(),
                self._wrap_expired_tasks(),
                self._wrap_table("今日のAタスク", self.tasks_table),
                self._build_update_task_dates_form(),
                self._wrap_duration_only_table(),
            ]
        )

    @staticmethod
    def _dashboard_card(title: str, value_label: QLabel, accent: str) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: white; border: 1px solid #CBD5E1; "
            f"border-left: 5px solid {accent}; border-radius: 7px; }}"
        )
        layout = QVBoxLayout(card)
        title_label = QLabel(title)
        title_label.setStyleSheet("color: #64748B; font-weight: 600; border: none;")
        value_label.setStyleSheet(
            "font-size: 20px; font-weight: 700; color: #0F172A; border: none;"
        )
        layout.addWidget(title_label)
        layout.addWidget(value_label)
        return card

    def _wrap_duration_only_table(self) -> QGroupBox:
        group = QGroupBox("固定使用時間C")
        layout = QVBoxLayout(group)
        layout.addWidget(self.duration_only_summary_label)
        layout.addWidget(self.duration_only_table)
        return group

    def _wrap_delete_tasks_table(self) -> QGroupBox:
        group = QGroupBox("Aタスク削除")
        layout = QVBoxLayout(group)
        layout.addWidget(self.delete_tasks_summary_label)
        layout.addWidget(self.delete_tasks_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.delete_task_button)
        layout.addLayout(actions)
        return group

    def _wrap_exceptions_table(self) -> QGroupBox:
        group = QGroupBox("例外日削除")
        layout = QVBoxLayout(group)
        layout.addWidget(self.exception_summary_label)
        layout.addWidget(self.exceptions_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.delete_exception_button)
        layout.addLayout(actions)
        return group

    def _wrap_routine_rules_table(self) -> QGroupBox:
        group = QGroupBox("Cルール削除")
        layout = QVBoxLayout(group)
        layout.addWidget(self.routine_rules_table)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.delete_duration_only_button)
        layout.addLayout(actions)
        return group
    
    def _wrap_candidates_table(self) -> QGroupBox:
        group = QGroupBox("Aタスク候補メモ一覧")
        layout = QVBoxLayout(group)
        layout.addWidget(self.candidates_table)

        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.copy_candidate_to_task_button)
        actions.addWidget(self.delete_candidate_button)
        layout.addLayout(actions)
        return group

    def _wrap_reminder_settings(self) -> QGroupBox:
        group = QGroupBox("Windows通知リマインド")
        layout = QVBoxLayout(group)
        form = QFormLayout()

        self.morning_check_time_input.setPlaceholderText("08:00")
        self.night_log_time_input.setPlaceholderText("23:00")

        form.addRow("朝の予定確認時刻", self.morning_check_time_input)
        form.addRow("夜のログ入力確認時刻", self.night_log_time_input)
        form.addRow("B予定・毎週C予定の自動通知", self.b_event_reminder_minutes_input)
        form.addRow(
            "日別ガント未入力通知", self.daily_gantt_reminder_minutes_input
        )

        layout.addWidget(self.reminder_summary_label)
        layout.addLayout(form)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.save_check_times_button)
        layout.addLayout(actions)
        return group

    def _wrap_message(self) -> QGroupBox:
        group = QGroupBox("メッセージ")
        layout = QVBoxLayout(group)
        layout.addWidget(self.status_label)
        return group

    def _clear_tables(self) -> None:
        self.dashboard_plan_value.setText("—")
        self.dashboard_events_value.setText("—")
        self.dashboard_logs_value.setText("—")
        self.dashboard_alerts_value.setText("要確認")
        self.dashboard_alert_label.setText("ダッシュボードを読み込めませんでした。")
        self.dashboard_alert_label.setStyleSheet(
            "background: #FEF2F2; color: #B91C1C; padding: 10px; "
            "border: 1px solid #FCA5A5; border-radius: 6px;"
        )
        self.displayed_daily_log_refs = []
        self.daily_logs_summary_label.setText("今日の入力済みログなし")
        self.delete_daily_log_button.setEnabled(False)
        self.displayed_event_refs = []
        self.displayed_schedule_overview_refs = []
        self.displayed_delete_task_ids = []
        self.displayed_routine_rule_ids = []
        self.displayed_exception_ids = []
        self.displayed_missing_log_refs = []
        self.displayed_expired_task_ids = []
        self.displayed_duration_only_routine_ids = []
        self.displayed_completed_task_ids = []
        self.displayed_candidate_ids = []
        self.capacity_summary_label.clear()
        self.exception_summary_label.setText("例外日なし")
        self.delete_exception_button.setEnabled(False)
        self.completed_tasks_summary_label.setText(
            "想定時間±25%以内の完了済みAタスクなし"
        )
        self.expired_tasks_summary_label.setText("期限超過Aタスクなし")
        self.result_expired_tasks_summary_label.setText(
            "想定時間を25%以上下回ったAタスクなし"
        )
        self.result_overrun_tasks_summary_label.setText(
            "想定時間を25%以上超過したAタスクなし"
        )
        self.mark_expired_task_completed_button.setEnabled(False)
        self.mark_expired_task_incomplete_button.setEnabled(False)
        self.missing_logs_summary_label.setText("未入力ログなし")
        self.record_zero_missing_log_button.setEnabled(False)
        self.duration_only_summary_label.clear()
        self.delete_task_button.setEnabled(False)
        self.delete_schedule_overview_item_button.setEnabled(False)
        self.delete_duration_only_button.setEnabled(False)
        self.copy_candidate_to_task_button.setEnabled(False)
        for table in (
            self.events_table,
            self.schedule_overview_table,
            self.completed_tasks_table,
            self.delete_tasks_table,
            self.routine_rules_table,
            self.exceptions_table,
            self.expired_tasks_table,
            self.result_expired_tasks_table,
            self.result_overrun_tasks_table,
            self.missing_logs_table,
            self.daily_logs_table,
            self.duration_only_table,
            self.candidates_table,
            self.tasks_table,
            self.allocations_table,
        ):
            table.setRowCount(0)

    def _set_events(self, events: list[dict]) -> None:
        rows = []
        self.displayed_event_refs = []

        for event in events:
            rows.append(
                [
                    _event_display_id(event),
                    _event_type_label(event),
                    str(event["title"]),
                    _format_datetime(event["start_dt"]),
                    _format_datetime(event["end_dt"]),
                    str(event.get("note", "")),
                ]
            )
            self.displayed_event_refs.append(_event_ref(event))

        self._set_rows(self.events_table, rows)

    def _build_schedule_overview_entries(
        self,
        start_date: date,
        period_days: int,
    ) -> list[dict]:
        entries = []
        for offset in range(period_days):
            target_date = (start_date + timedelta(days=offset)).isoformat()
            if list_schedule_exceptions_for_date(target_date):
                continue

            for event in list_events_by_date(target_date):
                if event["type"] != "B":
                    continue
                entries.append(
                    {
                        "source": "event",
                        "ref_id": int(event["id"]),
                        "date": target_date,
                        "start": _format_datetime(str(event["start_dt"])),
                        "end": _format_datetime(str(event["end_dt"])),
                        "kind": "B",
                        "title": str(event["title"]),
                        "repeat": "単発",
                        "note": str(event.get("note", "")),
                    }
                )

            for routine in list_routine_events_for_date(target_date):
                if routine.get("mode") != "fixed_time":
                    continue

                weekdays = str(routine.get("weekdays", ""))

                # 予定確認タブでは、睡眠などの「毎日fixed_time C」は表示しない。
                # 表示対象は「単発B」と「毎週fixed_time C」のみにする。
                if _routine_repeat_kind(weekdays) == "毎日":
                    continue

                entries.append(
                    {
                        "source": "routine",
                        "ref_id": int(routine["routine_id"]),
                        "date": target_date,
                        "start": _format_datetime(str(routine["start_dt"])),
                        "end": _format_datetime(str(routine["end_dt"])),
                        "kind": "C",
                        "title": str(routine["title"]),
                        "repeat": _routine_repeat_kind(str(routine.get("weekdays", ""))),
                        "note": str(routine.get("note", "")),
                    }
                )

        return sorted(
            entries,
            key=lambda entry: (
                str(entry["date"]),
                str(entry["start"]),
                str(entry["kind"]),
                str(entry["title"]),
            ),
        )

    def _set_schedule_overview(
        self,
        entries: list[dict],
        start_date: str,
        period_days: int,
    ) -> None:
        self.displayed_schedule_overview_refs = [
            (str(entry["source"]), int(entry["ref_id"]))
            for entry in entries
        ]
        rows = [
            [
                str(entry["date"]),
                str(entry["start"]),
                str(entry["end"]),
                str(entry["kind"]),
                str(entry["title"]),
                str(entry["repeat"]),
                str(entry["note"]),
            ]
            for entry in entries
        ]
        self._set_rows(self.schedule_overview_table, rows)
        self.delete_schedule_overview_item_button.setEnabled(bool(rows))
        self.schedule_overview_summary_label.setText(
            f"{start_date}から{period_days}日分 / "
            f"B予定・毎週の固定時刻C: {len(entries)}件 / "
            "毎日C・固定使用時間Cは予定一覧対象外です。"
            )

    def _set_schedule_overview_error(self, message: str) -> None:
        self.displayed_schedule_overview_refs = []
        self.schedule_overview_table.setRowCount(0)
        self.delete_schedule_overview_item_button.setEnabled(False)
        self.schedule_overview_summary_label.setText(message)
        self._set_delete_tasks([])
        self._set_schedule_exceptions([])
        self.delete_tasks_summary_label.setText(message)
        self.exception_summary_label.setText(message)

    def _set_completed_tasks(self, tasks: list[dict]) -> None:
        self.displayed_completed_task_ids = []
        rows = []

        for task in tasks:
            (
                completed_minutes,
                total_minutes,
                display_percent,
                _bar_percent,
            ) = _task_progress_values(task)
            rows.append(
                [
                    str(task["id"]),
                    str(task["title"]),
                    str(task.get("start_date", "")),
                    str(task["deadline_date"]),
                    str(total_minutes),
                    str(task["remaining_minutes"]),
                    f"{completed_minutes} / {total_minutes}分（{display_percent:.1f}%）",
                ]
            )
            self.displayed_completed_task_ids.append(int(task["id"]))

        self._set_rows(self.completed_tasks_table, rows)
        self.completed_tasks_summary_label.setText(
            f"想定時間±25%以内の完了済みAタスク: {len(rows)}件"
            if rows
            else "想定時間±25%以内の完了済みAタスクなし"
        )

    def _set_delete_tasks(self, tasks: list[dict]) -> None:
        self.displayed_delete_task_ids = []
        rows = []

        for task in tasks:
            (
                completed_minutes,
                total_minutes,
                display_percent,
                _bar_percent,
            ) = _task_progress_values(task)
            rows.append(
                [
                    str(task["id"]),
                    str(task["title"]),
                    str(task.get("start_date", "")),
                    str(task["deadline_date"]),
                    str(total_minutes),
                    str(task["remaining_minutes"]),
                    f"{completed_minutes} / {total_minutes}分（{display_percent:.1f}%）",
                ]
            )
            self.displayed_delete_task_ids.append(int(task["id"]))

        self._set_rows(self.delete_tasks_table, rows)
        self.delete_task_button.setEnabled(bool(rows))

    def _set_routine_rules(self, routine_rules: list[dict]) -> None:
        self.displayed_routine_rule_ids = []
        rows = []

        for rule in routine_rules:
            rows.append(
                [
                    str(rule["id"]),
                    _routine_mode_label(str(rule["mode"])),
                    str(rule["title"]),
                    _routine_rule_time_summary(rule),
                    _routine_repeat_kind(str(rule.get("weekdays", ""))),
                    str(rule.get("note", "")),
                ]
            )
            self.displayed_routine_rule_ids.append(int(rule["id"]))

        self._set_rows(self.routine_rules_table, rows)
        self.delete_duration_only_button.setEnabled(bool(rows))

    def _set_schedule_exceptions(self, exceptions: list[dict]) -> None:
        self.displayed_exception_ids = []
        rows = []

        for exception in exceptions:
            rows.append(
                [
                    str(exception["id"]),
                    str(exception.get("title", "")),
                    str(exception["start_date"]),
                    str(exception["end_date"]),
                    str(exception.get("note", "")),
                ]
            )
            self.displayed_exception_ids.append(int(exception["id"]))

        self._set_rows(self.exceptions_table, rows)
        self.exception_summary_label.setText(
            f"例外日: {len(rows)}件" if rows else "例外日なし"
        )
        self.delete_exception_button.setEnabled(bool(rows))

    def _set_expired_tasks(self, tasks: list[dict]) -> None:
        self.displayed_expired_task_ids = []
        rows = []

        for task in tasks:
            (
                completed_minutes,
                total_minutes,
                display_percent,
                _bar_percent,
            ) = _task_progress_values(task)
            rows.append(
                [
                    str(task["title"]),
                    str(task["deadline_date"]),
                    str(total_minutes),
                    str(task["remaining_minutes"]),
                    f"{completed_minutes} / {total_minutes}分（{display_percent:.1f}%）",
                ]
            )
            self.displayed_expired_task_ids.append(int(task["id"]))

        self._set_rows(self.expired_tasks_table, rows)
        if rows:
            self.expired_tasks_summary_label.setText(
                f"要確認: 期限超過activeタスク {len(rows)}件"
            )
            self.mark_expired_task_completed_button.setEnabled(True)
            self.mark_expired_task_incomplete_button.setEnabled(True)
            return

        self.expired_tasks_summary_label.setText("期限超過Aタスクなし")
        self.mark_expired_task_completed_button.setEnabled(False)
        self.mark_expired_task_incomplete_button.setEnabled(False)

    def _set_result_expired_tasks(self, tasks: list[dict]) -> None:
        rows = []

        for task in tasks:
            (
                completed_minutes,
                total_minutes,
                display_percent,
                _bar_percent,
            ) = _task_progress_values(task)
            rows.append(
                [
                    str(task["title"]),
                    str(task["deadline_date"]),
                    str(total_minutes),
                    str(task["remaining_minutes"]),
                    f"{completed_minutes} / {total_minutes}分（{display_percent:.1f}%）",
                ]
            )

        self._set_rows(self.result_expired_tasks_table, rows)
        self.result_expired_tasks_summary_label.setText(
            f"想定時間を25%以上下回ったAタスク: {len(rows)}件"
            if rows
            else "想定時間を25%以上下回ったAタスクなし"
        )

    def _set_result_overrun_tasks(self, tasks: list[dict]) -> None:
        rows = []

        for task in tasks:
            (
                completed_minutes,
                total_minutes,
                display_percent,
                _bar_percent,
            ) = _task_progress_values(task)
            rows.append(
                [
                    str(task["title"]),
                    str(task["deadline_date"]),
                    str(total_minutes),
                    str(completed_minutes),
                    f"{completed_minutes} / {total_minutes}分（{display_percent:.1f}%）",
                ]
            )

        self._set_rows(self.result_overrun_tasks_table, rows)
        self.result_overrun_tasks_summary_label.setText(
            f"想定時間を25%以上超過したAタスク: {len(rows)}件"
            if rows
            else "想定時間を25%以上超過したAタスクなし"
        )

    def _set_missing_logs(self, missing_logs: list[dict]) -> None:
        self.displayed_missing_log_refs = []
        rows = []

        for missing_log in missing_logs:
            rows.append(
                [
                    str(missing_log["log_date"]),
                    str(missing_log["title"]),
                    str(missing_log["planned_minutes"]),
                ]
            )
            self.displayed_missing_log_refs.append(
                (str(missing_log["log_date"]), int(missing_log["a_task_id"]))
            )

        self._set_rows(self.missing_logs_table, rows)
        if rows:
            self.missing_logs_summary_label.setText(
                f"前日のA割当に対する未入力ログ: {len(rows)}件"
            )
            self.record_zero_missing_log_button.setEnabled(True)
            return

        self.missing_logs_summary_label.setText("未入力ログなし")
        self.record_zero_missing_log_button.setEnabled(False)
    
    def _set_daily_logs(self, daily_logs: list[dict]) -> None:
        self.displayed_daily_log_refs = []
        rows = []

        for daily_log in daily_logs:
            rows.append(
                [
                    str(daily_log["id"]),
                    str(daily_log["log_date"]),
                    str(daily_log["task_title"]),
                    str(daily_log["actual_minutes"]),
                    str(daily_log.get("reflection", "")),
                    str(daily_log.get("created_at", "")),
                    ])
            self.displayed_daily_log_refs.append(
                (int(daily_log["id"]), int(daily_log["a_task_id"]))
                )
        self._set_rows(self.daily_logs_table, rows)

        if rows:
            total_minutes = sum(int(log["actual_minutes"]) for log in daily_logs)
            self.daily_logs_summary_label.setText(
                f"今日の入力済みAログ: {len(rows)}件 / 合計 {total_minutes}分"
                )
            self.delete_daily_log_button.setEnabled(True)
            return
        self.daily_logs_summary_label.setText("今日の入力済みログなし")
        self.delete_daily_log_button.setEnabled(False)

    def _set_capacity_summary(self, summary: dict) -> None:
        surplus_minutes = int(summary["surplus_minutes"])
        if surplus_minutes < 0:
            surplus_text = f"過密警告: 実質作業可能時間が {abs(surplus_minutes)}分不足"
        else:
            surplus_text = f"余力: {surplus_minutes}分"
        excluded_message = str(summary.get("a_allocation_excluded_message", ""))
        excluded_text = f" / {excluded_message}" if excluded_message else ""
        exception_message = str(summary.get("schedule_exception_message", ""))
        exception_text = f" / 例外日: {exception_message}" if exception_message else ""

        self.capacity_summary_label.setText(
            f"固定予定後の空き時間合計: {summary['fixed_free_minutes']}分 / "
            f"固定使用時間C合計: {summary['floating_c_minutes']}分 / "
            f"実質作業可能時間: {summary['effective_work_minutes']}分 / "
            f"今日のA推奨合計: {summary['total_a_target_minutes']}分 / "
            f"{surplus_text}"
            f"{excluded_text}"
            f"{exception_text}"
        )

    def _set_duration_only_routines(
        self,
        routines: list[dict],
        total_minutes: int,
    ) -> None:
        self.duration_only_summary_label.setText(f"合計所要時間: {total_minutes}分")
        rows = []
        self.displayed_duration_only_routine_ids = []

        for routine in routines:
            rows.append(
                [
                    f'C{routine["routine_id"]}',
                    str(routine["title"]),
                    str(routine["duration_minutes"]),
                    str(routine.get("note", "")),
                ]
            )
            self.displayed_duration_only_routine_ids.append(int(routine["routine_id"]))

        self._set_rows(self.duration_only_table, rows)
        self.delete_duration_only_button.setEnabled(bool(rows))

    def _set_candidates(self, candidates: list[dict]) -> None:
        self.displayed_candidate_ids = []
        rows = []

        for candidate in candidates:
            rows.append(
                [
                    str(candidate["id"]),
                    str(candidate["title"]),
                    str(candidate.get("category", "")),
                    str(candidate.get("memo", "")),
                    "済" if int(candidate.get("is_converted", 0)) else "未",
                    str(candidate.get("created_at", "")),
                ]
            )
            self.displayed_candidate_ids.append(int(candidate["id"]))

        self._set_rows(self.candidates_table, rows)
        self.copy_candidate_to_task_button.setEnabled(bool(rows))

    def _set_tasks(self, tasks: list[dict]) -> None:
        self.tasks_table.setRowCount(0)
        self.tasks_table.setRowCount(len(tasks))

        for row_index, task in enumerate(tasks):
            (
                completed_minutes,
                total_minutes,
                display_percent,
                bar_percent,
            ) = _task_progress_values(task)
            values = [
                str(task["id"]),
                str(task["title"]),
                _task_scale_label(task),
                str(task.get("start_date", "")),
                str(task["deadline_date"]),
                str(total_minutes),
                str(task["remaining_minutes"]),
                f"{completed_minutes} / {total_minutes}分（{display_percent:.1f}%）",
                "",
                str(task["daily_target_minutes"]),
                str(task.get("schedule_note", "")),
            ]

            for column_index, value in enumerate(values):
                self.tasks_table.setItem(
                    row_index,
                    column_index,
                    QTableWidgetItem(value),
                )

            progress_bar = QProgressBar()
            progress_bar.setRange(0, 100)
            progress_bar.setValue(bar_percent)
            progress_bar.setFormat(f"{display_percent:.1f}%")
            self.tasks_table.setCellWidget(row_index, 8, progress_bar)

    def _set_allocations(self, allocations: list[dict]) -> None:
        rows = [
            [
                _format_datetime(allocation["start"]),
                _format_datetime(allocation["end"]),
                str(allocation["title"]),
                str(allocation["minutes"]),
            ]
            for allocation in allocations
        ]
        self._set_rows(self.allocations_table, rows)

    def _set_dashboard_summary(
        self,
        *,
        scheduled_events: list[dict],
        allocations: list[dict],
        daily_logs: list[dict],
        missing_logs: list[dict],
        expired_tasks: list[dict],
        capacity_summary: dict,
        exceptions_today: list[dict],
    ) -> None:
        allocation_minutes = sum(
            int(allocation.get("minutes", 0)) for allocation in allocations
        )
        actual_minutes = sum(
            int(log.get("actual_minutes", 0)) for log in daily_logs
        )
        self.dashboard_plan_value.setText(
            f"{len(allocations)}件 / {allocation_minutes}分"
        )
        self.dashboard_events_value.setText(f"{len(scheduled_events)}件")
        self.dashboard_logs_value.setText(
            f"{len(daily_logs)}件 / {actual_minutes}分"
        )

        alerts = []
        alert_count = 0
        target = date.fromisoformat(self.target_date)
        if exceptions_today:
            alerts.append("今日は例外日です。通常の割当は行いません。")
            alert_count += 1
        elif target.weekday() != 6 and not allocations:
            alerts.append("日別ガントが未入力です。時間割を作成してください。")
            alert_count += 1
        if missing_logs:
            alerts.append(f"前日の未入力ログが{len(missing_logs)}件あります。")
            alert_count += len(missing_logs)
        if expired_tasks:
            alerts.append(f"期限超過Aタスクが{len(expired_tasks)}件あります。")
            alert_count += len(expired_tasks)
        if bool(capacity_summary.get("is_over_capacity")):
            alerts.append("今日の予定が実質作業可能時間を超えています。")
            alert_count += 1

        self.dashboard_alerts_value.setText(
            f"{alert_count}件" if alert_count else "なし"
        )
        if alerts:
            self.dashboard_alert_label.setText("\n".join(f"● {item}" for item in alerts))
            self.dashboard_alert_label.setStyleSheet(
                "background: #FFF7ED; color: #9A3412; padding: 10px; "
                "border: 1px solid #FDBA74; border-radius: 6px;"
            )
        else:
            self.dashboard_alert_label.setText("注意事項はありません。")
            self.dashboard_alert_label.setStyleSheet(
                "background: #ECFDF5; color: #047857; padding: 10px; "
                "border: 1px solid #6EE7B7; border-radius: 6px;"
            )

    def _set_log_task_options(self, tasks: list[dict]) -> None:
        current_task_id = self.log_task_input.currentData()
        self.log_task_input.clear()

        if not tasks:
            self.log_task_input.addItem("Aタスクがありません", None)
            self.log_task_input.setEnabled(False)
            return

        self.log_task_input.setEnabled(True)
        for task in tasks:
            label = f'{task["id"]}: {task["title"]}'
            self.log_task_input.addItem(label, int(task["id"]))

        if current_task_id is not None:
            index = self.log_task_input.findData(current_task_id)
            if index >= 0:
                self.log_task_input.setCurrentIndex(index)

    def _set_reminder_targets(
        self,
        events: list[dict],
        allocations: list[dict],
    ) -> None:
        self.reminder_targets = self._make_reminder_targets(events, allocations)
        self._update_reminder_summary()

    def _load_reminder_targets_for_date(self, target_date: str) -> list[dict[str, str]]:
        if list_schedule_exceptions_for_date(target_date):
            return []

        events = [
            dict(event, source="event")
            for event in list_events_by_date(target_date)
            if event["type"] == "B"
        ]
        fixed_time_routines = [
            event
            for event in list_routine_events_for_date(target_date)
            if event.get("mode") == "fixed_time"
        ]
        scheduled_events = sorted(
            events + fixed_time_routines,
            key=lambda event: (str(event.get("start_dt", "")), _event_display_id(event)),
        )
        tasks = _tasks_available_on_date(
            _unfinished_tasks(list_a_tasks()),
            target_date,
        )
        allocations = self._build_allocations_for_date(target_date, tasks)
        return self._make_reminder_targets(scheduled_events, allocations)

    def _make_reminder_targets(
        self,
        events: list[dict],
        allocations: list[dict],
    ) -> list[dict[str, str]]:
        targets: list[dict[str, str]] = []

        for event in events:
            event_source = _event_source(event)
            event_id = _event_ref_id(event)
            weekdays = {
                part.strip()
                for part in str(event.get("weekdays", "")).split(",")
                if part.strip()
            }
            is_weekly_c = (
                str(event.get("type", "")) == "C"
                and event_source == "routine"
                and weekdays != {str(day) for day in range(7)}
            )
            if str(event.get("type", "")) == "B" or is_weekly_c:
                before_minute = _datetime_minute_key_before(
                    str(event["start_dt"]),
                    self.b_event_reminder_minutes,
                )
                if before_minute is not None:
                    targets.append(
                        {
                            "key": (
                                f"{event_source}:{event_id}:"
                                f"before-{self.b_event_reminder_minutes}:{before_minute}"
                            ),
                            "start_minute": before_minute,
                            "message": (
                                f'{event["type"]}予定「{event["title"]}」の開始'
                                f"{self.b_event_reminder_minutes}分前です。"
                            ),
                        }
                    )

            if str(event.get("remind_start", "0")) == "1":
                start_minute = _datetime_minute_key(str(event["start_dt"]))
                if start_minute is not None:
                    targets.append(
                        {
                            "key": f"{event_source}:{event_id}:start:{start_minute}",
                            "start_minute": start_minute,
                            "message": f'B/C予定「{event["title"]}」が始まります。',
                        }
                    )

            if str(event.get("remind_end", "0")) == "1":
                end_minute = _datetime_minute_key(str(event["end_dt"]))
                if end_minute is not None:
                    targets.append(
                        {
                            "key": f"{event_source}:{event_id}:end:{end_minute}",
                            "start_minute": end_minute,
                            "message": f'B/C予定「{event["title"]}」が終了する時間です。',
                        }
                    )

        for allocation in allocations:
            start_minute = _datetime_minute_key(str(allocation["start"]))
            if start_minute is None:
                continue

            targets.append(
                {
                    "key": f'a:{allocation["a_task_id"]}:{start_minute}',
                    "start_minute": start_minute,
                    "message": f'Aタスク「{allocation["title"]}」を開始する時間です。',
                }
            )

        return targets

    def _set_rows(self, table: QTableWidget, rows: list[list[str]]) -> None:
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                table.setItem(row_index, column_index, QTableWidgetItem(value))

    def _selected_row_id(self, table: QTableWidget) -> int | None:
        row = table.currentRow()
        if row < 0:
            return None

        item = table.item(row, 0)
        if item is None:
            return None

        try:
            return int(item.text())
        except ValueError:
            return None

    def _selected_event_ref(self) -> tuple[str, int] | None:
        row = self.events_table.currentRow()
        if row < 0 or row >= len(self.displayed_event_refs):
            return None
        return self.displayed_event_refs[row]

    def _selected_schedule_overview_ref(self) -> tuple[str, int] | None:
        row = self.schedule_overview_table.currentRow()
        if row < 0 or row >= len(self.displayed_schedule_overview_refs):
            return None
        return self.displayed_schedule_overview_refs[row]

    def _selected_missing_log_ref(self) -> tuple[str, int] | None:
        row = self.missing_logs_table.currentRow()
        if row < 0 or row >= len(self.displayed_missing_log_refs):
            return None
        return self.displayed_missing_log_refs[row]
    
    def _selected_daily_log_ref(self) -> tuple[int, int] | None:
        row = self.daily_logs_table.currentRow()
        if row < 0 or row >= len(self.displayed_daily_log_refs):
            return None
        return self.displayed_daily_log_refs[row]

    def _selected_duration_only_routine_id(self) -> int | None:
        row = self.duration_only_table.currentRow()
        if row < 0 or row >= len(self.displayed_duration_only_routine_ids):
            return None
        return self.displayed_duration_only_routine_ids[row]

    def _selected_delete_task_id(self) -> int | None:
        row = self.delete_tasks_table.currentRow()
        if row < 0 or row >= len(self.displayed_delete_task_ids):
            return None
        return self.displayed_delete_task_ids[row]

    def _selected_routine_rule_id(self) -> int | None:
        row = self.routine_rules_table.currentRow()
        if row < 0 or row >= len(self.displayed_routine_rule_ids):
            return None
        return self.displayed_routine_rule_ids[row]

    def _selected_exception_id(self) -> int | None:
        row = self.exceptions_table.currentRow()
        if row < 0 or row >= len(self.displayed_exception_ids):
            return None
        return self.displayed_exception_ids[row]

    def _selected_candidate_id(self) -> int | None:
        row = self.candidates_table.currentRow()
        if row < 0 or row >= len(self.displayed_candidate_ids):
            return None
        return self.displayed_candidate_ids[row]

    def _selected_expired_task_id(self) -> int | None:
        row = self.expired_tasks_table.currentRow()
        if row < 0 or row >= len(self.displayed_expired_task_ids):
            return None
        return self.displayed_expired_task_ids[row]

    def _build_missing_logs_for_previous_day(self, tasks: list[dict]) -> list[dict]:
        previous_date = (
            date.fromisoformat(self.target_date) - timedelta(days=1)
        ).isoformat()
        if list_schedule_exceptions_for_date(previous_date):
            return []

        allocations = self._build_allocations_for_date(
            previous_date,
            _tasks_available_on_date(tasks, previous_date),
        )
        planned_by_task: dict[int, dict] = {}

        for allocation in allocations:
            a_task_id = int(allocation["a_task_id"])
            planned = planned_by_task.setdefault(
                a_task_id,
                {
                    "log_date": previous_date,
                    "a_task_id": a_task_id,
                    "title": str(allocation["title"]),
                    "planned_minutes": 0,
                },
            )
            planned["planned_minutes"] += int(allocation["minutes"])

        missing_logs = []
        for planned in planned_by_task.values():
            if has_daily_log(previous_date, int(planned["a_task_id"])):
                continue
            missing_logs.append(planned)

        return sorted(
            missing_logs,
            key=lambda item: (str(item["log_date"]), str(item["title"]), int(item["a_task_id"])),
        )

    def _build_allocations_for_date(
        self,
        target_date: str,
        tasks: list[dict],
    ) -> list[dict]:
        if list_schedule_exceptions_for_date(target_date):
            return []
        task_ids = {int(task["id"]) for task in tasks}
        return [
            allocation
            for allocation in list_daily_task_allocations(target_date)
            if int(allocation["a_task_id"]) in task_ids
        ]

    def _confirm_delete(self, target: str) -> bool:
        result = QMessageBox.question(
            self,
            "削除確認",
            f"{target}を削除しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return result == QMessageBox.StandardButton.Yes

    def _validate_a_task_input(
        self,
        title: str,
        start_date: str,
        deadline_date: str,
        total_minutes_text: str,
        task_scale_label: str | None = None,
    ) -> str | None:
        if not title:
            return "タイトルを入力してください。"
        if not start_date:
            return "開始日を入力してください。"
        if not deadline_date:
            return "締切日を入力してください。"
        is_yearly = task_scale_label == "yearly"
        if not is_yearly and not total_minutes_text:
            return "必要時間を入力してください。"

        try:
            parsed_start = date.fromisoformat(start_date)
        except ValueError:
            return "開始日はYYYY-MM-DD形式で入力してください。"

        try:
            parsed_deadline = date.fromisoformat(deadline_date)
        except ValueError:
            return "締切日はYYYY-MM-DD形式で入力してください。"

        if parsed_start > parsed_deadline:
            return "開始日は締切日以前にしてください。"

        if not is_yearly:
            try:
                total_minutes = int(total_minutes_text)
            except ValueError:
                return "必要時間は整数で入力してください。"

            if total_minutes <= 0:
                return "必要時間は1分以上で入力してください。"

        return None

    def _validate_candidate_input(self, title: str) -> str | None:
        if not title:
            return "Aタスク候補メモのタイトルを入力してください。"
        return None

    def _validate_task_date_update_input(
        self,
        a_task_id: int | None,
        new_start_date: str,
        new_deadline_date: str,
    ) -> str | None:
        if a_task_id is None:
            return "更新するAタスクを選択してください。"
        if not new_start_date and not new_deadline_date:
            return "新しい開始日または締切日を入力してください。"

        parsed_start = None
        parsed_deadline = None
        if new_start_date:
            try:
                parsed_start = date.fromisoformat(new_start_date)
            except ValueError:
                return "新しい開始日はYYYY-MM-DD形式で入力してください。"
        if new_deadline_date:
            try:
                parsed_deadline = date.fromisoformat(new_deadline_date)
            except ValueError:
                return "新しい締切日はYYYY-MM-DD形式で入力してください。"

        if (
            parsed_start is not None
            and parsed_deadline is not None
            and parsed_start > parsed_deadline
        ):
            return "開始日は締切日以前にしてください。"

        return None

    def _validate_schedule_exception_input(
        self,
        start_date: str,
        end_date: str,
    ) -> str | None:
        if not start_date:
            return "例外日の開始日を入力してください。"
        if not end_date:
            return "例外日の終了日を入力してください。"

        try:
            parsed_start = date.fromisoformat(start_date)
        except ValueError:
            return "例外日の開始日はYYYY-MM-DD形式で入力してください。"

        try:
            parsed_end = date.fromisoformat(end_date)
        except ValueError:
            return "例外日の終了日はYYYY-MM-DD形式で入力してください。"

        if parsed_start > parsed_end:
            return "例外日の開始日は終了日以前にしてください。"

        return None

    def _validate_b_event_input(
        self,
        title: str,
        start_dt: str,
        end_dt: str,
        note: str,
    ) -> str | None:
        if not title:
            return "B予定タイトルを入力してください。"
        if not start_dt:
            return "開始日時を入力してください。"
        if not end_dt:
            return "終了日時を入力してください。"
        if not note:
            return "メモを入力してください。"

        start = _parse_event_datetime(start_dt)
        end = _parse_event_datetime(end_dt)
        if start is None or end is None:
            return "日時はYYYY-MM-DDTHH:MM:SS形式で入力してください。"
        if start >= end:
            return "開始日時は終了日時より前にしてください。"

        return None

    def _validate_routine_event_input(
        self,
        title: str,
        mode: str,
        start_time: str,
        end_time: str,
        duration_minutes_text: str,
    ) -> str | None:
        if not title:
            return "Cルールタイトルを入力してください。"
        if mode not in ("fixed_time", "duration_only"):
            return "使用時間の指定方法は固定時刻または固定使用時間を選んでください。"

        if mode == "fixed_time":
            if not start_time:
                return "開始時刻を入力してください。"
            if not end_time:
                return "終了時刻を入力してください。"

            start = _parse_routine_time(start_time)
            end = _parse_routine_time(end_time)
            if start is None or end is None:
                return "時刻はHH:MM形式で入力してください。"
            if start >= end:
                return "開始時刻は終了時刻より前にしてください。"

        if mode == "duration_only":
            if not duration_minutes_text:
                return "所要時間を入力してください。"

            try:
                duration_minutes = int(duration_minutes_text)
            except ValueError:
                return "所要時間は整数で入力してください。"

            if duration_minutes <= 0:
                return "所要時間は1分以上で入力してください。"

        return None

    def _validate_daily_log_input(
        self,
        a_task_id: int | None,
        log_date: str,
        actual_minutes_text: str,
        reflection: str,
    ) -> str | None:
        if a_task_id is None:
            return "Aタスクが存在しません。"
        if not log_date:
            return "ログ日付を入力してください。"
        if not actual_minutes_text:
            return "実績時間を入力してください。"
        if not reflection:
            return "反省テキストを入力してください。"

        try:
            date.fromisoformat(log_date)
        except ValueError:
            return "ログ日付はYYYY-MM-DD形式で入力してください。"

        try:
            actual_minutes = int(actual_minutes_text)
        except ValueError:
            return "実績時間は整数で入力してください。"

        if actual_minutes < 0:
            return "実績時間は0分以上で入力してください。"

        return None

    def _load_check_reminder_settings(self) -> None:
        try:
            morning_time = get_setting(
                MORNING_CHECK_TIME_KEY,
                DEFAULT_MORNING_CHECK_TIME,
            )
            night_time = get_setting(
                NIGHT_LOG_TIME_KEY,
                DEFAULT_NIGHT_LOG_TIME,
            )
            b_event_reminder_minutes = get_setting(
                B_EVENT_REMINDER_MINUTES_KEY,
                str(DEFAULT_B_EVENT_REMINDER_MINUTES),
            )
            daily_gantt_reminder_minutes = get_setting(
                DAILY_GANTT_REMINDER_MINUTES_KEY,
                str(DEFAULT_DAILY_GANTT_REMINDER_MINUTES),
            )
        except Exception:
            morning_time = DEFAULT_MORNING_CHECK_TIME
            night_time = DEFAULT_NIGHT_LOG_TIME
            b_event_reminder_minutes = str(DEFAULT_B_EVENT_REMINDER_MINUTES)
            daily_gantt_reminder_minutes = str(
                DEFAULT_DAILY_GANTT_REMINDER_MINUTES
            )

        self.morning_check_time = (
            _normalize_hhmm(morning_time) or DEFAULT_MORNING_CHECK_TIME
        )
        self.night_log_time = (
            _normalize_hhmm(night_time) or DEFAULT_NIGHT_LOG_TIME
        )
        self.b_event_reminder_minutes = _normalize_b_event_reminder_minutes(
            b_event_reminder_minutes
        )
        self.daily_gantt_reminder_minutes = (
            _normalize_daily_gantt_reminder_minutes(
                daily_gantt_reminder_minutes
            )
        )
        self.morning_check_time_input.setText(self.morning_check_time)
        self.night_log_time_input.setText(self.night_log_time)
        self.b_event_reminder_minutes_input.setValue(self.b_event_reminder_minutes)
        self.daily_gantt_reminder_minutes_input.setValue(
            self.daily_gantt_reminder_minutes
        )
        self._update_reminder_summary()

    def _update_reminder_summary(self) -> None:
        self.reminder_summary_label.setText(
            f"朝の予定確認: {self.morning_check_time} / "
            f"夜のログ入力確認: {self.night_log_time} / "
            f"B予定・毎週C予定: {self.b_event_reminder_minutes}分前に自動通知 / "
            f"日別ガント未入力: {self.daily_gantt_reminder_minutes}分ごとに通知 / "
            f"現在のリマインド対象: {len(self.reminder_targets)}件"
        )

    def _clear_event_inputs(self) -> None:
        self.event_title_input.clear()
        self.event_start_input.setText(f"{self.target_date}T09:00:00")
        self.event_end_input.setText(f"{self.target_date}T10:00:00")
        self.event_remind_start_input.setChecked(False)
        self.event_remind_end_input.setChecked(False)
        self.event_note_input.clear()

    def _clear_candidate_inputs(self) -> None:
        self.candidate_title_input.clear()
        self.candidate_memo_input.clear()
        self.candidate_category_input.clear()

    def _sync_target_date_inputs(self, old_target_date: str | None = None) -> None:
        self.log_date_input.setText(self.target_date)

        task_start = self.task_start_input.text().strip()
        if not task_start or task_start == old_target_date:
            self.task_start_input.setText(self.target_date)

        task_deadline = self.task_deadline_input.text().strip()
        if not task_deadline or task_deadline == old_target_date:
            self.task_deadline_input.setText(self.target_date)

        schedule_start = self.schedule_start_input.text().strip()
        if not schedule_start or schedule_start == old_target_date:
            self.schedule_start_input.setText(self.target_date)

        exception_start = self.exception_start_input.text().strip()
        if not exception_start or exception_start == old_target_date:
            self.exception_start_input.setText(self.target_date)

        exception_end = self.exception_end_input.text().strip()
        if not exception_end or exception_end == old_target_date:
            self.exception_end_input.setText(self.target_date)

        self._sync_datetime_input_date(
            self.event_start_input,
            old_target_date,
            "09:00:00",
        )
        self._sync_datetime_input_date(
            self.event_end_input,
            old_target_date,
            "10:00:00",
        )
        self._update_routine_repeat_hint()

    def _sync_datetime_input_date(
        self,
        input_widget: QLineEdit,
        old_target_date: str | None,
        default_time: str,
    ) -> None:
        value = input_widget.text().strip()
        if not value:
            input_widget.setText(f"{self.target_date}T{default_time}")
            return

        if old_target_date and value.startswith(f"{old_target_date}T"):
            input_widget.setText(f"{self.target_date}{value[len(old_target_date):]}")

    def _clear_routine_inputs(self) -> None:
        self.routine_mode_input.setCurrentIndex(0)
        self.routine_title_input.clear()
        self.routine_start_input.clear()
        self.routine_end_input.clear()
        self.routine_duration_input.clear()
        self.routine_everyday_input.setChecked(True)
        self.routine_weekly_input.setChecked(False)
        self._clear_routine_weekday_inputs()
        self._set_routine_weekday_inputs_enabled(False)
        self.routine_remind_start_input.setChecked(False)
        self.routine_remind_end_input.setChecked(False)
        self.routine_note_input.clear()
        self._update_routine_mode_inputs()
        self._update_routine_repeat_hint()

    def _clear_exception_inputs(self) -> None:
        self.exception_title_input.clear()
        self.exception_start_input.setText(self.target_date)
        self.exception_end_input.setText(self.target_date)
        self.exception_note_input.clear()

    def _update_routine_mode_inputs(self) -> None:
        is_fixed_time = self.routine_mode_input.currentData() == "fixed_time"
        self.routine_start_input.setEnabled(is_fixed_time)
        self.routine_end_input.setEnabled(is_fixed_time)
        self.routine_remind_start_input.setEnabled(is_fixed_time)
        self.routine_remind_end_input.setEnabled(is_fixed_time)
        self.routine_duration_input.setEnabled(not is_fixed_time)

    def _on_routine_everyday_toggled(self, checked: bool) -> None:
        if checked and self.routine_weekly_input.isChecked():
            self.routine_weekly_input.setChecked(False)
        self._set_routine_weekday_inputs_enabled(self.routine_weekly_input.isChecked())
        self._update_routine_repeat_hint()

    def _on_routine_weekly_toggled(self, checked: bool) -> None:
        if checked and self.routine_everyday_input.isChecked():
            self.routine_everyday_input.setChecked(False)
        self._set_routine_weekday_inputs_enabled(checked)
        if checked and not self._selected_routine_weekdays():
            self._select_current_target_weekday()
        self._update_routine_repeat_hint()

    def _update_routine_repeat_hint(self) -> None:
        if self.routine_everyday_input.isChecked():
            self.routine_repeat_hint_label.setText("繰り返し: 毎日")
            return

        if self.routine_weekly_input.isChecked():
            selected_weekdays = self._selected_routine_weekdays()
            weekday_labels = ", ".join(
                _format_weekday_label(weekday) for weekday in selected_weekdays
            )
            if not weekday_labels:
                weekday_labels = "曜日未選択"
            self.routine_repeat_hint_label.setText(
                f"繰り返し: 毎週（{weekday_labels}）"
            )
            return

        self.routine_repeat_hint_label.setText("繰り返しを選択してください")

    def _validate_routine_repeat_setting(self) -> str | None:
        everyday_checked = self.routine_everyday_input.isChecked()
        weekly_checked = self.routine_weekly_input.isChecked()
        if everyday_checked and weekly_checked:
            return "毎日繰り返すと毎週繰り返すは同時に選択できません。"
        if not everyday_checked and not weekly_checked:
            return "毎日繰り返すか毎週繰り返すのどちらかを選択してください。"
        if weekly_checked and not self._selected_routine_weekdays():
            return "毎週繰り返す場合は曜日を1つ以上選択してください。"
        return None

    def _routine_weekdays_from_repeat_setting(self) -> str:
        if self.routine_everyday_input.isChecked():
            return EVERYDAY_WEEKDAYS

        if self.routine_weekly_input.isChecked():
            selected_weekdays = self._selected_routine_weekdays()
            if selected_weekdays:
                return ",".join(str(weekday) for weekday in selected_weekdays)

        raise ValueError("繰り返し設定が未選択です。")

    def _selected_routine_weekdays(self) -> list[int]:
        return [
            weekday
            for weekday, input_widget in enumerate(self.routine_weekday_inputs)
            if input_widget.isChecked()
        ]

    def _clear_routine_weekday_inputs(self) -> None:
        for weekday_input in self.routine_weekday_inputs:
            weekday_input.setChecked(False)

    def _set_routine_weekday_inputs_enabled(self, enabled: bool) -> None:
        for weekday_input in self.routine_weekday_inputs:
            weekday_input.setEnabled(enabled)

    def _select_current_target_weekday(self) -> None:
        weekday = date.fromisoformat(self.target_date).weekday()
        if 0 <= weekday < len(self.routine_weekday_inputs):
            self.routine_weekday_inputs[weekday].setChecked(True)

    def _clear_daily_log_inputs(self) -> None:
        self.log_date_input.setText(self.target_date)
        self.log_minutes_input.clear()
        self.log_reflection_input.clear()


def _format_datetime(value: str) -> str:
    # MVPでは同一日の一覧表示なので、表では時刻だけを読みやすく見せる。
    return value[11:16] if "T" in value and len(value) >= 16 else value


def _parse_event_datetime(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def _format_weekday_label(weekday: int) -> str:
    if 0 <= weekday < len(WEEKDAY_LABELS):
        return WEEKDAY_LABELS[weekday]
    return str(weekday)


def _routine_repeat_kind(weekdays: str) -> str:
    parts = [part.strip() for part in weekdays.split(",") if part.strip()]
    return "毎日" if ",".join(parts) == EVERYDAY_WEEKDAYS else "毎週"


def _routine_rule_time_summary(rule: dict) -> str:
    if str(rule.get("mode", "")) == "fixed_time":
        return f'{rule.get("start_time", "")}-{rule.get("end_time", "")}'
    return f'{rule.get("duration_minutes", "")}分'


def _routine_mode_label(mode: str) -> str:
    return {
        "fixed_time": "固定時刻",
        "duration_only": "固定使用時間",
    }.get(mode, mode)


def _format_exception_summary(exceptions: list[dict]) -> str:
    labels = []
    for exception in exceptions:
        title = str(exception.get("title", "")).strip()
        if not title:
            title = f'{exception["start_date"]}〜{exception["end_date"]}'
        labels.append(title)
    return ", ".join(labels)


def _exception_date_set(exceptions: list[dict]) -> set[str]:
    excluded_dates: set[str] = set()
    for exception in exceptions:
        start = date.fromisoformat(str(exception["start_date"]))
        end = date.fromisoformat(str(exception["end_date"]))
        current = start
        while current <= end:
            excluded_dates.add(current.isoformat())
            current += timedelta(days=1)
    return excluded_dates


def _parse_routine_time(value: str) -> time | None:
    try:
        return datetime.strptime(value.strip(), "%H:%M").time()
    except ValueError:
        return None


def _normalize_hhmm(value: str | None) -> str | None:
    if value is None:
        return None

    text = value.strip()
    if len(text) != 5 or text[2] != ":":
        return None

    try:
        parsed = datetime.strptime(text, "%H:%M")
    except ValueError:
        return None

    normalized = parsed.strftime("%H:%M")
    return normalized if normalized == text else None


def _datetime_minute_key(value: str) -> str | None:
    parsed = _parse_event_datetime(value)
    if parsed is None:
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M")


def _datetime_minute_key_before(value: str, minutes: int) -> str | None:
    parsed = _parse_event_datetime(value)
    if parsed is None:
        return None
    return (parsed - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M")


def _normalize_b_event_reminder_minutes(value: str | None) -> int:
    try:
        minutes = int(value or "")
    except ValueError:
        return DEFAULT_B_EVENT_REMINDER_MINUTES
    if not 1 <= minutes <= MAX_B_EVENT_REMINDER_MINUTES:
        return DEFAULT_B_EVENT_REMINDER_MINUTES
    return minutes


def _normalize_daily_gantt_reminder_minutes(value: str | None) -> int:
    try:
        minutes = int(value or "")
    except ValueError:
        return DEFAULT_DAILY_GANTT_REMINDER_MINUTES
    if not 1 <= minutes <= MAX_DAILY_GANTT_REMINDER_MINUTES:
        return DEFAULT_DAILY_GANTT_REMINDER_MINUTES
    return minutes


def _should_remind_missing_daily_gantt(
    now: datetime,
    interval_minutes: int,
    *,
    has_daily_gantt: bool,
    is_exception_day: bool,
) -> bool:
    if has_daily_gantt or is_exception_day or now.weekday() == 6:
        return False
    minutes_since_midnight = now.hour * 60 + now.minute
    return minutes_since_midnight % max(interval_minutes, 1) == 0


def _task_progress_values(task: dict) -> tuple[int, int, float, int]:
    total_minutes = int(task.get("total_minutes", 0))
    remaining_minutes = int(task.get("remaining_minutes", 0))
    if total_minutes <= 0:
        return (0, 0, 0.0, 0)

    completed_minutes = max(
        int(task.get("actual_minutes", total_minutes - remaining_minutes)),
        0,
    )
    progress = completed_minutes / total_minutes * 100
    progress = max(0.0, progress)
    display_percent = int(progress * 10 + 0.5) / 10
    bar_percent = min(int(progress), 100)
    return (completed_minutes, total_minutes, display_percent, bar_percent)


def _task_scale_label(task: dict) -> str:
    label = str(task.get("task_scale_label", "other"))
    return TASK_SCALE_LABELS.get(label, TASK_SCALE_LABELS["other"])


def _task_total_minutes_for_input(task_scale_label: str, minutes_text: str) -> int:
    """Yearly tasks are milestones/items and do not carry a minute estimate."""
    return 0 if task_scale_label == "yearly" else int(minutes_text)


def _has_date_passed(target_date: str, current_date: str) -> bool:
    return date.fromisoformat(current_date) > date.fromisoformat(target_date)


def _tasks_available_on_date(tasks: list[dict], target_date: str) -> list[dict]:
    return [
        task
        for task in tasks
        if str(task["deadline_date"]) >= target_date
    ]


def _tasks_past_target_period(tasks: list[dict], target_date: str) -> list[dict]:
    """Return tasks whose inclusive target period has already ended."""
    target = date.fromisoformat(target_date)
    filtered = []
    for task in tasks:
        try:
            deadline = date.fromisoformat(str(task["deadline_date"]))
        except (KeyError, TypeError, ValueError):
            continue
        if deadline < target:
            filtered.append(task)
    return filtered


def _filter_items_overlapping_period(
    items: list[dict],
    period_start: date,
    period_days: int,
    *,
    item_start_key: str,
    item_end_key: str,
) -> list[dict]:
    """Return items whose inclusive date range overlaps the display period."""
    period_end = period_start + timedelta(days=max(period_days, 1) - 1)
    filtered = []
    for item in items:
        try:
            item_start = date.fromisoformat(str(item[item_start_key]))
            item_end = date.fromisoformat(str(item[item_end_key]))
        except (KeyError, TypeError, ValueError):
            continue
        if item_start <= period_end and item_end >= period_start:
            filtered.append(item)
    return filtered


def _tasks_for_day(
    tasks: list[dict],
    target_date: str,
    *,
    is_exception_day: bool,
) -> tuple[list[dict], list[dict]]:
    """Separate automatic-allocation tasks from manually loggable tasks."""
    loggable_tasks = _unfinished_tasks(_tasks_available_on_date(tasks, target_date))
    allocation_tasks = [] if is_exception_day else loggable_tasks
    return allocation_tasks, loggable_tasks


def _unfinished_tasks(tasks: list[dict]) -> list[dict]:
    return [
        task
        for task in tasks
        if str(task.get("status", "active")) == "active"
    ]


def _tasks_at_least_25_percent_over_estimate(tasks: list[dict]) -> list[dict]:
    return [
        task
        for task in tasks
        if int(task.get("total_minutes", 0)) > 0
        and int(task.get("actual_minutes", 0)) * 4
        >= int(task["total_minutes"]) * 5
    ]


def _tasks_at_least_25_percent_under_estimate(tasks: list[dict]) -> list[dict]:
    return [
        task
        for task in tasks
        if int(task.get("total_minutes", 0)) > 0
        and int(task.get("actual_minutes", 0)) * 4
        <= int(task["total_minutes"]) * 3
    ]


def _tasks_within_25_percent_of_estimate(tasks: list[dict]) -> list[dict]:
    return [
        task
        for task in tasks
        if int(task.get("total_minutes", 0)) > 0
        and int(task["total_minutes"]) * 3
        <= int(task.get("actual_minutes", 0)) * 4
        <= int(task["total_minutes"]) * 5
    ]


def _split_expired_tasks_for_results(
    tasks: list[dict],
    target_date: str,
) -> tuple[list[dict], list[dict]]:
    target = date.fromisoformat(target_date)
    recent_expired_tasks = []
    result_expired_tasks = []

    for task in tasks:
        deadline = date.fromisoformat(str(task["deadline_date"]))
        days_after_deadline = (target - deadline).days
        if days_after_deadline >= EXPIRED_TASK_RESULTS_AFTER_DAYS:
            result_expired_tasks.append(task)
        else:
            recent_expired_tasks.append(task)

    return recent_expired_tasks, result_expired_tasks


def _event_source(event: dict) -> str:
    return str(event.get("source", "event"))


def _event_ref_id(event: dict) -> int:
    if _event_source(event) == "routine":
        return int(event["routine_id"])
    return int(event["id"])


def _event_ref(event: dict) -> tuple[str, int]:
    return (_event_source(event), _event_ref_id(event))


def _event_display_id(event: dict) -> str:
    prefix = "C" if _event_source(event) == "routine" else "B"
    return f"{prefix}{_event_ref_id(event)}"


def _event_type_label(event: dict) -> str:
    if _event_source(event) == "routine":
        return "C（固定時刻）"
    return str(event["type"])
