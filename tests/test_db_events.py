from data.db import init_db, insert_event, list_events_between


def test_list_events_between_includes_events_overlapping_month(tmp_path) -> None:
    db_path = tmp_path / "app.db"
    init_db(db_path=db_path)
    included_id = insert_event(
        "B",
        "Overnight meeting",
        "2026-07-31T23:30:00",
        "2026-08-01T01:00:00",
        db_path=db_path,
    )
    insert_event(
        "B",
        "Outside",
        "2026-09-01T10:00:00",
        "2026-09-01T11:00:00",
        db_path=db_path,
    )

    events = list_events_between("2026-08-01", "2026-08-31", db_path=db_path)

    assert [event["id"] for event in events] == [included_id]
