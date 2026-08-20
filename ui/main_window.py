from __future__ import annotations

from PySide6.QtWidgets import QMainWindow, QTabWidget

from ui.day_view import DayView
from ui.gantt_view import GanttView


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Selfcontrol Planner")
        self.resize(1200, 820)
        self.tabs = QTabWidget()
        self.day_view = DayView()
        self.gantt_view = GanttView()
        self.tabs.addTab(self.day_view, "日次管理")
        self.tabs.addTab(self.gantt_view, "ガントチャート")
        self.tabs.currentChanged.connect(self._refresh_current_tab)
        self.setCentralWidget(self.tabs)

    def _refresh_current_tab(self, index: int) -> None:
        if self.tabs.widget(index) is self.gantt_view:
            self.gantt_view.refresh()
