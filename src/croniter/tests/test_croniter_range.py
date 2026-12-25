#!/usr/bin/env python

import unittest
import zoneinfo
from datetime import date, datetime, timezone

import pytz

from croniter import (
    CroniterBadCronError,
    CroniterBadDateError,
    CroniterBadTypeRangeError,
    croniter,
    croniter_range,
)
from croniter.tests import base


class mydatetime(datetime):
    """."""


class CroniterRangeTest(base.TestCase):
    def test_1day_step(self):
        start = datetime(2016, 12, 2)
        stop = datetime(2016, 12, 10)
        fwd = list(croniter_range(start, stop, "0 0 * * *"))
        self.assertEqual(len(fwd), 9)
        self.assertEqual(fwd[0], start)
        self.assertEqual(fwd[-1], stop)
        # Test the same, but in reverse
        rev = list(croniter_range(stop, start, "0 0 * * *"))
        self.assertEqual(len(rev), 9)
        # Ensure forward/reverse are a mirror image
        rev.reverse()
        self.assertEqual(fwd, rev)

    def test_1day_step_no_ends(self):
        # Test without ends (exclusive)
        start = datetime(2016, 12, 2)
        stop = datetime(2016, 12, 10)
        fwd = list(croniter_range(start, stop, "0 0 * * *", exclude_ends=True))
        self.assertEqual(len(fwd), 7)
        self.assertNotEqual(fwd[0], start)
        self.assertNotEqual(fwd[-1], stop)
        # Test the same, but in reverse
        rev = list(croniter_range(stop, start, "0 0 * * *", exclude_ends=True))
        self.assertEqual(len(rev), 7)
        self.assertNotEqual(fwd[0], stop)
        self.assertNotEqual(fwd[-1], start)

    def test_1month_step(self):
        start = datetime(1982, 1, 1)
        stop = datetime(1983, 12, 31)
        res = list(croniter_range(start, stop, "0 0 1 * *"))
        self.assertEqual(len(res), 24)
        self.assertEqual(res[0], start)
        self.assertEqual(res[5].day, 1)
        self.assertEqual(res[-1], datetime(1983, 12, 1))

    def test_1minute_step_float(self):
        start = datetime(2000, 1, 1, 0, 0)
        stop = datetime(2000, 1, 1, 0, 1)
        res = list(croniter_range(start, stop, "* * * * *", ret_type=float))
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0], 946684800.0)
        self.assertEqual(res[-1] - res[0], 60)

    def test_auto_ret_type(self):
        data = [
            (datetime(2019, 1, 1), datetime(2020, 1, 1), datetime),
            (1552252218.0, 1591823311.0, float),
        ]
        for start, stop, rtype in data:
            ret = list(croniter_range(start, stop, "0 0 * * *"))
            self.assertIsInstance(ret[0], rtype)

    def test_invalid_ret_type(self):
        start = datetime(2019, 1, 1)
        stop = datetime(2019, 1, 3)
        for ret_type in (str, int, "float", 1):
            with self.assertRaises(TypeError):
                list(croniter_range(start, stop, "0 0 * * *", ret_type=ret_type))

    def test_input_type_exceptions(self):
        dt_start1 = datetime(2019, 1, 1)
        dt_stop1 = datetime(2020, 1, 1)
        f_start1 = 1552252218.0
        f_stop1 = 1591823311.0
        # Mix start/stop types
        with self.assertRaises(TypeError):
            list(croniter_range(dt_start1, f_stop1, "0 * * * *"), ret_type=datetime)
        with self.assertRaises(TypeError):
            list(croniter_range(f_start1, dt_stop1, "0 * * * *"))

    def test_timezone_dst_pytz(self):
        """Test across DST transition, which technically is a timzone change in pytz."""
        tz = pytz.timezone("America/New_York")
        start = tz.localize(datetime(2020, 10, 30))
        stop = tz.localize(datetime(2020, 11, 10))
        res = list(croniter_range(start, stop, "0 0 * * *"))
        self.assertNotEqual(res[0].tzinfo, res[-1].tzinfo)
        self.assertEqual(len(res), 12)

    def test_extra_hour_day_prio(self):
        """Test New York jumps forward: 2020-03-08 02:00 -> 03:00 (UTC-5 -> UTC-4)."""
        tz = zoneinfo.ZoneInfo("America/New_York")
        cron = "0 3 * * *"
        start = datetime(2020, 3, 7, tzinfo=tz)
        end = datetime(2020, 3, 11, tzinfo=tz)
        ret = [i.isoformat() for i in croniter_range(start, end, cron)]
        self.assertEqual(
            ret,
            [
                "2020-03-07T03:00:00-05:00",
                "2020-03-08T03:00:00-04:00",
                "2020-03-09T03:00:00-04:00",
                "2020-03-10T03:00:00-04:00",
            ],
        )

    def test_extra_hour_day_prio_pytz(self):
        """Test New York jumps forward: 2020-03-08 02:00 -> 03:00 (UTC-5 -> UTC-4)."""

        def datetime_tz(*args, **kw):
            """Defined this in another branch.  single-use-version"""
            tzinfo = kw.pop("tzinfo")
            return tzinfo.localize(datetime(*args))

        tz = pytz.timezone("America/New_York")
        cron = "0 3 * * *"
        start = datetime_tz(2020, 3, 7, tzinfo=tz)
        end = datetime_tz(2020, 3, 11, tzinfo=tz)
        ret = [i.isoformat() for i in croniter_range(start, end, cron)]
        self.assertEqual(
            ret,
            [
                "2020-03-07T03:00:00-05:00",
                "2020-03-08T03:00:00-04:00",
                "2020-03-09T03:00:00-04:00",
                "2020-03-10T03:00:00-04:00",
            ],
        )

    def test_issue145_getnext(self):
        # Example of quarterly event cron schedule
        start = datetime(2020, 9, 24)
        cron = "0 13 8 1,4,7,10 wed"
        with self.assertRaises(CroniterBadDateError):
            it = croniter(cron, start, day_or=False, max_years_between_matches=1)
            it.get_next()
        # New functionality (0.3.35) allowing croniter to find spare matches of cron
        # patterns across multiple years
        it = croniter(cron, start, day_or=False, max_years_between_matches=5)
        self.assertEqual(it.get_next(datetime), datetime(2025, 1, 8, 13))

    def test_issue145_range(self):
        cron = "0 13 8 1,4,7,10 wed"
        matches = list(
            croniter_range(datetime(2020, 1, 1), datetime(2020, 12, 31), cron, day_or=False)
        )
        self.assertEqual(len(matches), 3)
        self.assertEqual(matches[0], datetime(2020, 1, 8, 13))
        self.assertEqual(matches[1], datetime(2020, 4, 8, 13))
        self.assertEqual(matches[2], datetime(2020, 7, 8, 13))

        # No matches within this range; therefore expect empty list
        matches = list(
            croniter_range(datetime(2020, 9, 30), datetime(2020, 10, 30), cron, day_or=False)
        )
        self.assertEqual(len(matches), 0)

    def test_croniter_range_derived_class(self):
        # trivial example extending croniter

        class croniter_nosec(croniter):
            """Like croniter, but it forbids second-level cron expressions."""

            @classmethod
            def expand(cls, expr_format, *args, **kwargs):
                if len(expr_format.split()) == 6:
                    raise CroniterBadCronError("Expected 'min hour day mon dow'")
                return croniter.expand(expr_format, *args, **kwargs)

        cron = "0 13 8 1,4,7,10 wed"
        matches = list(
            croniter_range(
                datetime(2020, 1, 1),
                datetime(2020, 12, 31),
                cron,
                day_or=False,
                _croniter=croniter_nosec,
            )
        )
        self.assertEqual(len(matches), 3)

        cron = "0 1 8 1,15,L wed 15,45"
        with self.assertRaises(CroniterBadCronError):
            # Should fail using the custom class that forbids the seconds expression
            croniter_nosec(cron)

        with self.assertRaises(CroniterBadCronError):
            # Should similarly fail because the custom class rejects seconds expr
            i = croniter_range(
                datetime(2020, 1, 1), datetime(2020, 12, 31), cron, _croniter=croniter_nosec
            )
            next(i)

    def test_dt_types(self):
        start = mydatetime(2020, 9, 24)
        stop = datetime(2020, 9, 28)
        try:
            list(croniter_range(start, stop, "0 0 * * *"))
        except CroniterBadTypeRangeError:
            self.fail("should not be triggered")

    def test_mixed_int_and_float_timestamps(self):
        # An int and a float are both UNIX timestamps, e.g. 0 and time.time().
        expected = [0.0, 86400.0, 172800.0]
        self.assertEqual(list(croniter_range(0, 172800.0, "0 0 * * *")), expected)
        self.assertEqual(list(croniter_range(0.0, 172800, "0 0 * * *")), expected)
        self.assertEqual(list(croniter_range(172800, 0.0, "0 0 * * *")), expected[::-1])

    def test_mixed_date_and_datetime(self):
        # A datetime is a date subclass, but the two cannot be compared, so this used
        # to fail with a bare "'<' not supported" TypeError.
        with self.assertRaises(CroniterBadTypeRangeError):
            list(croniter_range(datetime(2020, 1, 1), date(2020, 1, 3), "0 0 * * *"))
        with self.assertRaises(CroniterBadTypeRangeError):
            list(croniter_range(date(2020, 1, 1), datetime(2020, 1, 3), "0 0 * * *"))

    def test_mixed_naive_and_aware_datetime(self):
        # Both bounds are datetimes, but a naive one cannot be ordered against an
        # aware one, so this used to fail with a bare "can't compare offset-naive
        # and offset-aware datetimes" TypeError on the first next().
        naive = datetime(2020, 1, 1)
        aware = datetime(2020, 1, 3, tzinfo=timezone.utc)
        with self.assertRaises(CroniterBadTypeRangeError):
            list(croniter_range(naive, aware, "0 0 * * *"))
        with self.assertRaises(CroniterBadTypeRangeError):
            list(croniter_range(aware, naive, "0 0 * * *"))
        # Two aware bounds are ordered as instants, so different zones still work.
        paris = zoneinfo.ZoneInfo("Europe/Paris")
        self.assertEqual(
            list(croniter_range(aware, datetime(2020, 1, 5, 1, tzinfo=paris), "0 0 * * *")),
            [
                datetime(2020, 1, 3, tzinfo=timezone.utc),
                datetime(2020, 1, 4, tzinfo=timezone.utc),
                datetime(2020, 1, 5, tzinfo=timezone.utc),
            ],
        )

    def test_configure_second_location(self):
        start = datetime(2016, 12, 2, 0, 0, 0)
        stop = datetime(2016, 12, 2, 0, 1, 0)
        fwd = list(croniter_range(start, stop, "*/20 * * * * *", second_at_beginning=True))
        self.assertEqual(len(fwd), 4)
        self.assertEqual(fwd[0], start)
        self.assertEqual(fwd[-1], stop)

    def test_impossible_day_of_month_does_not_empty_the_range(self):
        # croniter_range swallows CroniterBadDateError too, so an aborted schedule
        # silently yields nothing instead of the dates the day-of-week half matches.
        start = datetime(2026, 2, 1)
        stop = datetime(2026, 3, 1)
        fwd = list(croniter_range(start, stop, "0 0 31 2 0"))
        self.assertEqual(
            [(d.month, d.day) for d in fwd],
            [(2, 1), (2, 8), (2, 15), (2, 22)],
        )

    def test_fold_does_not_truncate_the_range(self):
        """Both bounds sit in the repeated hour, so the wall clock runs backwards."""
        tz = zoneinfo.ZoneInfo("Australia/Sydney")
        start = datetime(2019, 4, 7, 2, 22, tzinfo=tz)  # +11:00, UTC 15:22
        stop = datetime(2019, 4, 7, 2, 26, tzinfo=tz, fold=1)  # +10:00, UTC 16:26
        fwd = list(croniter_range(start, stop, "*/13 * * * *"))
        self.assertEqual(
            [d.isoformat() for d in fwd],
            [
                "2019-04-07T02:26:00+11:00",
                "2019-04-07T02:39:00+11:00",
                "2019-04-07T02:52:00+11:00",
                "2019-04-07T02:00:00+10:00",
                "2019-04-07T02:13:00+10:00",
                "2019-04-07T02:26:00+10:00",
            ],
        )
        excl = list(croniter_range(start, stop, "*/13 * * * *", exclude_ends=True))
        self.assertEqual([d.isoformat() for d in excl], [d.isoformat() for d in fwd[:-1]])

    def test_offset_change_does_not_yield_outside_the_range(self):
        """Bounds straddling spring-forward carry different offsets; fold is not involved."""
        tz = zoneinfo.ZoneInfo("Europe/London")
        lower = datetime(2018, 3, 25, 1, 15, tzinfo=tz)  # GMT, UTC 01:15
        upper = datetime(2018, 3, 25, 5, 0, tzinfo=tz)  # BST, UTC 04:00
        rev = list(croniter_range(upper, lower, "0 * * * *"))
        self.assertEqual(
            [d.isoformat() for d in rev],
            [
                "2018-03-25T05:00:00+01:00",
                "2018-03-25T04:00:00+01:00",
                "2018-03-25T03:00:00+01:00",
            ],
        )

    def test_direction_follows_the_instants_not_the_wall_clock(self):
        """stop is after start in real time but earlier on the wall clock."""
        tz = zoneinfo.ZoneInfo("Australia/Sydney")
        start = datetime(2019, 4, 7, 2, 39, tzinfo=tz)  # +11:00, UTC 15:39
        stop = datetime(2019, 4, 7, 2, 26, tzinfo=tz, fold=1)  # +10:00, UTC 16:26
        fwd = list(croniter_range(start, stop, "*/13 * * * *"))
        self.assertEqual(
            [d.isoformat() for d in fwd],
            [
                "2019-04-07T02:39:00+11:00",
                "2019-04-07T02:52:00+11:00",
                "2019-04-07T02:00:00+10:00",
                "2019-04-07T02:13:00+10:00",
                "2019-04-07T02:26:00+10:00",
            ],
        )

    def test_date_bounds(self):
        days = [datetime(2020, 1, 1), datetime(2020, 1, 2), datetime(2020, 1, 3)]
        fwd = list(croniter_range(date(2020, 1, 1), date(2020, 1, 3), "0 0 * * *"))
        self.assertEqual(fwd, days)
        rev = list(croniter_range(date(2020, 1, 3), date(2020, 1, 1), "0 0 * * *"))
        self.assertEqual(rev, days[::-1])

    def test_expand_from_start_time_phases_on_the_requested_start(self):
        # The microsecond the ends-inclusive nudge takes off the start used to reach
        # the expansion, so */15 phased on minute 59 of the previous day.
        start = datetime(2024, 1, 1, 0, 0)
        stop = datetime(2024, 1, 1, 1, 0)
        fwd = list(croniter_range(start, stop, "*/15 * * * *", expand_from_start_time=True))
        self.assertEqual(
            fwd,
            [
                datetime(2024, 1, 1, 0, 0),
                datetime(2024, 1, 1, 0, 15),
                datetime(2024, 1, 1, 0, 30),
                datetime(2024, 1, 1, 0, 45),
                datetime(2024, 1, 1, 1, 0),
            ],
        )
        self.assertEqual(
            croniter("*/15 * * * *", start, expand_from_start_time=True).expanded[0],
            [0, 15, 30, 45],
        )

    def test_expand_from_start_time_keeps_the_start_of_an_hour_cycle(self):
        # Same shift one field up: hours phased on 23 and the interval came back
        # empty although the start itself is a fire time.
        start = datetime(2024, 1, 1, 0, 0)
        stop = datetime(2024, 1, 1, 2, 0)
        fwd = list(croniter_range(start, stop, "0 */5 * * *", expand_from_start_time=True))
        self.assertEqual(fwd, [datetime(2024, 1, 1, 0, 0)])

    def test_expand_from_start_time_with_excluded_ends(self):
        # exclude_ends does not nudge the start, so this one was right before and
        # has to stay right.
        start = datetime(2024, 1, 1, 0, 7)
        stop = datetime(2024, 1, 1, 1, 7)
        fwd = list(
            croniter_range(
                start, stop, "*/15 * * * *", exclude_ends=True, expand_from_start_time=True
            )
        )
        self.assertEqual(
            fwd,
            [
                datetime(2024, 1, 1, 0, 22),
                datetime(2024, 1, 1, 0, 37),
                datetime(2024, 1, 1, 0, 52),
            ],
        )

    def test_expand_from_start_time_with_date_bounds(self):
        # A date start is not a datetime until the nudge makes it one, so the
        # expansion takes the midnight of the requested day.
        start, stop = date(2024, 1, 1), date(2024, 1, 2)
        expected = [datetime(2024, 1, 1, h) for h in (0, 5, 10, 15, 20)] + [datetime(2024, 1, 2)]
        self.assertEqual(list(croniter_range(start, stop, "0 */5 * * *")), expected)
        self.assertEqual(
            list(croniter_range(start, stop, "0 */5 * * *", expand_from_start_time=True)),
            expected,
        )

    def test_year_range(self):
        start = datetime(2010, 1, 1)
        stop = datetime(2030, 1, 1)
        fwd = list(croniter_range(start, stop, "0 0 1 1 ? 0 2020-2024,2028"))
        self.assertEqual(len(fwd), 6)
        self.assertEqual(fwd[0], datetime(2020, 1, 1))
        self.assertEqual(fwd[-1], datetime(2028, 1, 1))


if __name__ == "__main__":
    unittest.main()
