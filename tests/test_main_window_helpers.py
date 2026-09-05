from ui.main_window import _is_persistent_reminder


def test_missing_daily_gantt_reminder_is_persistent() -> None:
    assert _is_persistent_reminder(
        "今日の日単位ガントチャートを入力してください"
    )


def test_b_and_weekly_c_advance_reminders_are_persistent() -> None:
    assert _is_persistent_reminder("B予定「会議」の開始10分前です。")
    assert _is_persistent_reminder("C予定「通院」の開始30分前です。")


def test_other_reminders_keep_the_normal_timeout() -> None:
    assert not _is_persistent_reminder("今日の予定を確認してください")
    assert not _is_persistent_reminder("今日のAログを入力してください")
    assert not _is_persistent_reminder("B/C予定「会議」が始まります。")
