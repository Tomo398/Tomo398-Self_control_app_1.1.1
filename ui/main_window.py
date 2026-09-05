from __future__ import annotations

from datetime import date
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStyle,
    QSystemTrayIcon,
    QTabWidget,
)

from data.db import list_daily_task_allocations
from ui.day_view import DayView
from ui.gantt_view import GanttView


def _is_persistent_reminder(message: str) -> bool:
    """Return whether a reminder must remain visible until acknowledged."""
    if "今日の日単位ガントチャートを入力してください" in message:
        return True

    return bool(
        re.search(r'(?:B|C)予定「[^」]+」の開始\d+分前です。', message)
    )


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Selfcontrol Planner")
        self.resize(1200, 900)
        self.tabs = QTabWidget()
        self.day_view = DayView()
        self.gantt_view = GanttView()
        self.tabs.addTab(self.day_view, "日次管理")
        self.tabs.addTab(self.gantt_view, "ガントチャート")
        self.tabs.currentChanged.connect(self._refresh_current_tab)
        self.setCentralWidget(self.tabs)
        if not list_daily_task_allocations(date.today().isoformat()):
            self.gantt_view.scale_input.setCurrentText("日")
            self.tabs.setCurrentWidget(self.gantt_view)

        self._quitting = False
        self._hide_notice_shown = False
        self._persistent_reminder_boxes: dict[str, QMessageBox] = {}
        icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)
        self.tray_icon = QSystemTrayIcon(icon, self)
        self.tray_icon.setToolTip("Selfcontrol Planner")

        tray_menu = QMenu(self)
        show_action = QAction("画面を開く", self)
        show_action.triggered.connect(self.show_from_tray)
        quit_action = QAction("終了", self)
        quit_action.triggered.connect(self.quit_application)
        tray_menu.addAction(show_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.messageClicked.connect(self.show_from_tray)
        self.day_view.reminder_triggered.connect(self.show_windows_notification)
        self.day_view.gantt_requested.connect(self.open_daily_gantt)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon.show()

    def _refresh_current_tab(self, index: int) -> None:
        if self.tabs.widget(index) is self.gantt_view:
            self.gantt_view.refresh()

    def open_daily_gantt(self) -> None:
        self.gantt_view.scale_input.setCurrentText("日")
        self.tabs.setCurrentWidget(self.gantt_view)

    def show_windows_notification(self, message: str) -> None:
        if _is_persistent_reminder(message):
            self._show_persistent_reminder(message)
            return

        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray_icon.showMessage(
            "Selfcontrol Planner",
            message,
            QSystemTrayIcon.MessageIcon.Information,
            10_000,
        )

    def _show_persistent_reminder(self, message: str) -> None:
        existing_box = self._persistent_reminder_boxes.get(message)
        if existing_box is not None:
            existing_box.show()
            existing_box.raise_()
            existing_box.activateWindow()
            return

        box = QMessageBox()
        box.setWindowTitle("Selfcontrol Planner")
        box.setWindowIcon(self.windowIcon())
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(message)
        box.setInformativeText("「確認」を押すまで、この通知は表示され続けます。")
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.button(QMessageBox.StandardButton.Ok).setText("確認")
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        box.finished.connect(
            lambda _result, reminder_message=message: (
                self._persistent_reminder_boxes.pop(reminder_message, None)
            )
        )
        self._persistent_reminder_boxes[message] = box
        box.show()
        box.raise_()
        box.activateWindow()

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_application(self) -> None:
        self._quitting = True
        self.tray_icon.hide()
        QApplication.instance().quit()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._quitting or not QSystemTrayIcon.isSystemTrayAvailable():
            super().closeEvent(event)
            return

        event.ignore()
        self.hide()
        if not self._hide_notice_shown:
            self._hide_notice_shown = True
            self.tray_icon.showMessage(
                "Selfcontrol Planner",
                "リマインド通知のため、通知領域で動作を続けます。終了はトレイメニューから選べます。",
                QSystemTrayIcon.MessageIcon.Information,
                5_000,
            )

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_from_tray()
