#!/usr/bin/env python3
"""Tests for the Dashboard's time attribution. Stdlib only: python3 -m unittest test_build -v"""
import unittest
from build import attribute_time, project_of, label_of

M = lambda h, m: h * 60 + m          # minute-of-day
E = lambda t, p: (t, p, "sid", "")   # a typed message, as build_days lays them out


class TestAttributeTime(unittest.TestCase):
    def test_next_typed_message_ends_previous_block(self):
        """13:00 on A then 13:12 on B — those 12 minutes belong to A, not B."""
        evs = [E(M(13, 0), "A"), E(M(13, 12), "B")]
        out = attribute_time(evs, {}, offtime=15)
        self.assertEqual(out["A"]["m"], 12)

    def test_gap_within_offtime_is_fully_charged(self):
        """Under the cut-off the whole span counts — thinking and waiting are still work."""
        evs = [E(M(9, 0), "A"), E(M(9, 14), "A")]
        self.assertEqual(attribute_time(evs, {}, offtime=15)["A"]["m"], 14)

    def test_overflow_ends_at_last_model_turn(self):
        """Walked away: B ends at the model's last turn (13:20), not at 14:15."""
        evs = [E(M(13, 12), "B"), E(M(14, 15), "B")]
        out = attribute_time(evs, {"B": [M(13, 14), M(13, 20)]}, offtime=15)
        self.assertEqual(out["B"]["m"], 8)          # 13:12 -> 13:20
        self.assertEqual(out["B"]["cm"], 8)         # and that is also the Claude time

    def test_overflow_is_capped_at_offtime(self):
        """An unattended agent running long can't bank more than the cut-off."""
        evs = [E(M(13, 12), "B"), E(M(16, 0), "B")]
        out = attribute_time(evs, {"B": [M(13, 40)]}, offtime=15)
        self.assertEqual(out["B"]["m"], 15)         # capped, not 28
        self.assertEqual(out["B"]["cm"], 28)        # Claude time is uncapped — it really ran

    def test_overflow_with_no_model_turn_charges_nothing(self):
        """Typed and immediately left, model never answered — no time is invented."""
        evs = [E(M(13, 0), "A"), E(M(15, 0), "A")]
        self.assertEqual(attribute_time(evs, {}, offtime=15)["A"]["m"], 0)

    def test_full_worked_example(self):
        """The whole scenario end to end, as specified."""
        evs = [E(M(13, 0), "A"), E(M(13, 12), "B"), E(M(14, 15), "B")]
        out = attribute_time(evs, {"B": [M(13, 20)]}, offtime=15)
        self.assertEqual(out["A"]["m"], 12)
        self.assertEqual(out["B"]["m"], 8)

    def test_last_message_of_day_uses_model_turns(self):
        """Nothing follows the final message, so its block ends where the model stopped."""
        evs = [E(M(23, 0), "A")]
        self.assertEqual(attribute_time(evs, {"A": [M(23, 6)]}, offtime=15)["A"]["m"], 6)

    def test_turns_of_other_projects_do_not_leak(self):
        """A parallel agent on B must not extend A's block."""
        evs = [E(M(13, 0), "A"), E(M(14, 0), "A")]
        out = attribute_time(evs, {"B": [M(13, 30)]}, offtime=15)
        self.assertEqual(out["A"]["m"], 0)

    def test_claude_time_can_exceed_tracked_time(self):
        """Unattended runs: the model worked longer than the cut-off credits you for."""
        evs = [E(M(10, 0), "A"), E(M(12, 0), "A")]
        out = attribute_time(evs, {"A": [M(10, 45)]}, offtime=15)
        self.assertLess(out["A"]["m"], out["A"]["cm"])

    def test_interleaved_projects_each_get_their_own_span(self):
        evs = [E(M(9, 0), "A"), E(M(9, 5), "B"), E(M(9, 9), "A"), E(M(9, 20), "B")]
        out = attribute_time(evs, {}, offtime=15)
        self.assertEqual(out["A"]["m"], 5 + 11)   # 9:00-9:05 and 9:09-9:20
        self.assertEqual(out["B"]["m"], 4)        # 9:05-9:09

    def test_empty_day(self):
        self.assertEqual(attribute_time([], {}, offtime=15), {})


class TestProjectOf(unittest.TestCase):
    def test_nested_container_dirs_are_skipped(self):
        self.assertEqual(project_of("/Users/x/dev/clients/acme"), "acme")

    def test_plain_dev_child(self):
        self.assertEqual(project_of("/Users/x/dev/trace"), "trace")

    def test_outside_dev_falls_back_to_basename(self):
        self.assertEqual(project_of("/opt/thing"), "thing")

    def test_empty_cwd(self):
        self.assertEqual(project_of(""), "unknown")

    def test_short_labels_uppercase(self):
        self.assertEqual(label_of("itc"), "ITC")
        self.assertEqual(label_of("trace"), "Trace")


if __name__ == "__main__":
    unittest.main()
