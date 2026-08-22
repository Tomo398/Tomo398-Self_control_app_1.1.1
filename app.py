from __future__ import annotations

import sys

from PySide6.QtCore import QDir, QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from data.db import init_db
from ui.main_window import MainWindow


def acquire_single_instance_lock(lock_path: str) -> QLockFile | None:
    lock = QLockFile(lock_path)
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return None
    return lock


def main() -> int:
    app = QApplication(sys.argv)
    lock_path = QDir(QDir.tempPath()).absoluteFilePath("SelfcontrolPlanner.lock")
    instance_lock = acquire_single_instance_lock(lock_path)
    if instance_lock is None:
        QMessageBox.information(
            None,
            "Selfcontrol Planner",
            "Selfcontrol Plannerは既に起動しています。",
        )
        return 1

    init_db()
    app.setQuitOnLastWindowClosed(False)
    window = MainWindow()
    window.show()
    exit_code = app.exec()
    instance_lock.unlock()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
