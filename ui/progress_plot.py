from __future__ import annotations

from collections import defaultdict
from math import ceil

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget


PROGRESS_BUCKET_WIDTH = 10


def build_progress_plot_points(tasks: list[dict]) -> list[dict]:
    """Create one hoverable dot per task, stacked within 10% progress bands."""
    task_points = []
    for task in tasks:
        total_minutes = int(task.get("total_minutes", 0))
        if total_minutes <= 0:
            continue

        actual_minutes = int(
            task.get(
                "actual_minutes",
                total_minutes - int(task.get("remaining_minutes", total_minutes)),
            )
        )
        progress = max(actual_minutes, 0) / total_minutes * 100
        task_points.append(
            {
                "progress": progress,
                "title": str(task.get("title", "")),
                "start_date": str(task.get("start_date", "")),
                "deadline_date": str(task.get("deadline_date", "")),
            }
        )

    task_points.sort(key=lambda point: (float(point["progress"]), str(point["title"])))
    bucket_counts: dict[int, int] = defaultdict(int)
    for point in task_points:
        bucket = int(float(point["progress"]) // PROGRESS_BUCKET_WIDTH)
        bucket_counts[bucket] += 1
        point["count"] = bucket_counts[bucket]
    return task_points


class ProgressPlot(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points: list[dict] = []
        self._hit_points: list[tuple[QPointF, dict]] = []
        self._last_hovered_key: tuple[str, str, str] | None = None
        self.setMinimumHeight(340)
        self.setMouseTracking(True)

    def set_tasks(self, tasks: list[dict]) -> None:
        self._points = build_progress_plot_points(tasks)
        self._hit_points = []
        self._last_hovered_key = None
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#ffffff"))

        plot = QRectF(70, 24, max(self.width() - 96, 1), max(self.height() - 82, 1))
        if not self._points:
            painter.setPen(QColor("#64748b"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "対象期間を終了した想定時間付きAタスクがありません",
            )
            return

        max_progress = max(float(point["progress"]) for point in self._points)
        x_max = max(125, int(ceil(max_progress / 25) * 25))
        y_max = max(int(point["count"]) for point in self._points)

        grid_pen = QPen(QColor("#e2e8f0"), 1)
        axis_pen = QPen(QColor("#475569"), 1.5)
        label_color = QColor("#334155")

        painter.setPen(grid_pen)
        for x_value in range(0, x_max + 1, 25):
            x = plot.left() + plot.width() * x_value / x_max
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            painter.setPen(label_color)
            painter.drawText(
                QRectF(x - 24, plot.bottom() + 7, 48, 20),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                str(x_value),
            )
            painter.setPen(grid_pen)

        for y_value in range(0, y_max + 1):
            y = self._y_position(plot, y_value, y_max)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(label_color)
            painter.drawText(
                QRectF(35, y - 10, 27, 20),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                str(y_value),
            )
            painter.setPen(grid_pen)

        painter.setPen(axis_pen)
        painter.drawLine(plot.bottomLeft(), plot.bottomRight())
        painter.drawLine(plot.bottomLeft(), plot.topLeft())
        painter.setPen(label_color)
        painter.drawText(
            QRectF(plot.left(), self.height() - 28, plot.width(), 22),
            Qt.AlignmentFlag.AlignCenter,
            "想定時間に対する実績進捗度合（%）",
        )
        painter.save()
        painter.translate(16, plot.center().y())
        painter.rotate(-90)
        painter.drawText(
            QRectF(-plot.height() / 2, -12, plot.height(), 24),
            Qt.AlignmentFlag.AlignCenter,
            "タスク数",
        )
        painter.restore()

        self._hit_points = []
        for point in self._points:
            x = plot.left() + plot.width() * min(float(point["progress"]), x_max) / x_max
            y = self._y_position(plot, int(point["count"]), y_max)
            center = QPointF(x, y)
            self._hit_points.append((center, point))

            path = QPainterPath()
            path.addEllipse(center, 6.5, 6.5)
            painter.fillPath(path, QColor("#2563eb"))
            painter.setPen(QPen(QColor("#1d4ed8"), 1))
            painter.drawPath(path)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        mouse_position = event.position()
        hovered = None
        for center, point in reversed(self._hit_points):
            delta = center - mouse_position
            if delta.x() * delta.x() + delta.y() * delta.y() <= 100:
                hovered = point
                break

        if hovered is None:
            self._last_hovered_key = None
            QToolTip.hideText()
            return

        hovered_key = (
            str(hovered["title"]),
            str(hovered["start_date"]),
            str(hovered["deadline_date"]),
        )
        if hovered_key == self._last_hovered_key:
            return
        self._last_hovered_key = hovered_key
        QToolTip.showText(
            event.globalPosition().toPoint(),
            f'タスク名: {hovered["title"]}\n'
            f'対象期間: {hovered["start_date"]} ～ {hovered["deadline_date"]}\n'
            f'進捗度合: {float(hovered["progress"]):.1f}%',
            self,
        )

    @staticmethod
    def _y_position(plot: QRectF, value: int, y_max: int) -> float:
        return plot.bottom() - plot.height() * value / max(y_max, 1)
