from app import acquire_single_instance_lock


def test_only_one_instance_can_hold_the_lock(tmp_path) -> None:
    lock_path = str(tmp_path / "SelfcontrolPlanner.lock")
    first_lock = acquire_single_instance_lock(lock_path)

    assert first_lock is not None
    assert acquire_single_instance_lock(lock_path) is None

    first_lock.unlock()
    next_lock = acquire_single_instance_lock(lock_path)
    assert next_lock is not None
    next_lock.unlock()
