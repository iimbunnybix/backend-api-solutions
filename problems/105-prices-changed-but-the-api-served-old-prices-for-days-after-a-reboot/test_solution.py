import unittest

from solution import (PRICE_TTL_SECONDS, HostClock, LocalCache, load_snapshot,
                      naive_load_snapshot, naive_save_snapshot, save_snapshot)

START_WALL = 1_800_000_000.0
TEN_DAYS = 10 * 24 * 3600.0
REBOOT_SECONDS = 60.0


def cache_on_long_running_host() -> tuple[HostClock, LocalCache]:
    """A host that has been up for 10 days caches one price."""
    clock = HostClock(START_WALL, uptime_seconds=TEN_DAYS)
    cache = LocalCache(clock)
    cache.set("sku-123", 19.99)
    return clock, cache


def clock_after_reboot(old_clock: HostClock) -> HostClock:
    """Same host after a 60 s reboot: wall time moved on, uptime restarted."""
    return HostClock(old_clock.wall() + REBOOT_SECONDS, uptime_seconds=REBOOT_SECONDS)


class ReproduceProblem(unittest.TestCase):
    def test_entry_saved_before_reboot_lives_for_days_after_it(self):
        old_clock, cache = cache_on_long_running_host()
        snapshot = naive_save_snapshot(cache)
        new_clock = clock_after_reboot(old_clock)
        restored = naive_load_snapshot(snapshot, new_clock)
        new_clock.advance(9 * 24 * 3600)
        # Nine days later the 5-minute price is still served.
        self.assertEqual(restored.get("sku-123"), 19.99)

    def test_snapshot_moved_to_longer_running_host_is_all_expired(self):
        clock = HostClock(START_WALL, uptime_seconds=100.0)
        cache = LocalCache(clock)
        cache.set("sku-123", 19.99)
        other_host = HostClock(START_WALL + 1, uptime_seconds=TEN_DAYS)
        restored = naive_load_snapshot(naive_save_snapshot(cache), other_host)
        self.assertIsNone(restored.get("sku-123"))


class FixSnapshot(unittest.TestCase):
    def test_entry_expires_on_time_after_reboot(self):
        old_clock, cache = cache_on_long_running_host()
        old_clock.advance(100)
        new_clock = clock_after_reboot(old_clock)
        restored = load_snapshot(save_snapshot(cache), new_clock)
        # 300 s TTL - 100 s used - 60 s reboot = 140 s left.
        self.assertAlmostEqual(restored.remaining_seconds("sku-123"), 140.0)
        new_clock.advance(139)
        self.assertEqual(restored.get("sku-123"), 19.99)
        new_clock.advance(1)
        self.assertIsNone(restored.get("sku-123"))

    def test_entry_survives_move_to_longer_running_host(self):
        clock = HostClock(START_WALL, uptime_seconds=100.0)
        cache = LocalCache(clock)
        cache.set("sku-123", 19.99)
        other_host = HostClock(START_WALL + 1, uptime_seconds=TEN_DAYS)
        restored = load_snapshot(save_snapshot(cache), other_host)
        self.assertEqual(restored.get("sku-123"), 19.99)

    def test_expired_entries_are_not_saved(self):
        clock, cache = cache_on_long_running_host()
        clock.advance(PRICE_TTL_SECONDS)
        self.assertEqual(save_snapshot(cache), {})

    def test_reboot_longer_than_ttl_drops_the_entry(self):
        old_clock, cache = cache_on_long_running_host()
        snapshot = save_snapshot(cache)
        late_clock = HostClock(old_clock.wall() + PRICE_TTL_SECONDS + 1, uptime_seconds=30)
        self.assertIsNone(load_snapshot(snapshot, late_clock).get("sku-123"))

    def test_wall_clock_set_back_cannot_extend_life_beyond_ttl(self):
        old_clock, cache = cache_on_long_running_host()
        snapshot = save_snapshot(cache)
        # New host's wall clock is a day behind (bad NTP after reboot).
        behind_clock = HostClock(old_clock.wall() - 24 * 3600, uptime_seconds=30)
        restored = load_snapshot(snapshot, behind_clock)
        self.assertLessEqual(restored.remaining_seconds("sku-123"), PRICE_TTL_SECONDS)

    def test_old_format_snapshot_is_ignored_instead_of_trusted(self):
        old_clock, cache = cache_on_long_running_host()
        legacy_snapshot = naive_save_snapshot(cache)
        restored = load_snapshot(legacy_snapshot, clock_after_reboot(old_clock))
        self.assertIsNone(restored.get("sku-123"))


if __name__ == "__main__":
    unittest.main()
