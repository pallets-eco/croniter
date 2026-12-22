#!/usr/bin/env python

import numbers
import os
import random
import subprocess
import sys
import unittest
from unittest import mock
import zoneinfo
from datetime import date, datetime, timedelta, timezone
from functools import partial
from time import sleep

import dateutil.tz
import pytz

from croniter import (
    CroniterBadCronError,
    CroniterBadDateError,
    CroniterBadTypeRangeError,
    CroniterNotAlphaError,
    CroniterUnsupportedSyntaxError,
    croniter,
    croniter_range,
    datetime_to_timestamp,
)
from croniter.croniter import VALID_LEN_EXPRESSION
from croniter.tests import base


class CroniterTest(base.TestCase):
    def test_issue_312_iter_returns_a_generator(self):
        base = datetime(2024, 1, 15, 10, 30)
        c = croniter("*/15 * * * *", base)
        it = c.iter(datetime)
        self.assertEqual(
            [next(it) for _ in range(3)],
            [
                datetime(2024, 1, 15, 10, 45),
                datetime(2024, 1, 15, 11, 0),
                datetime(2024, 1, 15, 11, 15),
            ],
        )
        # the direction follows _is_prev, like the object's own iteration
        c_prev = croniter("*/15 * * * *", base, is_prev=True)
        self.assertEqual(next(c_prev.iter(datetime)), datetime(2024, 1, 15, 10, 15))
        # arguments are forwarded, not silently dropped
        self.assertIsInstance(next(c.iter(datetime)), datetime)

    def test_issue_313_get_prev_rejects_start_time_with_expand_from_start_time(self):
        c = croniter("*/15 * * * *", datetime(2024, 1, 15, 10, 30), expand_from_start_time=True)
        with self.assertRaises(ValueError) as ctx:
            c.get_prev(datetime, start_time=datetime(2024, 2, 1))
        self.assertIn("expand_from_start_time", str(ctx.exception))
        # The generators share the guard: it fires on their first step.
        for gen in (c.all_next, c.all_prev):
            with self.assertRaises(ValueError):
                next(gen(datetime, start_time=datetime(2024, 2, 1)))
        # Without a start_time, iteration is unaffected.
        self.assertEqual(c.get_next(datetime), datetime(2024, 1, 15, 10, 45))

    def test_epoch_start_time_rejected_with_expand_from_start_time(self):
        # 0 and 0.0 are valid UNIX timestamps, so they must hit the same
        # guard as any other explicit start_time instead of silently
        # re-anchoring iteration at the epoch.
        for start_time in (0, 0.0):
            for method in ("get_next", "get_prev"):
                c = croniter(
                    "*/15 * * * *",
                    datetime(2024, 7, 11, 10, 7),
                    expand_from_start_time=True,
                )
                with self.assertRaises(ValueError) as ctx:
                    getattr(c, method)(datetime, start_time=start_time)
                self.assertIn("expand_from_start_time", str(ctx.exception))
            # The generators share the guard.
            c = croniter(
                "*/15 * * * *",
                datetime(2024, 7, 11, 10, 7),
                expand_from_start_time=True,
            )
            for gen in (c.all_next, c.all_prev):
                with self.assertRaises(ValueError):
                    next(gen(datetime, start_time=start_time))

    def test_second_sec(self):
        base = datetime(2012, 4, 6, 13, 26, 10)
        itr = croniter("* * * * * 15,25", base)
        n = itr.get_next(datetime)
        self.assertEqual(15, n.second)
        n = itr.get_next(datetime)
        self.assertEqual(25, n.second)
        n = itr.get_next(datetime)
        self.assertEqual(15, n.second)
        self.assertEqual(27, n.minute)

    def test_second(self):
        base = datetime(2012, 4, 6, 13, 26, 10)
        itr = croniter("*/1 * * * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(base.year, n1.year)
        self.assertEqual(base.month, n1.month)
        self.assertEqual(base.day, n1.day)
        self.assertEqual(base.hour, n1.hour)
        self.assertEqual(base.minute, n1.minute)
        self.assertEqual(base.second + 1, n1.second)

    def test_second_repeat(self):
        base = datetime(2012, 4, 6, 13, 26, 36)
        itr = croniter("* * * * * */15", base)
        n1 = itr.get_next(datetime)
        n2 = itr.get_next(datetime)
        n3 = itr.get_next(datetime)
        self.assertEqual(base.year, n1.year)
        self.assertEqual(base.month, n1.month)
        self.assertEqual(base.day, n1.day)
        self.assertEqual(base.hour, n1.hour)
        self.assertEqual(base.minute, n1.minute)
        self.assertEqual(45, n1.second)
        self.assertEqual(base.year, n2.year)
        self.assertEqual(base.month, n2.month)
        self.assertEqual(base.day, n2.day)
        self.assertEqual(base.hour, n2.hour)
        self.assertEqual(base.minute + 1, n2.minute)
        self.assertEqual(0, n2.second)
        self.assertEqual(base.year, n3.year)
        self.assertEqual(base.month, n3.month)
        self.assertEqual(base.day, n3.day)
        self.assertEqual(base.hour, n3.hour)
        self.assertEqual(base.minute + 1, n3.minute)
        self.assertEqual(15, n3.second)

    def test_minute(self):
        # minute asterisk
        base = datetime(2010, 1, 23, 12, 18)
        itr = croniter("*/1 * * * *", base)
        n1 = itr.get_next(datetime)  # 19
        self.assertEqual(base.year, n1.year)
        self.assertEqual(base.month, n1.month)
        self.assertEqual(base.day, n1.day)
        self.assertEqual(base.hour, n1.hour)
        self.assertEqual(base.minute, n1.minute - 1)
        for i in range(39):  # ~ 58
            itr.get_next()
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.minute, 59)
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.minute, 0)
        self.assertEqual(n3.hour, 13)

        itr = croniter("*/5 * * * *", base)
        n4 = itr.get_next(datetime)
        self.assertEqual(n4.minute, 20)
        for i in range(6):
            itr.get_next()
        n5 = itr.get_next(datetime)
        self.assertEqual(n5.minute, 55)
        n6 = itr.get_next(datetime)
        self.assertEqual(n6.minute, 0)
        self.assertEqual(n6.hour, 13)

    def test_hour(self):
        base = datetime(2010, 1, 24, 12, 2)
        itr = croniter("0 */3 * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.hour, 15)
        self.assertEqual(n1.minute, 0)
        for i in range(2):
            itr.get_next()
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.hour, 0)
        self.assertEqual(n2.day, 25)

    def test_day(self):
        base = datetime(2010, 2, 24, 12, 9)
        itr = croniter("0 0 */3 * *", base)
        n1 = itr.get_next(datetime)
        # 1 4 7 10 13 16 19 22 25 28
        self.assertEqual(n1.day, 25)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.day, 28)
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.day, 1)
        self.assertEqual(n3.month, 3)

        # test leap year
        base = datetime(1996, 2, 27)
        itr = croniter("0 0 * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.day, 28)
        self.assertEqual(n1.month, 2)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.day, 29)
        self.assertEqual(n2.month, 2)

        base2 = datetime(2000, 2, 27)
        itr2 = croniter("0 0 * * *", base2)
        n3 = itr2.get_next(datetime)
        self.assertEqual(n3.day, 28)
        self.assertEqual(n3.month, 2)
        n4 = itr2.get_next(datetime)
        self.assertEqual(n4.day, 29)
        self.assertEqual(n4.month, 2)

    def test_day2(self):
        base3 = datetime(2024, 2, 28)
        itr2 = croniter("* * 29 2 *", base3)
        n3 = itr2.get_prev(datetime)
        self.assertEqual(n3.year, 2020)
        self.assertEqual(n3.month, 2)
        self.assertEqual(n3.day, 29)

    def test_weekday(self):
        base = datetime(2010, 2, 25)
        itr = croniter("0 0 * * sat", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.isoweekday(), 6)
        self.assertEqual(n1.day, 27)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.isoweekday(), 6)
        self.assertEqual(n2.day, 6)
        self.assertEqual(n2.month, 3)

        base = datetime(2010, 1, 25)
        itr = croniter("0 0 1 * wed", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 1)
        self.assertEqual(n1.day, 27)
        self.assertEqual(n1.year, 2010)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 2)
        self.assertEqual(n2.day, 1)
        self.assertEqual(n2.year, 2010)
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.month, 2)
        self.assertEqual(n3.day, 3)
        self.assertEqual(n3.year, 2010)

    def test_nth_weekday(self):
        base = datetime(2010, 2, 25)
        itr = croniter("0 0 * * sat#1", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.isoweekday(), 6)
        self.assertEqual(n1.day, 6)
        self.assertEqual(n1.month, 3)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.isoweekday(), 6)
        self.assertEqual(n2.day, 3)
        self.assertEqual(n2.month, 4)

        base = datetime(2010, 1, 25)
        itr = croniter("0 0 * * wed#5", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 3)
        self.assertEqual(n1.day, 31)
        self.assertEqual(n1.year, 2010)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 6)
        self.assertEqual(n2.day, 30)
        self.assertEqual(n2.year, 2010)
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.month, 9)
        self.assertEqual(n3.day, 29)
        self.assertEqual(n3.year, 2010)

    def test_nth_weekday_numeric_range(self):
        # Numeric weekday ranges with '#' must parse exactly like the equivalent
        # name ranges: digits and names are interchangeable everywhere else
        # ('1-3' == 'mon-wed', '7' == 'sun'), but '1-3#2' used to be rejected
        # with CroniterNotAlphaError while 'mon-wed#2' worked.
        self.assertEqual(
            croniter.expand("0 0 * * 1-3#2"),
            croniter.expand("0 0 * * mon-wed#2"),
        )
        self.assertEqual(
            croniter.expand("0 0 * * 0-6#2"),
            croniter.expand("0 0 * * sun-sat#2"),
        )
        self.assertTrue(croniter.is_valid("0 0 * * 1-3#2"))
        self.assertFalse(croniter.is_valid("0 0 * * 1-9#2"))

        base = datetime(2010, 2, 25)
        itr = croniter("0 0 * * 1-3#2", base, ret_type=datetime)
        n1 = itr.get_next()
        self.assertEqual((n1.month, n1.day), (3, 8))  # 2nd Monday of March 2010
        n2 = itr.get_next()
        self.assertEqual((n2.month, n2.day), (3, 9))  # 2nd Tuesday of March 2010
        n3 = itr.get_next()
        self.assertEqual((n3.month, n3.day), (3, 10))  # 2nd Wednesday of March 2010

    def test_weekday_day_or_with_impossible_day_of_month(self):
        # A day-of-month that never occurs in the given month does not
        # invalidate the expression -- the day-of-week half of the union
        # still matches. "0 0 31 2 0" means "every Sunday in February".
        for expr, expected in (
            ("0 0 31 2 0", [(2026, 2, 1), (2026, 2, 8), (2026, 2, 15)]),
            ("0 0 30 2 0", [(2026, 2, 1), (2026, 2, 8), (2026, 2, 15)]),
            ("0 0 31 4 0", [(2026, 4, 5), (2026, 4, 12), (2026, 4, 19)]),
        ):
            itr = croniter(expr, datetime(2026, 1, 1))
            got = [itr.get_next(datetime) for _ in range(3)]
            self.assertEqual([(d.year, d.month, d.day) for d in got], expected, expr)

    def test_weekday_day_or_with_impossible_day_of_month_prev(self):
        itr = croniter("0 0 31 2 0", datetime(2026, 3, 1))
        got = [itr.get_prev(datetime) for _ in range(3)]
        self.assertEqual(
            [(d.year, d.month, d.day) for d in got],
            [(2026, 2, 22), (2026, 2, 15), (2026, 2, 8)],
        )

    def test_date_arithmetic_past_calendar_bounds_raises_croniter_error(self):
        # Searching past datetime.max or before datetime.min must surface the
        # documented CroniterBadDateError, not a bare OverflowError or ValueError.
        for expr in ("* * * * *", "0 0 1 * *"):
            itr = croniter(expr, datetime(9999, 12, 31, 23, 59))
            with self.assertRaises(CroniterBadDateError, msg=expr):
                itr.get_next(datetime)

            itr = croniter(expr, datetime(1, 1, 1, 0, 0))
            with self.assertRaises(CroniterBadDateError, msg=expr):
                itr.get_prev(datetime)

    def test_year_wrap_past_calendar_bounds_raises_croniter_error(self):
        # The next leap day after 9996-02-29 is in 10004, past datetime.max.
        itr = croniter("0 0 29 2 *", datetime(9996, 3, 1))
        with self.assertRaises(CroniterBadDateError) as ctx:
            itr.get_next(datetime)
        self.assertEqual(str(ctx.exception), "failed to find next date")

        itr = croniter("0 0 29 2 *", datetime(4, 2, 29))
        with self.assertRaises(CroniterBadDateError) as ctx:
            itr.get_prev(datetime)
        self.assertEqual(str(ctx.exception), "failed to find prev date")

    def test_day_or_survives_step_syntax_in_sibling_field(self):
        # "*/5" contains a literal "*" but restricts day-of-month, so the day_or
        # union still applies and the schedule fires every day.
        itr = croniter("0 0 */5 * 0-6", datetime(2026, 11, 9))
        got = [itr.get_next(datetime) for _ in range(3)]
        self.assertEqual(
            [(d.year, d.month, d.day) for d in got],
            [(2026, 11, 10), (2026, 11, 11), (2026, 11, 12)],
        )
        # Same the other way round: a "*/2" day-of-week next to a full day-of-month.
        itr = croniter("0 0 1-31 * */2", datetime(2026, 11, 9))
        got = [itr.get_next(datetime) for _ in range(3)]
        self.assertEqual(
            [(d.year, d.month, d.day) for d in got],
            [(2026, 11, 10), (2026, 11, 11), (2026, 11, 12)],
        )

    def test_impossible_day_of_month_alone_still_raises(self):
        # With no day-of-week to fall back on there really is no such date.
        for expr in ("0 0 31 2 *", "0 0 30 2 *"):
            itr = croniter(expr, datetime(2026, 1, 1))
            with self.assertRaises(CroniterBadDateError, msg=expr):
                itr.get_next(datetime)

    def test_impossible_day_of_month_still_matches(self):
        # match() swallows CroniterBadDateError, so an aborted schedule reaches the
        # caller as "no match" rather than as an error. 2026-02-01 is a Sunday, so it
        # does match "0 0 31 2 0".
        self.assertTrue(croniter.match("0 0 31 2 0", datetime(2026, 2, 1)))
        self.assertFalse(croniter.match("0 0 31 2 0", datetime(2026, 2, 2)))

    def test_nth_weekday_with_restricted_day_of_month_still_raises(self):
        # '#' is carried by nth_weekday_of_month rather than by the day-of-week
        # field, so blanking that field does not isolate the day-of-month half:
        # it stays an intersection, the semantics test_issue_k33 pins down.
        # Such an expression must keep raising instead of silently dropping a
        # field -- "8-9" can never coincide with the first Mon-Fri of January.
        for expr in ("30 23 8-9 JAN MON-FRI#1", "0 0 1 2 fri#2", "0 0 15 * fri#2"):
            itr = croniter(expr, datetime(2026, 1, 1))
            with self.assertRaises(CroniterBadDateError, msg=expr):
                itr.get_next(datetime)

    def test_nearest_weekday_with_restricted_day_of_week_still_raises(self):
        # Same for 'W', which is carried by self.nearest_weekday.
        itr = croniter("0 0 31w 2 0", datetime(2026, 1, 1))
        with self.assertRaises(CroniterBadDateError):
            itr.get_next(datetime)

    def test_nearest_weekday_with_restricted_day_of_week_is_intersection(self):
        # The union split is only clean while both day fields are plain
        # operands, so a satisfiable 'W' combination must intersect, as the
        # unsatisfiable ones already raise. '2w' in February 2025 is Monday
        # the 3rd, which is no Wednesday, so the first '2w' Wednesday is
        # April the 2nd; firing on Monday the 3rd would drop the
        # day-of-week restriction outright.
        itr = croniter("0 0 2w * 3", datetime(2025, 2, 1))
        self.assertEqual(itr.get_next(datetime), datetime(2025, 4, 2))
        itr = croniter("0 0 2w * 3", datetime(2025, 5, 1))
        self.assertEqual(itr.get_prev(datetime), datetime(2025, 4, 2))

    def test_nth_weekday_with_restricted_day_of_month_is_intersection(self):
        # Same intersection for '#' with a restricted day-of-month: the 13th
        # that is also the 2nd Friday. The 2nd Friday of January alone must
        # not fire just because the day-of-month side was dropped from the
        # union; Friday 2026-02-13 is the first day satisfying both.
        itr = croniter("0 0 13 * fri#2", datetime(2026, 1, 1))
        self.assertEqual(itr.get_next(datetime), datetime(2026, 2, 13))
        self.assertEqual(itr.get_next(datetime), datetime(2026, 3, 13))
        self.assertEqual(itr.get_next(datetime), datetime(2026, 11, 13))
        itr = croniter("0 0 13 * fri#2", datetime(2026, 12, 1))
        self.assertEqual(itr.get_prev(datetime), datetime(2026, 11, 13))

    def test_last_weekday_with_restricted_day_of_month_is_intersection(self):
        # 'L' is carried by nth_weekday_of_month like '#', so it intersects
        # with a restricted day-of-month too. The last Friday of January 2026
        # is the 30th, so the first last Friday on the 25th to the 27th is
        # February the 27th; a union would fire on January the 25th.
        itr = croniter("0 0 25-27 * L5", datetime(2026, 1, 1))
        self.assertEqual(itr.get_next(datetime), datetime(2026, 2, 27))
        self.assertEqual(itr.get_next(datetime), datetime(2026, 3, 27))
        self.assertEqual(itr.get_next(datetime), datetime(2026, 6, 26))
        itr = croniter("0 0 25-27 * L5", datetime(2026, 9, 1))
        self.assertEqual(itr.get_prev(datetime), datetime(2026, 6, 26))
        # A last weekday never falls in the first week, so this never fires.
        itr = croniter("0 0 1-7 * L5", datetime(2026, 1, 1))
        with self.assertRaises(CroniterBadDateError):
            itr.get_next(datetime)

    def test_both_union_sides_unsatisfiable_reports_direction(self):
        # A year field can rule out both halves at once. The error names the
        # direction that was searched.
        itr = croniter("0 0 31 2 0 0 2026", datetime(2027, 6, 1))
        with self.assertRaises(CroniterBadDateError) as ctx:
            itr.get_next(datetime)
        self.assertEqual(str(ctx.exception), "failed to find next date")

        itr = croniter("0 0 31 2 0 0 2026", datetime(2025, 6, 1))
        with self.assertRaises(CroniterBadDateError) as ctx:
            itr.get_prev(datetime)
        self.assertEqual(str(ctx.exception), "failed to find prev date")

    def test_weekday_day_and(self):
        base = datetime(2010, 1, 25)
        itr = croniter("0 0 1 * mon", base, day_or=False)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 1)
        self.assertEqual(n1.year, 2010)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, 1)
        self.assertEqual(n2.year, 2010)
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.month, 11)
        self.assertEqual(n3.day, 1)
        self.assertEqual(n3.year, 2010)

    def test_dom_dow_vixie_cron_bug(self):
        expr = "0 16 */2 * sat"

        # UNION OF "every odd-numbered day" and "every Saturday"
        itr = croniter(expr, start_time=datetime(2023, 5, 2), ret_type=datetime)
        self.assertEqual(itr.get_next(), datetime(2023, 5, 3, 16, 0, 0))  # Wed May 3 2023
        self.assertEqual(itr.get_next(), datetime(2023, 5, 5, 16, 0, 0))  # Fri May 5 2023
        self.assertEqual(itr.get_next(), datetime(2023, 5, 6, 16, 0, 0))  # Sat May 6 2023
        self.assertEqual(itr.get_next(), datetime(2023, 5, 7, 16, 0, 0))  # Sun May 7 2023

        # INTERSECTION OF "every odd-numbered day" and "every Saturday"
        itr = croniter(
            expr, start_time=datetime(2023, 5, 2), ret_type=datetime, implement_cron_bug=True
        )
        self.assertEqual(itr.get_next(), datetime(2023, 5, 13, 16, 0, 0))  # Sat May  13 2023
        self.assertEqual(itr.get_next(), datetime(2023, 5, 27, 16, 0, 0))  # Sat May  27 2023
        self.assertEqual(itr.get_next(), datetime(2023, 6, 3, 16, 0, 0))  # Sat June  3 2023
        self.assertEqual(itr.get_next(), datetime(2023, 6, 17, 16, 0, 0))  # Sun June 17 2023

    def test_month(self):
        base = datetime(2010, 1, 25)
        itr = croniter("0 0 1 * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 1)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, 1)
        for i in range(8):
            itr.get_next()
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.month, 12)
        self.assertEqual(n3.year, 2010)
        n4 = itr.get_next(datetime)
        self.assertEqual(n4.month, 1)
        self.assertEqual(n4.year, 2011)

    def test_last_day_of_month(self):
        base = datetime(2015, 9, 4)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 9)
        self.assertEqual(n1.day, 30)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 10)
        self.assertEqual(n2.day, 31)
        n3 = itr.get_next(datetime)
        self.assertEqual(n3.month, 11)
        self.assertEqual(n3.day, 30)
        n4 = itr.get_next(datetime)
        self.assertEqual(n4.month, 12)
        self.assertEqual(n4.day, 31)

    def test_last_day_of_month_with_leap_year(self):
        base = datetime(2020, 2, 1)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 29)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, 31)

    def test_last_day_of_month_with_leap_year_century_exception(self):
        base = datetime(2100, 2, 1)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 28)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, 31)

        base = datetime(2400, 2, 1)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 29)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, 31)

    def test_range_with_uppercase_last_day_of_month(self):
        base = datetime(2015, 9, 4)
        itr = croniter("0 0 29-L * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.month, 9)
        self.assertEqual(n1.day, 29)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.month, 9)
        self.assertEqual(n2.day, 30)

    def test_last_day_of_month_in_list_of_31_entries(self):
        # "L" is not a day number, so 30 days plus "L" must not collapse to "*".
        itr = croniter("0 0 2-31,L * *", datetime(2024, 1, 30))
        days = [itr.get_next(datetime) for _ in range(3)]
        self.assertEqual([(d.month, d.day) for d in days], [(1, 31), (2, 2), (2, 3)])
        self.assertFalse(croniter.match("0 0 1-29,31,L * *", datetime(2024, 1, 30)))
        self.assertTrue(croniter.match("0 0 1-29,31,L * *", datetime(2024, 4, 30)))

    def test_prev_last_day_of_month(self):
        base = datetime(2009, 12, 31, hour=20)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 12)
        self.assertEqual(n1.day, 31)

        base = datetime(2009, 12, 31)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 11)
        self.assertEqual(n1.day, 30)

        base = datetime(2010, 1, 5)
        itr = croniter("0 0 l * *", base)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 12)
        self.assertEqual(n1.day, 31)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 11)
        self.assertEqual(n1.day, 30)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 10)
        self.assertEqual(n1.day, 31)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 9)
        self.assertEqual(n1.day, 30)

        base = datetime(2010, 1, 31, minute=2)
        itr = croniter("* * l * *", base)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 1)
        self.assertEqual(n1.day, 31)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 1)
        self.assertEqual(n1.day, 31)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 12)
        self.assertEqual(n1.day, 31)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.month, 12)
        self.assertEqual(n1.day, 31)

    def test_error(self):
        itr = croniter("* * * * *")
        self.assertRaises(TypeError, itr.get_next, str)
        self.assertRaises(ValueError, croniter, "* * * *")
        self.assertRaises(ValueError, croniter, "-90 * * * *")
        self.assertRaises(ValueError, croniter, "a * * * *")
        self.assertRaises(ValueError, croniter, "* * * janu-jun *")
        self.assertRaises(ValueError, croniter, "1-1_0 * * * *")
        self.assertRaises(ValueError, croniter, "0-10/error * * * *")
        self.assertRaises(ValueError, croniter, "0-10/ * * * *")
        self.assertRaises(CroniterBadCronError, croniter, "0-1& * * * *", datetime.now())
        self.assertRaises(ValueError, croniter, "* * 5-100 * *")

    def test_sunday_to_thursday_with_alpha_conversion(self):
        base = datetime(2010, 8, 25, 15, 56)  # wednesday
        itr = croniter("30 22 * * sun-thu", base)
        next = itr.get_next(datetime)

        self.assertEqual(base.year, next.year)
        self.assertEqual(base.month, next.month)
        self.assertEqual(base.day, next.day)
        self.assertEqual(22, next.hour)
        self.assertEqual(30, next.minute)

    def test_optimize_cron_expressions(self):
        """Non-optimal cron expressions that can be simplified."""
        wildcard = ["*"]
        m, h, d, mon, dow, s = range(6)
        # Test each field individually
        self.assertEqual(croniter("0-59 0 1 1 0").expanded[m], wildcard)
        self.assertEqual(croniter("0 0-23 1 1 0").expanded[h], wildcard)
        self.assertEqual(croniter("0 0 1-31 1 0").expanded[dow], [0])
        self.assertEqual(croniter("0 0 1-31 1 *").expanded[d], wildcard)
        self.assertEqual(croniter("0 0 1 1-12 0").expanded[mon], wildcard)
        self.assertEqual(croniter("0 0 1 1 0-6").expanded[dow], [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(croniter("0 0 * 1 0-6").expanded[dow], wildcard)
        self.assertEqual(croniter("0 0 1 1 0-6").expanded[dow], [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(croniter("0 0 1 1 0-6,sat#3").expanded[dow], [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(croniter("0 0 * 1 0-6").expanded[dow], wildcard)
        self.assertEqual(croniter("0 0 * 1 0-6,sat#3").expanded[dow], wildcard)
        self.assertEqual(croniter("0 0 1 1 0 0-59").expanded[s], wildcard)
        # A "*/N" sibling field is not the bare wildcard either.
        self.assertEqual(croniter("0 0 */5 1 0-6").expanded[dow], [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(croniter("0 0 1-31 1 */1").expanded[d], list(range(1, 32)))
        # Real life examples
        self.assertEqual(croniter("30 1-12,0,10-23 15-21 * fri").expanded[h], wildcard)
        self.assertEqual(croniter("30 1-23,0 15-21 * fri").expanded[h], wildcard)

    def test_step_from_field_max(self):
        """ "{start}/{step}" with start at the field maximum means [start].

        "{start}/{step}" normalizes to "{start}-{max}/{step}". When start is itself
        the maximum, the two bounds collide and the token becomes indistinguishable
        from an explicitly written equal range such as "Jan-Jan", which croniter
        deliberately expands to the whole cycle. So "59/15" fired at :00/:15/:30/:45
        instead of :59.
        """
        m, h, dom, mon, dow = range(5)
        # Every field, at its own maximum.
        self.assertEqual(croniter("59/15 * * * *").expanded[m], [59])
        self.assertEqual(croniter("* 23/6 * * *").expanded[h], [23])
        self.assertEqual(croniter("* * 31/5 * *").expanded[dom], [31])
        self.assertEqual(croniter("* * * DEC/3 *").expanded[mon], [12])
        self.assertEqual(croniter("* * * * SAT/2").expanded[dow], [6])
        # Starts below the maximum were never affected; kept as non-regression.
        self.assertEqual(croniter("45/15 * * * *").expanded[m], [45])
        self.assertEqual(croniter("58/15 * * * *").expanded[m], [58])
        self.assertEqual(croniter("44/15 * * * *").expanded[m], [44, 59])
        self.assertEqual(croniter("5/15 * * * *").expanded[m], [5, 20, 35, 50])
        self.assertEqual(croniter("*/15 * * * *").expanded[m], [0, 15, 30, 45])
        # An explicit equal range still means the whole cycle. This is the behaviour
        # the bug was borrowing, and it must not move. The pair below is the whole
        # distinction in two lines: "59/15" is minute 59, "59-59/15" is every 15th
        # minute of the entire field.
        self.assertEqual(croniter("5-5 * * * *").expanded[m], ["*"])
        self.assertEqual(croniter("59-59/15 * * * *").expanded[m], [0, 15, 30, 45])
        self.assertEqual(croniter("0 0 1 1-1 0").expanded[mon], ["*"])
        self.assertEqual(croniter("0 0 * JAN-JAN *").expanded[mon], ["*"])
        # Day-of-week 7 aliases to 0, so "7/2" is "0/2" and is not at the maximum.
        self.assertEqual(croniter("* * * * 7/2").expanded[dow], [0, 2, 4, 6])

    def test_step_from_field_max_does_not_leak_across_a_list(self):
        """The "{start}/{step}" marker must not survive into the next list element.

        The expression is processed one comma-separated element at a time. If the
        marker were initialized outside that loop it would persist, and a later
        explicit equal range in the same expression would be silently demoted to a
        single value. Below, "59/15" contributes nothing new because "55-59/2"
        already covers 59, so nothing re-enters the work list to reset it -- which is
        exactly the case a per-expression initialization would get wrong.
        """
        m, mon = 0, 3
        self.assertEqual(croniter("1-1,59/15,55-59/2 * * * *").expanded[m], ["*"])
        self.assertEqual(croniter("* * * 1-1,12/6,11-12/1 *").expanded[mon], ["*"])

    def test_step_from_field_max_optional_fields(self):
        """The seconds and years fields are reached by this too.

        Neither was in the original report, and they are where the change is
        hardest to predict: the years field is the one place a schedule can go
        from satisfiable to unsatisfiable, because a year does not come round
        again.
        """
        sec, yr = 5, 6
        self.assertEqual(croniter("* * * * * 59/15").expanded[sec], [59])
        self.assertEqual(croniter("0 0 1 1 * * 2099/5").expanded[yr], [2099])
        # A start below the field maximum is untouched, in these fields as in
        # the others.
        self.assertEqual(croniter("0 0 1 1 * * 2098/5").expanded[yr], [2098])
        # "2099/1" used to expand to every year; it now means 2099 alone, so a
        # schedule starting after 2099 has no next date at all.
        with self.assertRaises(CroniterBadDateError):
            croniter("0 0 1 1 * * 2099/1", datetime(2024, 7, 11)).get_next(datetime)

    def test_step_from_field_max_expand_from_start_time(self):
        """The fix has to hold under expand_from_start_time as well.

        In that mode from_timestamp rewrites the lower bound of a stepped token so
        the cycle re-bases on the start time, and it does so before the equal-range
        test is reached. Left alone, the fix would be reachable by default and
        unreachable here -- the harder failure to notice of the two.
        """
        m, h, dow = 0, 1, 4
        start = datetime(2024, 7, 11, 10, 7)

        def efst(expr, field):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        self.assertEqual(efst("59/15 * * * *", m), [59])
        self.assertEqual(efst("* 23/6 * * *", h), [23])
        self.assertEqual(efst("* * * * SAT/2", dow), [6])
        # Before #254 this raised ValueError out of
        # _get_low_from_current_date_number, from outside the CroniterError
        # hierarchy, so nothing catching CroniterError ever saw it. That fix made
        # the field reachable; this pins the value it reaches.
        self.assertEqual(efst("* * * * * 59/15", 5), [59])
        # Re-basing still supplies the phase for every token that describes a cycle.
        # Where that phase falls below an explicitly written start it is advanced into
        # range -- see test_expand_from_start_time_respects_declared_bounds.
        self.assertEqual(efst("*/15 * * * *", m), [7, 22, 37, 52])
        self.assertEqual(efst("5/15 * * * *", m), [7, 22, 37, 52])
        self.assertEqual(efst("45/15 * * * *", m), [52])

    def test_step_of_one_from_field_max(self):
        """ "{max}/1" is the start alone, where it used to be the whole field.

        Called out separately because it is the shape most likely to be sitting in
        somebody's crontab: "* * * * 6/1" read as every day and now reads as Saturday.
        """
        m, dow = 0, 4
        self.assertEqual(croniter("* * * * 6/1").expanded[dow], [6])
        self.assertEqual(croniter("59/1 * * * *").expanded[m], [59])
        # A wildcard is still the way to say "every".
        self.assertEqual(croniter("* * * * */1").expanded[dow], ["*"])

    def test_last_day_as_a_range_upper_bound(self):
        """A day-of-month "{start}-l" starting on the 31st is the 31st, not the field.

        "{start}-l" is rewritten to "{start}-31" before the bounds are compared, so at
        day 31 the two collide and the token becomes indistinguishable from an
        explicitly written equal range, which croniter expands to the whole cycle.
        "0 0 31-l * *" therefore fired every day and "31-l/2" every second day. Same
        collision as "59/15", reached through the other rewrite.
        """
        dom, dow = 2, 4
        self.assertEqual(croniter("0 0 31-l * *").expanded[dom], [31])
        self.assertEqual(croniter("0 0 31-L * *").expanded[dom], [31])
        self.assertEqual(croniter("0 0 31-l/1 * *").expanded[dom], [31])
        self.assertEqual(croniter("0 0 31-l/2 * *").expanded[dom], [31])
        itr = croniter("0 0 31-l * *", datetime(2024, 1, 1))
        self.assertEqual(
            [itr.get_next(datetime) for _ in range(3)],
            [datetime(2024, 1, 31), datetime(2024, 3, 31), datetime(2024, 5, 31)],
        )
        # The rewrite only collides at the maximum; every other start is unchanged.
        self.assertEqual(croniter("0 0 30-l * *").expanded[dom], [30, 31])
        self.assertEqual(croniter("0 0 29-l * *").expanded[dom], [29, 30, 31])
        self.assertEqual(croniter("0 0 15-l/5 * *").expanded[dom], [15, 20, 25, 30])
        self.assertEqual(croniter("0 0 1-l * *").expanded[dom], ["*"])
        # A single point has no cycle, so re-basing leaves it alone here too.
        self.assertEqual(
            croniter(
                "0 0 31-l * *", start_time=datetime(2024, 7, 11), expand_from_start_time=True
            ).expanded[dom],
            [31],
        )
        # An equal range written as one still means the whole cycle, and so does a
        # day-of-week "0-7", whose 7-to-0 alias collides the same way but where the
        # whole field is what the spelling means.
        self.assertEqual(croniter("0 0 31-31 * *").expanded[dom], ["*"])
        self.assertEqual(croniter("0 0 * * 0-7").expanded[dow], ["*"])

    def test_block_dup_ranges(self):
        """Ensure that duplicate/overlapping ranges are squashed"""
        m, h, d, mon, dow, s = range(6)
        self.assertEqual(croniter("* 5,5,1-6 * * *").expanded[h], [1, 2, 3, 4, 5, 6])
        self.assertEqual(croniter("* * * * 2-3,4-5,3,3,3").expanded[dow], [2, 3, 4, 5])
        self.assertEqual(croniter("* * * * * 1,5,*/20,20,15").expanded[s], [0, 1, 5, 15, 20, 40])
        self.assertEqual(croniter("* 4,1-4,5,4 * * *").expanded[h], [1, 2, 3, 4, 5])
        # Real life example
        self.assertEqual(
            croniter("59 23 * 1 wed,fri,mon-thu,tue,tue").expanded[dow], [1, 2, 3, 4, 5]
        )

    def test_prev_minute(self):
        base = datetime(2010, 8, 25, 15, 56)
        itr = croniter("*/1 * * * *", base)
        prev = itr.get_prev(datetime)
        self.assertEqual(base.year, prev.year)
        self.assertEqual(base.month, prev.month)
        self.assertEqual(base.day, prev.day)
        self.assertEqual(base.hour, prev.hour)
        self.assertEqual(base.minute, prev.minute + 1)

        base = datetime(2010, 8, 25, 15, 0)
        itr = croniter("*/1 * * * *", base)
        prev = itr.get_prev(datetime)
        self.assertEqual(base.year, prev.year)
        self.assertEqual(base.month, prev.month)
        self.assertEqual(base.day, prev.day)
        self.assertEqual(base.hour, prev.hour + 1)
        self.assertEqual(59, prev.minute)

        base = datetime(2010, 8, 25, 0, 0)
        itr = croniter("*/1 * * * *", base)
        prev = itr.get_prev(datetime)
        self.assertEqual(base.year, prev.year)
        self.assertEqual(base.month, prev.month)
        self.assertEqual(base.day, prev.day + 1)
        self.assertEqual(23, prev.hour)
        self.assertEqual(59, prev.minute)

    def test_prev_day_of_month_with_crossing(self):
        """
        Test getting previous occurrence that crosses into previous month.
        """
        base = datetime(2012, 3, 15, 0, 0)
        itr = croniter("0 0 22 * *", base)
        prev = itr.get_prev(datetime)
        self.assertEqual(prev.year, 2012)
        self.assertEqual(prev.month, 2)
        self.assertEqual(prev.day, 22)
        self.assertEqual(prev.hour, 0)
        self.assertEqual(prev.minute, 0)

    def test_prev_weekday(self):
        base = datetime(2010, 8, 25, 15, 56)
        itr = croniter("0 0 * * sat,sun", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year)
        self.assertEqual(prev1.month, base.month)
        self.assertEqual(prev1.day, 22)
        self.assertEqual(prev1.hour, 0)
        self.assertEqual(prev1.minute, 0)

        prev2 = itr.get_prev(datetime)
        self.assertEqual(prev2.year, base.year)
        self.assertEqual(prev2.month, base.month)
        self.assertEqual(prev2.day, 21)
        self.assertEqual(prev2.hour, 0)
        self.assertEqual(prev2.minute, 0)

        prev3 = itr.get_prev(datetime)
        self.assertEqual(prev3.year, base.year)
        self.assertEqual(prev3.month, base.month)
        self.assertEqual(prev3.day, 15)
        self.assertEqual(prev3.hour, 0)
        self.assertEqual(prev3.minute, 0)

    def test_prev_nth_weekday(self):
        base = datetime(2010, 8, 25, 15, 56)
        itr = croniter("0 0 * * sat#1,sun#2", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year)
        self.assertEqual(prev1.month, base.month)
        self.assertEqual(prev1.day, 8)
        self.assertEqual(prev1.hour, 0)
        self.assertEqual(prev1.minute, 0)

        prev2 = itr.get_prev(datetime)
        self.assertEqual(prev2.year, base.year)
        self.assertEqual(prev2.month, base.month)
        self.assertEqual(prev2.day, 7)
        self.assertEqual(prev2.hour, 0)
        self.assertEqual(prev2.minute, 0)

        prev3 = itr.get_prev(datetime)
        self.assertEqual(prev3.year, base.year)
        self.assertEqual(prev3.month, 7)
        self.assertEqual(prev3.day, 11)
        self.assertEqual(prev3.hour, 0)
        self.assertEqual(prev3.minute, 0)

    def test_prev_weekday2(self):
        base = datetime(2010, 8, 25, 15, 56)
        itr = croniter("10 0 * * 0", base)
        prev = itr.get_prev(datetime)
        self.assertEqual(prev.day, 22)
        self.assertEqual(prev.hour, 0)
        self.assertEqual(prev.minute, 10)

    def test_iso_weekday(self):
        base = datetime(2010, 2, 25)
        itr = croniter("0 0 * * 6", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.isoweekday(), 6)
        self.assertEqual(n1.day, 27)
        n2 = itr.get_next(datetime)
        self.assertEqual(n2.isoweekday(), 6)
        self.assertEqual(n2.day, 6)
        self.assertEqual(n2.month, 3)

    def test_bug1(self):
        base = datetime(2012, 2, 24)
        itr = croniter("5 0 */2 * *", base)
        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.hour, 0)
        self.assertEqual(n1.minute, 5)
        self.assertEqual(n1.month, 2)
        # month starts from 1, 3 .... then 21, 23
        # so correct is not 22  but 23
        self.assertEqual(n1.day, 23)

    def test_bug2(self):
        base = datetime(2012, 1, 1, 0, 0)
        iter = croniter("0 * * 3 *", base)
        n1 = iter.get_next(datetime)
        self.assertEqual(n1.year, base.year)
        self.assertEqual(n1.month, 3)
        self.assertEqual(n1.day, base.day)
        self.assertEqual(n1.hour, base.hour)
        self.assertEqual(n1.minute, base.minute)

        n2 = iter.get_next(datetime)
        self.assertEqual(n2.year, base.year)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, base.day)
        self.assertEqual(n2.hour, base.hour + 1)
        self.assertEqual(n2.minute, base.minute)

        n3 = iter.get_next(datetime)
        self.assertEqual(n3.year, base.year)
        self.assertEqual(n3.month, 3)
        self.assertEqual(n3.day, base.day)
        self.assertEqual(n3.hour, base.hour + 2)
        self.assertEqual(n3.minute, base.minute)

    def test_bug3(self):
        base = datetime(2013, 3, 1, 12, 17, 34, 257877)
        c = croniter("00 03 16,30 * *", base)

        n1 = c.get_next(datetime)
        self.assertEqual(n1.month, 3)
        self.assertEqual(n1.day, 16)

        n2 = c.get_next(datetime)
        self.assertEqual(n2.month, 3)
        self.assertEqual(n2.day, 30)

        n3 = c.get_next(datetime)
        self.assertEqual(n3.month, 4)
        self.assertEqual(n3.day, 16)

        n4 = c.get_prev(datetime)
        self.assertEqual(n4.month, 3)
        self.assertEqual(n4.day, 30)

        n5 = c.get_prev(datetime)
        self.assertEqual(n5.month, 3)
        self.assertEqual(n5.day, 16)

        n6 = c.get_prev(datetime)
        self.assertEqual(n6.month, 2)
        self.assertEqual(n6.day, 16)

    def test_bug34(self):
        base = datetime(2012, 2, 24, 0, 0, 0)
        itr = croniter("* * 31 2 *", base)
        try:
            itr.get_next(datetime)
        except (CroniterBadDateError,) as ex:
            self.assertEqual(f"{ex}", "failed to find next date")

    def test_bug57(self):
        base = datetime(2012, 2, 24, 0, 0, 0)
        itr = croniter("0 4/6 * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.hour, 4)
        self.assertEqual(n1.minute, 0)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 24)

        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.hour, 22)
        self.assertEqual(n1.minute, 0)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 23)

        itr = croniter("0 0/6 * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.hour, 6)
        self.assertEqual(n1.minute, 0)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 24)

        n1 = itr.get_prev(datetime)
        self.assertEqual(n1.hour, 0)
        self.assertEqual(n1.minute, 0)
        self.assertEqual(n1.month, 2)
        self.assertEqual(n1.day, 24)

    def test_multiple_months(self):
        base = datetime(2016, 3, 1, 0, 0, 0)
        itr = croniter("0 0 1 3,6,9,12 *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.hour, 0)
        self.assertEqual(n1.month, 6)
        self.assertEqual(n1.day, 1)
        self.assertEqual(n1.year, 2016)

        base = datetime(2016, 2, 15, 0, 0, 0)
        itr = croniter("0 0 1 3,6,9,12 *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.hour, 0)
        self.assertEqual(n1.month, 3)
        self.assertEqual(n1.day, 1)
        self.assertEqual(n1.year, 2016)

        base = datetime(2016, 12, 3, 10, 0, 0)
        itr = croniter("0 0 1 3,6,9,12 *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.hour, 0)
        self.assertEqual(n1.month, 3)
        self.assertEqual(n1.day, 1)
        self.assertEqual(n1.year, 2017)

        # The result with this parameters was incorrect.
        # self.assertEqual(p1.month, 12
        # AssertionError: 9 != 12
        base = datetime(2016, 3, 1, 0, 0, 0)
        itr = croniter("0 0 1 3,6,9,12 *", base)
        p1 = itr.get_prev(datetime)
        self.assertEqual(p1.hour, 0)
        self.assertEqual(p1.month, 12)
        self.assertEqual(p1.day, 1)
        self.assertEqual(p1.year, 2015)

        # check my change resolves another hidden bug.
        base = datetime(2016, 2, 1, 0, 0, 0)
        itr = croniter("0 0 1,15,31 * *", base)
        p1 = itr.get_prev(datetime)
        self.assertEqual(p1.hour, 0)
        self.assertEqual(p1.month, 1)
        self.assertEqual(p1.day, 31)
        self.assertEqual(p1.year, 2016)

        base = datetime(2016, 6, 1, 0, 0, 0)
        itr = croniter("0 0 1 3,6,9,12 *", base)
        p1 = itr.get_prev(datetime)
        self.assertEqual(p1.hour, 0)
        self.assertEqual(p1.month, 3)
        self.assertEqual(p1.day, 1)
        self.assertEqual(p1.year, 2016)

        base = datetime(2016, 3, 1, 0, 0, 0)
        itr = croniter("0 0 1 1,3,6,9,12 *", base)
        p1 = itr.get_prev(datetime)
        self.assertEqual(p1.hour, 0)
        self.assertEqual(p1.month, 1)
        self.assertEqual(p1.day, 1)
        self.assertEqual(p1.year, 2016)

        base = datetime(2016, 3, 1, 0, 0, 0)
        itr = croniter("0 0 1 1,3,6,9,12 *", base)
        p1 = itr.get_prev(datetime)
        self.assertEqual(p1.hour, 0)
        self.assertEqual(p1.month, 1)
        self.assertEqual(p1.day, 1)
        self.assertEqual(p1.year, 2016)

    def test_range_generator(self):
        base = datetime(2013, 3, 4, 0, 0)
        itr = croniter("1-9/2 0 1 * *", base)
        n1 = itr.get_next(datetime)
        n2 = itr.get_next(datetime)
        n3 = itr.get_next(datetime)
        n4 = itr.get_next(datetime)
        n5 = itr.get_next(datetime)
        self.assertEqual(n1.minute, 1)
        self.assertEqual(n2.minute, 3)
        self.assertEqual(n3.minute, 5)
        self.assertEqual(n4.minute, 7)
        self.assertEqual(n5.minute, 9)

    def test_previous_hour(self):
        base = datetime(2012, 6, 23, 17, 41)
        itr = croniter("* 10 * * *", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year)
        self.assertEqual(prev1.month, base.month)
        self.assertEqual(prev1.day, base.day)
        self.assertEqual(prev1.hour, 10)
        self.assertEqual(prev1.minute, 59)

    def test_previous_day(self):
        base = datetime(2012, 6, 27, 0, 15)
        itr = croniter("* * 26 * *", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year)
        self.assertEqual(prev1.month, base.month)
        self.assertEqual(prev1.day, 26)
        self.assertEqual(prev1.hour, 23)
        self.assertEqual(prev1.minute, 59)

    def test_previous_month(self):
        base = datetime(2012, 6, 18, 0, 15)
        itr = croniter("* * * 5 *", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year)
        self.assertEqual(prev1.month, 5)
        self.assertEqual(prev1.day, 31)
        self.assertEqual(prev1.hour, 23)
        self.assertEqual(prev1.minute, 59)

    def test_previous_dow(self):
        base = datetime(2012, 5, 13, 18, 48)
        itr = croniter("* * * * sat", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year)
        self.assertEqual(prev1.month, base.month)
        self.assertEqual(prev1.day, 12)
        self.assertEqual(prev1.hour, 23)
        self.assertEqual(prev1.minute, 59)

    def test_get_current(self):
        base = datetime(2012, 9, 25, 11, 24)
        itr = croniter("* * * * *", base)
        res = itr.get_current(datetime)
        self.assertEqual(base.year, res.year)
        self.assertEqual(base.month, res.month)
        self.assertEqual(base.day, res.day)
        self.assertEqual(base.hour, res.hour)
        self.assertEqual(base.minute, res.minute)

    def test_first_of_march(self):
        """Test not skipping first of March.

        This fixes https://github.com/pallets-eco/croniter/issues/1
        """
        it = croniter("0 0 */10 * *", datetime(2025, 2, 22))
        self.assertEqual(it.get_next(datetime).isoformat(), "2025-03-01T00:00:00")

    def test_timezone(self):
        base = datetime(2013, 3, 4, 12, 15)
        itr = croniter("* * * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.tzinfo, None)

        tokyo = zoneinfo.ZoneInfo("Asia/Tokyo")
        start = datetime(2013, 3, 4, 12, 15, tzinfo=tokyo)
        itr2 = croniter("* * * * *", start)
        n2 = itr2.get_next(datetime)
        self.assertEqual(n2.tzinfo.key, "Asia/Tokyo")

    def test_timezone_pytz(self):
        tokyo = pytz.timezone("Asia/Tokyo")
        base = datetime(2013, 3, 4, 12, 15)
        itr2 = croniter("* * * * *", tokyo.localize(base))
        n2 = itr2.get_next(datetime)
        self.assertEqual(n2.tzinfo.zone, "Asia/Tokyo")

    def test_timezone_dateutil(self):
        tokyo = dateutil.tz.gettz("Asia/Tokyo")
        base = datetime(2013, 3, 4, 12, 15, tzinfo=tokyo)
        itr = croniter("* * * * *", base)
        n1 = itr.get_next(datetime)
        self.assertEqual(n1.tzinfo.tzname(n1), "JST")

    def test_init_no_start_time(self):
        itr = croniter("* * * * *")
        sleep(0.01)
        itr2 = croniter("* * * * *")
        # Greater does not exists in py26
        self.assertTrue(itr2.cur > itr.cur)

    def test_timezone_winter_time(self):
        """Test Athens jumps backwards: 2013-10-27 04:00 -> 03:00 (UTC+3 -> UTC+2)."""
        tz = zoneinfo.ZoneInfo("Europe/Athens")

        expected_schedule = [
            "2013-10-27T02:30:00+03:00",
            "2013-10-27T03:00:00+03:00",
            "2013-10-27T03:30:00+03:00",
            "2013-10-27T03:00:00+02:00",
            "2013-10-27T03:30:00+02:00",
            "2013-10-27T04:00:00+02:00",
            "2013-10-27T04:30:00+02:00",
        ]

        start = datetime(2013, 10, 27, 2, 0, 0, tzinfo=tz)
        ct = croniter("*/30 * * * *", start)
        schedule = [ct.get_next(datetime).isoformat() for _ in range(7)]
        self.assertEqual(schedule, expected_schedule)

        start = datetime(2013, 10, 27, 5, 0, 0, tzinfo=tz)
        ct = croniter("*/30 * * * *", start)
        schedule = [ct.get_prev(datetime).isoformat() for _ in range(7)]
        self.assertEqual(schedule, list(reversed(expected_schedule)))

    def test_timezone_winter_time_pytz(self):
        """Test Athens jumps backwards: 2013-10-27 04:00 -> 03:00 (UTC+3 -> UTC+2)."""
        tz = pytz.timezone("Europe/Athens")

        expected_schedule = [
            "2013-10-27T02:30:00+03:00",
            "2013-10-27T03:00:00+03:00",
            "2013-10-27T03:30:00+03:00",
            "2013-10-27T03:00:00+02:00",
            "2013-10-27T03:30:00+02:00",
            "2013-10-27T04:00:00+02:00",
            "2013-10-27T04:30:00+02:00",
        ]

        start = datetime(2013, 10, 27, 2, 0, 0)
        ct = croniter("*/30 * * * *", tz.localize(start))
        schedule = [ct.get_next(datetime).isoformat() for _ in range(7)]
        self.assertEqual(schedule, expected_schedule)

        start = datetime(2013, 10, 27, 5, 0, 0)
        ct = croniter("*/30 * * * *", tz.localize(start))
        schedule = [ct.get_prev(datetime).isoformat() for _ in range(7)]
        self.assertEqual(schedule, list(reversed(expected_schedule)))

    def test_timezone_summer_time(self):
        """Test Athens jumps forward: 2013-03-31 03:00 -> 04:00 (UTC+2 -> UTC+3)."""
        tz = zoneinfo.ZoneInfo("Europe/Athens")

        expected_schedule = [
            "2013-03-31T01:30:00+02:00",
            "2013-03-31T02:00:00+02:00",
            "2013-03-31T02:30:00+02:00",
            "2013-03-31T04:00:00+03:00",
            "2013-03-31T04:30:00+03:00",
        ]

        start = datetime(2013, 3, 31, 1, 0, 0, tzinfo=tz)
        ct = croniter("*/30 * * * *", start)
        schedule = [ct.get_next(datetime).isoformat() for _ in range(5)]
        self.assertEqual(schedule, expected_schedule)

        start = datetime(2013, 3, 31, 5, 0, 0, tzinfo=tz)
        ct = croniter("*/30 * * * *", start)
        schedule = [ct.get_prev(datetime).isoformat() for _ in range(5)]
        self.assertEqual(schedule, list(reversed(expected_schedule)))

    def test_timezone_summer_time_pytz(self):
        """Test Athens jumps forward: 2013-03-31 03:00 -> 04:00 (UTC+2 -> UTC+3)."""
        tz = pytz.timezone("Europe/Athens")

        expected_schedule = [
            "2013-03-31T01:30:00+02:00",
            "2013-03-31T02:00:00+02:00",
            "2013-03-31T02:30:00+02:00",
            "2013-03-31T04:00:00+03:00",
            "2013-03-31T04:30:00+03:00",
        ]

        start = datetime(2013, 3, 31, 1, 0, 0)
        ct = croniter("*/30 * * * *", tz.localize(start))
        schedule = [ct.get_next(datetime).isoformat() for _ in range(5)]
        self.assertEqual(schedule, expected_schedule)

        start = datetime(2013, 3, 31, 5, 0, 0)
        ct = croniter("*/30 * * * *", tz.localize(start))
        schedule = [ct.get_prev(datetime).isoformat() for _ in range(5)]
        self.assertEqual(schedule, list(reversed(expected_schedule)))

    def test_std_dst(self):
        """
        DST tests

        This fixes https://github.com/taichino/croniter/issues/82

        """
        tz = zoneinfo.ZoneInfo("Europe/Warsaw")
        # -> 2017-03-26 01:59+1:00 -> 03:00+2:00
        local_date = datetime(2017, 3, 26, tzinfo=tz)
        val = croniter("0 0 * * *", local_date).get_next(datetime)
        self.assertEqual(val.isoformat(), "2017-03-27T00:00:00+02:00")
        #
        local_date = datetime(2017, 3, 26, 1, tzinfo=tz)
        cr = croniter("0 * * * *", local_date)
        val = cr.get_next(datetime)
        self.assertEqual(val.isoformat(), "2017-03-26T03:00:00+02:00")
        val = cr.get_current(datetime)
        self.assertEqual(val.isoformat(), "2017-03-26T03:00:00+02:00")

        # -> 2017-10-29 02:59+2:00 -> 02:00+1:00
        local_date = datetime(2017, 10, 29, tzinfo=tz)
        val = croniter("0 0 * * *", local_date).get_next(datetime)
        self.assertEqual(val.isoformat(), "2017-10-30T00:00:00+01:00")
        local_date = datetime(2017, 10, 29, 1, 59, tzinfo=tz)
        cr = croniter("0 * * * *", local_date)
        schedule = [cr.get_next(datetime).isoformat() for _ in range(4)]
        expected_schedule = [
            "2017-10-29T02:00:00+02:00",
            "2017-10-29T02:00:00+01:00",
            "2017-10-29T03:00:00+01:00",
            "2017-10-29T04:00:00+01:00",
        ]
        self.assertEqual(schedule, expected_schedule)

    def test_std_dst_pytz(self):
        """
        DST tests

        This fixes https://github.com/taichino/croniter/issues/82

        """
        tz = pytz.timezone("Europe/Warsaw")
        # -> 2017-03-26 01:59+1:00 -> 03:00+2:00
        local_date = tz.localize(datetime(2017, 3, 26))
        val = croniter("0 0 * * *", local_date).get_next(datetime)
        self.assertEqual(val.isoformat(), "2017-03-27T00:00:00+02:00")
        #
        local_date = tz.localize(datetime(2017, 3, 26, 1))
        cr = croniter("0 * * * *", local_date)
        val = cr.get_next(datetime)
        self.assertEqual(val.isoformat(), "2017-03-26T03:00:00+02:00")
        val = cr.get_current(datetime)
        self.assertEqual(val.isoformat(), "2017-03-26T03:00:00+02:00")

        # -> 2017-10-29 02:59+2:00 -> 02:00+1:00
        local_date = tz.localize(datetime(2017, 10, 29))
        val = croniter("0 0 * * *", local_date).get_next(datetime)
        self.assertEqual(val.isoformat(), "2017-10-30T00:00:00+01:00")
        local_date = tz.localize(datetime(2017, 10, 29, 1, 59))
        cr = croniter("0 * * * *", local_date)
        schedule = [cr.get_next(datetime).isoformat() for _ in range(4)]
        expected_schedule = [
            "2017-10-29T02:00:00+02:00",
            "2017-10-29T02:00:00+01:00",
            "2017-10-29T03:00:00+01:00",
            "2017-10-29T04:00:00+01:00",
        ]
        self.assertEqual(schedule, expected_schedule)

    def test_std_dst2(self):
        """
        DST tests

        This fixes https://github.com/taichino/croniter/issues/87

        São Paulo, Brazil: 18/02/2018 00:00 -> 17/02/2018 23:00

        """
        tz = zoneinfo.ZoneInfo("America/Sao_Paulo")
        local_dates = [
            # 17-22: 00 -> 18-00:00
            (datetime(2018, 2, 17, 21, 0, 0, tzinfo=tz), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (datetime(2018, 2, 17, 22, 0, 0, tzinfo=tz), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (datetime(2018, 2, 17, 23, 0, 0, tzinfo=tz), "2018-02-18 00:00:00-03:00"),
            # 18-00: 00 -> 19-00:00
            (datetime(2018, 2, 18, 0, 0, 0, tzinfo=tz), "2018-02-19 00:00:00-03:00"),
            # 17-22: 00 -> 18-00:00
            (datetime(2018, 2, 17, 21, 5, 0, tzinfo=tz), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (datetime(2018, 2, 17, 22, 5, 0, tzinfo=tz), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (datetime(2018, 2, 17, 23, 5, 0, tzinfo=tz), "2018-02-18 00:00:00-03:00"),
            # 18-00: 00 -> 19-00:00
            (datetime(2018, 2, 18, 0, 5, 0, tzinfo=tz), "2018-02-19 00:00:00-03:00"),
        ]
        ret1 = [croniter("0 0 * * *", d[0]).get_next(datetime) for d in local_dates]
        sret1 = [str(d) for d in ret1]
        lret1 = [str(d[1]) for d in local_dates]
        self.assertEqual(sret1, lret1)

    def test_std_dst2_pytz(self):
        """
        DST tests

        This fixes https://github.com/taichino/croniter/issues/87

        São Paulo, Brazil: 18/02/2018 00:00 -> 17/02/2018 23:00

        """
        tz = pytz.timezone("America/Sao_Paulo")
        local_dates = [
            # 17-22: 00 -> 18-00:00
            (tz.localize(datetime(2018, 2, 17, 21, 0, 0)), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (tz.localize(datetime(2018, 2, 17, 22, 0, 0)), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (tz.localize(datetime(2018, 2, 17, 23, 0, 0)), "2018-02-18 00:00:00-03:00"),
            # 18-00: 00 -> 19-00:00
            (tz.localize(datetime(2018, 2, 18, 0, 0, 0)), "2018-02-19 00:00:00-03:00"),
            # 17-22: 00 -> 18-00:00
            (tz.localize(datetime(2018, 2, 17, 21, 5, 0)), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (tz.localize(datetime(2018, 2, 17, 22, 5, 0)), "2018-02-18 00:00:00-03:00"),
            # 17-23: 00 -> 18-00:00
            (tz.localize(datetime(2018, 2, 17, 23, 5, 0)), "2018-02-18 00:00:00-03:00"),
            # 18-00: 00 -> 19-00:00
            (tz.localize(datetime(2018, 2, 18, 0, 5, 0)), "2018-02-19 00:00:00-03:00"),
        ]
        ret1 = [croniter("0 0 * * *", d[0]).get_next(datetime) for d in local_dates]
        sret1 = [str(d) for d in ret1]
        lret1 = [str(d[1]) for d in local_dates]
        self.assertEqual(sret1, lret1)

    def test_std_dst3(self):
        """
        DST tests

        This fixes https://github.com/taichino/croniter/issues/90

        Adelaide, Australia: 15/04/2020 00:00 -> 15/03/2020

        """
        tz = zoneinfo.ZoneInfo("Australia/Adelaide")

        schedule = croniter("0 0 24 * *", datetime(2020, 4, 15, tzinfo=tz))
        val1 = schedule.get_prev(datetime)
        self.assertEqual(val1.isoformat(), "2020-03-24T00:00:00+10:30")

        val2 = schedule.get_next(datetime)
        self.assertEqual(val2.isoformat(), "2020-04-24T00:00:00+09:30")

    def test_std_dst3_pytz(self):
        """
        DST tests

        This fixes https://github.com/taichino/croniter/issues/90

        Adelaide, Australia: 15/04/2020 00:00 -> 15/03/2020

        """
        tz = pytz.timezone("Australia/Adelaide")

        schedule = croniter("0 0 24 * *", tz.localize(datetime(2020, 4, 15)))
        val1 = schedule.get_prev(datetime)
        self.assertEqual(val1.isoformat(), "2020-03-24T00:00:00+10:30")

        val2 = schedule.get_next(datetime)
        self.assertEqual(val2.isoformat(), "2020-04-24T00:00:00+09:30")

    def test_dst_daily(self) -> None:
        """
        DST test for daily schedule

        London jumps forward: 2025-03-30 01:00 -> 02:00 (UTC+0 -> UTC+1).
        """
        london = dateutil.tz.gettz("Europe/London")
        start = datetime(2025, 3, 30, tzinfo=london)
        ct = croniter("7 0 * * *", start)
        schedule = [ct.get_next(datetime).isoformat() for _ in range(3)]
        expected_schedule = [
            "2025-03-30T00:07:00+00:00",
            "2025-03-31T00:07:00+01:00",
            "2025-04-01T00:07:00+01:00",
        ]
        self.assertEqual(schedule, expected_schedule)

    def test_dst_hourly(self) -> None:
        """
        DST test for hourly schedule

        This fixes https://github.com/pallets-eco/croniter/issues/149

        London jumps forward: 2025-03-30 01:00 -> 02:00 (UTC+0 -> UTC+1).
        """
        london = dateutil.tz.gettz("Europe/London")
        start = datetime(2025, 3, 30, tzinfo=london)
        ct = croniter("7 * * * *", start)
        schedule = [ct.get_next(datetime).isoformat() for _ in range(3)]
        expected_schedule = [
            "2025-03-30T00:07:00+00:00",
            "2025-03-30T02:07:00+01:00",
            "2025-03-30T03:07:00+01:00",
        ]
        self.assertEqual(schedule, expected_schedule)

    def test_error_alpha_cron(self):
        self.assertRaises(CroniterNotAlphaError, croniter.expand, "* * * janu-jun *")

    def test_error_bad_cron(self):
        self.assertRaises(CroniterBadCronError, croniter.expand, "* * * *")
        self.assertRaises(
            CroniterBadCronError, croniter.expand, ("* " * (max(VALID_LEN_EXPRESSION) + 1)).strip()
        )

    def test_is_valid(self):
        self.assertTrue(croniter.is_valid("0 * * * *"))
        self.assertFalse(croniter.is_valid("0 * *"))
        self.assertFalse(croniter.is_valid("* * * janu-jun *"))
        self.assertTrue(croniter.is_valid("H 0 * * *", hash_id="abc"))

    def test_non_ascii_digits_rejected(self):
        # `\d` and `int()` both accept any Unicode decimal digit, so Arabic-Indic,
        # fullwidth or mathematical digits used to parse as their ASCII values.
        for expr in (
            "٥ * * * *",  # ARABIC-INDIC DIGIT FIVE
            "０ ０ * * *",  # FULLWIDTH DIGIT ZERO
            "\U0001d7d3 * * * *",  # MATHEMATICAL BOLD DIGIT FIVE
            "*/١٥ * * * *",
            "1-١٠ * * * *",
            "0 0 ١٥w * *",
            "0 0 * * 1#٢",
            "0 0 * * l٥",
            "H(٠-٢٩) * * * *",
        ):
            self.assertFalse(croniter.is_valid(expr, hash_id="abc"), expr)
            self.assertRaises(
                CroniterBadCronError, croniter, expr, datetime(2020, 1, 1), hash_id="abc"
            )

    def test_non_ascii_whitespace_rejected(self):
        # `str.split()` splits on any Unicode whitespace, so a no-break space or an
        # ideographic space used to separate fields the way a space does.
        for expr in (
            "0\u00a00 * * *",  # NO-BREAK SPACE
            "0\u30000 * * *",  # IDEOGRAPHIC SPACE
            "0\u20030 * * *",  # EM SPACE
            "0\u00850 * * *",  # NEXT LINE
            "0 0 * * *\u00a0",
        ):
            self.assertFalse(croniter.is_valid(expr), expr)
            self.assertRaises(CroniterBadCronError, croniter, expr, datetime(2020, 1, 1))
        # ASCII whitespace still separates fields, repeated or around the expression.
        self.assertTrue(croniter.is_valid(" 0\t0  *\n* *\n"))

    def test_start_time_type_validation(self):
        # A non-datetime/non-number start_time must be rejected up front, not
        # stored raw to blow up later inside get_next()/get_prev().
        for bad in (date(2026, 1, 1), "2026-01-01", timezone.utc, ["2026-01-01"], object()):
            with self.assertRaises(CroniterBadTypeRangeError):
                croniter("0 0 * * *", start_time=bad)
        # datetime, int, float and None (defaults to now) stay accepted.
        croniter("0 0 * * *", start_time=datetime(2026, 1, 1))
        croniter("0 0 * * *", start_time=1767139200)
        croniter("0 0 * * *", start_time=1767139200.5)
        it = croniter("0 0 * * *")
        self.assertIsInstance(it.get_next(datetime), datetime)
        it = croniter("0 0 * * *", start_time=datetime(2026, 1, 1))
        it.set_current(datetime(2026, 2, 1), force=True)
        with self.assertRaises(CroniterBadTypeRangeError):
            it.set_current("2026-03-01", force=True)
        it.set_current(None, force=True)  # None is a no-op

        # Numeric types registered with the numbers ABCs but not subclassing
        # int/float, such as numpy.int64, are timestamps too.
        class Timestamp:
            pass

        numbers.Integral.register(Timestamp)
        ts = Timestamp()
        it.set_current(ts, force=True)
        self.assertIs(it.cur, ts)

    def test_non_string_expression_type(self):
        # Non-str expressions must raise croniter's own type error instead of
        # leaking a raw AttributeError/TypeError from inside the parser.
        for bad in (123, None, 2.5, b"0 0 * * *", ["0", "0", "*", "*", "*"], object()):
            with self.assertRaises(CroniterBadTypeRangeError):
                croniter(bad)
            with self.assertRaises(CroniterBadTypeRangeError):
                croniter.expand(bad)
            self.assertFalse(croniter.is_valid(bad), bad)

    def test_is_valid_strict(self):
        # Feb 31 - never exists
        self.assertTrue(croniter.is_valid("0 0 31 2 *"))
        self.assertFalse(croniter.is_valid("0 0 31 2 *", strict=True))
        # Feb 30 - never exists
        self.assertFalse(croniter.is_valid("0 0 30 2 *", strict=True))
        # Apr 31 - never exists
        self.assertFalse(croniter.is_valid("0 0 31 4 *", strict=True))
        # Jun 31 - never exists
        self.assertFalse(croniter.is_valid("0 0 31 6 *", strict=True))
        # Feb 29 without year - valid (leap years exist)
        self.assertTrue(croniter.is_valid("0 0 29 2 *", strict=True))
        # Jan 31 - valid
        self.assertTrue(croniter.is_valid("0 0 31 1 *", strict=True))
        # Day 31 in months 1,2 - day 31 is reachable in Jan
        self.assertTrue(croniter.is_valid("0 0 31 1,2 *", strict=True))
        # Day 30 in months 2,4 - day 30 is reachable in Apr
        self.assertTrue(croniter.is_valid("0 0 30 2,4 *", strict=True))
        # Wildcard month - always valid
        self.assertTrue(croniter.is_valid("0 0 31 * *", strict=True))
        # Wildcard day - always valid
        self.assertTrue(croniter.is_valid("0 0 * 2 *", strict=True))
        # Last day of month - always valid
        self.assertTrue(croniter.is_valid("0 0 l * *", strict=True))
        # Normal expressions remain valid
        self.assertTrue(croniter.is_valid("0 * * * *", strict=True))
        self.assertTrue(croniter.is_valid("*/5 * * * *", strict=True))
        # expand() also supports strict
        with self.assertRaises(CroniterBadCronError):
            croniter.expand("0 0 31 2 *", strict=True)

    def test_is_valid_strict_day_of_week_or(self):
        # Under the default day_or=True semantics a restricted plain
        # day-of-week is unioned with day-of-month, so an impossible
        # day-of-month does not make the expression unsatisfiable: the
        # weekday side still fires in that month.
        base = datetime(2026, 1, 1)
        for expr, first in (
            ("0 0 31 2 1", datetime(2026, 2, 2)),  # Mondays in February
            ("0 0 31 4 mon-fri", datetime(2026, 4, 1)),
            ("0 0 30 2 */2", datetime(2026, 2, 1)),
            ("0 0 31 2 0-6", datetime(2026, 2, 1)),
        ):
            self.assertTrue(croniter.is_valid(expr, strict=True), expr)
            croniter.expand(expr, strict=True)  # must not raise
            self.assertEqual(croniter(expr, base).get_next(datetime), first, expr)
        # Same with an explicit non-leap strict_year: Feb 29 never occurs
        # in 2023, but the Mondays of February 2023 do.
        self.assertTrue(croniter.is_valid("0 0 29 2 1", strict=True, strict_year=2023))
        # Controls: no weekday side to rescue the impossible day-of-month.
        # "*" and "?" leave day-of-week unrestricted, and the "#" / "L"
        # weekday forms intersect with day-of-month instead of unioning.
        for expr in ("0 0 31 2 *", "0 0 31 2 ?", "0 0 31 2 1#1", "0 0 31 2 l1"):
            self.assertFalse(croniter.is_valid(expr, strict=True), expr)
        # With day_or=False both day fields must hold, so the weekday side
        # rescues nothing: these schedules never fire.
        for expr in ("0 0 31 2 1", "0 0 30 2 */2"):
            self.assertFalse(croniter.is_valid(expr, strict=True, day_or=False), expr)
            with self.assertRaises(CroniterBadCronError):
                croniter.expand(expr, strict=True, day_or=False)

    def test_is_valid_strict_with_year(self):
        # Feb 29 in a leap year - valid
        self.assertTrue(croniter.is_valid("0 0 29 2 * 0 2024", strict=True))
        self.assertTrue(croniter.is_valid("0 0 29 2 * 0 2028", strict=True))
        # Feb 29 in a non-leap year - invalid
        self.assertFalse(croniter.is_valid("0 0 29 2 * 0 2023", strict=True))
        self.assertFalse(croniter.is_valid("0 0 29 2 * 0 2025", strict=True))
        # Feb 29 with mixed years (some leap, some not) - valid
        self.assertTrue(croniter.is_valid("0 0 29 2 * 0 2023,2024", strict=True))
        # Feb 29 with year range including a leap year - valid
        self.assertTrue(croniter.is_valid("0 0 29 2 * 0 2023-2025", strict=True))
        # Feb 29 with year range of all non-leap years - invalid
        self.assertFalse(croniter.is_valid("0 0 29 2 * 0 2025-2027", strict=True))
        # Feb 31 with any year - always invalid
        self.assertFalse(croniter.is_valid("0 0 31 2 * 0 2024", strict=True))
        # Feb 30 with leap year - still invalid (leap year only adds day 29)
        self.assertFalse(croniter.is_valid("0 0 30 2 * 0 2024", strict=True))
        # Wildcard year - Feb 29 valid (leap years exist)
        self.assertTrue(croniter.is_valid("0 0 29 2 * 0 *", strict=True))

    def test_is_valid_strict_year_parameter(self):
        # 5-field expression with strict_year parameter
        # Feb 29 with leap year param - valid
        self.assertTrue(croniter.is_valid("0 0 29 2 *", strict=True, strict_year=2024))
        self.assertTrue(croniter.is_valid("0 0 29 2 *", strict=True, strict_year=2000))
        # Feb 29 with non-leap year param - invalid
        self.assertFalse(croniter.is_valid("0 0 29 2 *", strict=True, strict_year=2023))
        self.assertFalse(croniter.is_valid("0 0 29 2 *", strict=True, strict_year=1900))
        # Feb 31 - invalid regardless of year
        self.assertFalse(croniter.is_valid("0 0 31 2 *", strict=True, strict_year=2024))
        # strict_year as list of years
        self.assertTrue(croniter.is_valid("0 0 29 2 *", strict=True, strict_year=[2023, 2024]))
        self.assertFalse(croniter.is_valid("0 0 29 2 *", strict=True, strict_year=[2023, 2025]))
        # Non-Feb months ignore strict_year
        self.assertTrue(croniter.is_valid("0 0 31 1 *", strict=True, strict_year=2023))
        # strict_year without strict has no effect (backward compatible)
        self.assertTrue(croniter.is_valid("0 0 31 2 *", strict_year=2024))

    def test_is_valid_strict_last_day_and_nearest_weekday(self):
        # "l" is the month's own last day and a "W" day is clamped to it, so a day
        # field holding either resolves in every month and stays valid. Each
        # expression below has a fire time, which is what the check used to reject.
        base = datetime(2024, 1, 1)
        for expr, first in (
            ("0 0 30,l 2 *", datetime(2024, 2, 29)),
            ("0 0 31,l 2 *", datetime(2024, 2, 29)),
            ("0 0 31w 2 *", datetime(2024, 2, 29)),
            ("0 0 31w 4 *", datetime(2024, 4, 30)),
            ("0 0 31w 2,4 *", datetime(2024, 2, 29)),
        ):
            self.assertTrue(croniter.is_valid(expr, strict=True), expr)
            self.assertEqual(croniter(expr, base).get_next(datetime), first, expr)
        # A literal day the month is too short for is still rejected
        self.assertFalse(croniter.is_valid("0 0 30 2 *", strict=True))
        self.assertFalse(croniter.is_valid("0 0 30,31 2 *", strict=True))
        self.assertFalse(croniter.is_valid("0 0 31 4 *", strict=True))

    def test_nearest_weekday_basic(self):
        # 15W: nearest weekday to the 15th
        # Jan 2024: 15th is Monday -> fires on 15th
        base = datetime(2024, 1, 1)
        itr = croniter("0 9 15W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 1, 15, 9, 0))

        # Feb 2024: 15th is Thursday -> fires on 15th
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 2, 15, 9, 0))

        # Mar 2024: 15th is Friday -> fires on 15th
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 3, 15, 9, 0))

    def test_nearest_weekday_saturday(self):
        # Jun 2024: 15th is Saturday -> fires on Friday 14th
        base = datetime(2024, 6, 1)
        itr = croniter("0 9 15W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 6, 14, 9, 0))

    def test_nearest_weekday_sunday(self):
        # Sep 2024: 15th is Sunday -> fires on Monday 16th
        base = datetime(2024, 9, 1)
        itr = croniter("0 9 15W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 9, 16, 9, 0))

    def test_nearest_weekday_first_saturday(self):
        # 1W: 1st is Saturday -> fires on Monday 3rd (no backward month crossing)
        # Jun 2024: 1st is Saturday
        base = datetime(2024, 5, 31)
        itr = croniter("0 9 1W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 6, 3, 9, 0))

    def test_nearest_weekday_last_day_sunday(self):
        # 31W in Mar 2025: 31st is Monday -> fires on 31st
        base = datetime(2025, 3, 1)
        itr = croniter("0 9 31W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2025, 3, 31, 9, 0))

    def test_nearest_weekday_end_of_month_boundary(self):
        # 30W in Nov 2024: 30th is Saturday -> fires on Friday 29th
        base = datetime(2024, 11, 1)
        itr = croniter("0 9 30W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 11, 29, 9, 0))

        # 31W in a month with only 30 days (Nov): clamps to 30th (Sat) -> Fri 29th
        base = datetime(2024, 11, 1)
        itr = croniter("0 9 31W * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 11, 29, 9, 0))

    def test_nearest_weekday_wn_format(self):
        # W15 format (prefix) should work the same as 15W
        base = datetime(2024, 1, 1)
        itr = croniter("0 9 W15 * *", base)
        n = itr.get_next(datetime)
        self.assertEqual(n, datetime(2024, 1, 15, 9, 0))

    def test_nearest_weekday_get_prev(self):
        # Test get_prev with W
        base = datetime(2024, 6, 30)
        itr = croniter("0 9 15W * *", base)
        # Jun 2024: 15th is Saturday -> nearest weekday is Friday 14th
        n = itr.get_prev(datetime)
        self.assertEqual(n, datetime(2024, 6, 14, 9, 0))

    def test_nearest_weekday_is_valid(self):
        self.assertTrue(croniter.is_valid("0 9 15W * *"))
        self.assertTrue(croniter.is_valid("0 9 W15 * *"))
        self.assertTrue(croniter.is_valid("0 9 1W * *"))
        self.assertTrue(croniter.is_valid("0 9 31W * *"))
        # W cannot be used with list or range
        self.assertFalse(croniter.is_valid("0 9 15W,16 * *"))
        self.assertFalse(croniter.is_valid("0 9 1,15W * *"))
        # Out of range
        self.assertFalse(croniter.is_valid("0 9 0W * *"))
        self.assertFalse(croniter.is_valid("0 9 32W * *"))

    def test_nearest_weekday_iteration(self):
        # Test iteration across multiple months
        base = datetime(2023, 12, 31)
        itr = croniter("0 0 1W * *", base)
        results = [itr.get_next(datetime) for _ in range(6)]
        # Jan 2024: 1st is Mon -> 1st
        self.assertEqual(results[0], datetime(2024, 1, 1, 0, 0))
        # Feb 2024: 1st is Thu -> 1st
        self.assertEqual(results[1], datetime(2024, 2, 1, 0, 0))
        # Mar 2024: 1st is Fri -> 1st
        self.assertEqual(results[2], datetime(2024, 3, 1, 0, 0))
        # Apr 2024: 1st is Mon -> 1st
        self.assertEqual(results[3], datetime(2024, 4, 1, 0, 0))
        # May 2024: 1st is Wed -> 1st
        self.assertEqual(results[4], datetime(2024, 5, 1, 0, 0))
        # Jun 2024: 1st is Sat -> Mon 3rd
        self.assertEqual(results[5], datetime(2024, 6, 3, 0, 0))

    def test_exactly_the_same_minute(self):
        base = datetime(2018, 3, 5, 12, 30, 50)
        itr = croniter("30 7,12,17 * * *", base)
        n1 = itr.get_prev(datetime)
        self.assertEqual(12, n1.hour)

        n2 = itr.get_prev(datetime)
        self.assertEqual(7, n2.hour)

        n3 = itr.get_next(datetime)
        self.assertEqual(12, n3.hour)

    def test_next_when_now_satisfies_cron(self):
        ts_a = datetime(2018, 5, 21, 0, 3, 0)
        ts_b = datetime(2018, 5, 21, 0, 4, 20)
        test_cron = "4 * * * *"

        next_a = croniter(test_cron, start_time=ts_a).get_next()
        next_b = croniter(test_cron, start_time=ts_b).get_next()

        self.assertTrue(next_b > next_a)

    def test_milliseconds(self):
        """
        https://github.com/taichino/croniter/issues/107
        """

        _croniter = partial(croniter, "0 10 * * *", ret_type=datetime)

        dt = datetime(2018, 1, 2, 10, 0, 0, 500)
        self.assertEqual(_croniter(start_time=dt).get_prev(), datetime(2018, 1, 2, 10, 0))
        self.assertEqual(_croniter(start_time=dt).get_next(), datetime(2018, 1, 3, 10, 0))

        dt = datetime(2018, 1, 2, 10, 0, 1, 0)
        self.assertEqual(_croniter(start_time=dt).get_prev(), datetime(2018, 1, 2, 10, 0))
        self.assertEqual(_croniter(start_time=dt).get_next(), datetime(2018, 1, 3, 10, 0))

        dt = datetime(2018, 1, 2, 9, 59, 59, 999999)
        self.assertEqual(_croniter(start_time=dt).get_prev(), datetime(2018, 1, 1, 10, 0))
        self.assertEqual(_croniter(start_time=dt).get_next(), datetime(2018, 1, 2, 10, 0))

    def test_invalid_zerorepeat(self):
        self.assertFalse(croniter.is_valid("*/0 * * * *"))
        # a zero step must be rejected the same way in every range form, not
        # only `*/0`/`low-high/0` (low < high).  `low == high` and the reversed
        # `low > high` forms previously reached `range(..., 0)` and surfaced a
        # bare `ValueError` out of the constructor instead of CroniterBadCronError.
        for expr in ("5-5/0 * * * *", "59-0/0 * * * *", "* * 31-1/0 * *", "* * * * 6-0/0"):
            self.assertFalse(croniter.is_valid(expr))
            self.assertRaises(CroniterBadCronError, croniter, expr, datetime(2020, 1, 1))

    def test_weekday_range(self):
        ret = []
        # jan 14 is monday
        dt = datetime(2019, 1, 14, 0, 0, 0, 0)
        for i in range(10):
            c = croniter("0 0 * * 2-4 *", start_time=dt)
            dt = datetime.fromtimestamp(c.get_next(), dateutil.tz.tzutc()).replace(tzinfo=None)
            ret.append(dt)
            dt += timedelta(days=1)
        sret = [str(r) for r in ret]
        self.assertEqual(
            sret,
            [
                "2019-01-15 00:00:00",
                "2019-01-16 00:00:01",
                "2019-01-17 00:00:02",
                "2019-01-22 00:00:00",
                "2019-01-23 00:00:01",
                "2019-01-24 00:00:02",
                "2019-01-29 00:00:00",
                "2019-01-30 00:00:01",
                "2019-01-31 00:00:02",
                "2019-02-05 00:00:00",
            ],
        )
        ret = []
        dt = datetime(2019, 1, 14, 0, 0, 0, 0)
        for i in range(10):
            c = croniter("0 0 * * 0-6 *", start_time=dt)
            dt = datetime.fromtimestamp(c.get_next(), dateutil.tz.tzutc()).replace(tzinfo=None)
            ret.append(dt)
            dt += timedelta(days=1)
        sret = [str(r) for r in ret]
        self.assertEqual(
            sret,
            [
                "2019-01-14 00:00:01",
                "2019-01-15 00:00:02",
                "2019-01-16 00:00:03",
                "2019-01-17 00:00:04",
                "2019-01-18 00:00:05",
                "2019-01-19 00:00:06",
                "2019-01-20 00:00:07",
                "2019-01-21 00:00:08",
                "2019-01-22 00:00:09",
                "2019-01-23 00:00:10",
            ],
        )

    def test_issue_monsun_117(self):
        ret = []
        dt = datetime(2019, 1, 14, 0, 0, 0, 0)
        for i in range(12):
            # c = croniter("0 0 * * Mon-Sun *", start_time=dt)
            c = croniter("0 0 * * Wed-Sun *", start_time=dt)
            dt = datetime.fromtimestamp(c.get_next(), tz=dateutil.tz.tzutc()).replace(tzinfo=None)
            ret.append(dt)
            dt += timedelta(days=1)
        sret = [str(r) for r in ret]
        self.assertEqual(
            sret,
            [
                "2019-01-16 00:00:00",
                "2019-01-17 00:00:01",
                "2019-01-18 00:00:02",
                "2019-01-19 00:00:03",
                "2019-01-20 00:00:04",
                "2019-01-23 00:00:00",
                "2019-01-24 00:00:01",
                "2019-01-25 00:00:02",
                "2019-01-26 00:00:03",
                "2019-01-27 00:00:04",
                "2019-01-30 00:00:00",
                "2019-01-31 00:00:01",
            ],
        )

    def test_mixdow(self):
        base = datetime(2018, 10, 1, 0, 0)
        itr = croniter("1 1 7,14,21,L * *", base)
        self.assertTrue(isinstance(itr.get_next(), float))

    def test_match(self):
        self.assertTrue(croniter.match("0 0 * * *", datetime(2019, 1, 14, 0, 0, 0, 0)))
        self.assertFalse(croniter.match("0 0 * * *", datetime(2019, 1, 14, 0, 1, 0, 0)))
        self.assertTrue(croniter.match("0 0 * * * 1", datetime(2023, 5, 25, 0, 0, 1, 0)))
        self.assertFalse(croniter.match("0 0 * * * 1", datetime(2023, 5, 25, 0, 0, 2, 0)))
        self.assertTrue(croniter.match("31 * * * *", datetime(2019, 1, 14, 1, 31, 0, 0)))
        self.assertTrue(
            croniter.match("0 0 10 * wed", datetime(2020, 6, 10, 0, 0, 0, 0), day_or=True)
        )
        self.assertTrue(
            croniter.match("0 0 10 * fri", datetime(2020, 6, 10, 0, 0, 0, 0), day_or=True)
        )
        self.assertTrue(
            croniter.match("0 0 10 * fri", datetime(2020, 6, 12, 0, 0, 0, 0), day_or=True)
        )
        self.assertTrue(
            croniter.match("0 0 10 * wed", datetime(2020, 6, 10, 0, 0, 0, 0), day_or=False)
        )
        self.assertFalse(
            croniter.match("0 0 10 * fri", datetime(2020, 6, 10, 0, 0, 0, 0), day_or=False)
        )
        self.assertFalse(
            croniter.match("0 0 10 * fri", datetime(2020, 6, 12, 0, 0, 0, 0), day_or=False)
        )

    def test_match_timestamp(self):
        ts = datetime_to_timestamp(datetime(2019, 1, 14, 0, 0, 0))
        self.assertEqual(ts, 1547424000.0)
        self.assertTrue(croniter.match("0 0 * * *", ts))
        self.assertTrue(croniter.match("0 0 * * *", int(ts)))
        self.assertTrue(croniter.match("0 0 * * *", ts + 59))
        self.assertFalse(croniter.match("0 0 * * *", ts + 61))

    def test_match_precision(self):
        # Default precision for 5-field cron is 60 seconds
        # so 59 seconds off still matches
        self.assertTrue(croniter.match("0 0 * * *", datetime(2019, 1, 14, 0, 0, 59, 0)))
        # but 61 seconds off does not
        self.assertFalse(croniter.match("0 0 * * *", datetime(2019, 1, 14, 0, 1, 1, 0)))

        # With explicit precision_in_seconds=1, only exact second matches
        self.assertTrue(
            croniter.match("0 0 * * *", datetime(2019, 1, 14, 0, 0, 0, 0), precision_in_seconds=1)
        )
        self.assertFalse(
            croniter.match("0 0 * * *", datetime(2019, 1, 14, 0, 0, 59, 0), precision_in_seconds=1)
        )

        # Default precision for 6-field cron is 1 second
        self.assertTrue(croniter.match("0 0 * * * 0", datetime(2019, 1, 14, 0, 0, 0, 0)))
        self.assertFalse(croniter.match("0 0 * * * 0", datetime(2019, 1, 14, 0, 0, 1, 0)))

        # With explicit precision_in_seconds=60 on a 6-field cron, 59 seconds off matches
        self.assertTrue(
            croniter.match(
                "0 0 * * * 0", datetime(2019, 1, 14, 0, 0, 59, 0), precision_in_seconds=60
            )
        )

    def test_match_range_precision(self):
        # With precision_in_seconds=1, match_range is strict
        self.assertFalse(
            croniter.match_range(
                "0 0 * * *",
                datetime(2019, 1, 14, 0, 0, 30, 0),
                datetime(2019, 1, 14, 0, 0, 40, 0),
                precision_in_seconds=1,
            )
        )
        # With default precision (60s), same range matches
        self.assertTrue(
            croniter.match_range(
                "0 0 * * *",
                datetime(2019, 1, 14, 0, 0, 30, 0),
                datetime(2019, 1, 14, 0, 0, 40, 0),
            )
        )

    def test_match_handle_bad_cron(self):
        # some cron expression can"t get prev value and should not raise exception
        self.assertFalse(croniter.match("0 0 31 1 1#1", datetime(2020, 1, 31), day_or=False))
        self.assertFalse(croniter.match("0 0 31 1 * 0 2024/2", datetime(2020, 1, 31)))

    def test_match_range(self):
        self.assertTrue(
            croniter.match_range(
                "0 0 * * *", datetime(2019, 1, 13, 0, 59, 0, 0), datetime(2019, 1, 14, 0, 1, 0, 0)
            )
        )
        self.assertFalse(
            croniter.match_range(
                "0 0 * * *", datetime(2019, 1, 13, 0, 1, 0, 0), datetime(2019, 1, 13, 0, 59, 0, 0)
            )
        )
        self.assertTrue(
            croniter.match_range(
                "0 0 * * * 1", datetime(2023, 5, 25, 0, 0, 0, 0), datetime(2023, 5, 25, 0, 0, 2, 0)
            )
        )
        self.assertFalse(
            croniter.match_range(
                "0 0 * * * 1", datetime(2023, 5, 25, 0, 0, 2, 0), datetime(2023, 5, 25, 0, 0, 4, 0)
            )
        )
        self.assertTrue(
            croniter.match_range(
                "0 0 * * * 1", datetime(2023, 5, 25, 0, 0, 1, 0), datetime(2023, 5, 25, 0, 0, 4, 0)
            )
        )
        self.assertTrue(
            croniter.match_range(
                "31 * * * *",
                datetime(2019, 1, 14, 1, 30, 0, 0),
                datetime(2019, 1, 14, 1, 31, 0, 0),
            )
        )
        self.assertTrue(
            croniter.match_range(
                "0 0 10 * wed",
                datetime(2020, 6, 9, 0, 0, 0, 0),
                datetime(2020, 6, 11, 0, 0, 0, 0),
                day_or=True,
            )
        )
        self.assertTrue(
            croniter.match_range(
                "0 0 10 * fri",
                datetime(2020, 6, 10, 0, 0, 0, 0),
                datetime(2020, 6, 11, 0, 0, 0, 0),
                day_or=True,
            )
        )
        self.assertTrue(
            croniter.match_range(
                "0 0 10 * fri",
                datetime(2020, 6, 11, 0, 0, 0, 0),
                datetime(2020, 6, 12, 0, 0, 0, 0),
                day_or=True,
            )
        )
        self.assertTrue(
            croniter.match_range(
                "0 0 10 * wed",
                datetime(2020, 6, 9, 0, 0, 0, 0),
                datetime(2020, 6, 12, 0, 0, 0, 0),
                day_or=False,
            )
        )
        self.assertFalse(
            croniter.match_range(
                "0 0 10 * fri",
                datetime(2020, 6, 8, 0, 0, 0, 0),
                datetime(2020, 6, 9, 0, 0, 0, 0),
                day_or=False,
            )
        )
        self.assertFalse(
            croniter.match_range(
                "0 0 10 * fri",
                datetime(2020, 6, 7, 0, 0, 0, 0),
                datetime(2020, 6, 11, 0, 0, 0, 0),
                day_or=False,
            )
        )
        self.assertFalse(
            croniter.match_range(
                "2 4 1 * wed",
                datetime(2019, 1, 1, 3, 2, 0, 0),
                datetime(2019, 1, 1, 5, 2, 0, 0),
                day_or=False,
            )
        )

    def test_match_range_timestamp(self):
        start = datetime_to_timestamp(datetime(2019, 1, 13, 12, 0, 0))
        stop = datetime_to_timestamp(datetime(2019, 1, 14, 0, 0, 0))
        self.assertTrue(croniter.match_range("0 12 * * *", start, stop))
        start = datetime_to_timestamp(datetime(2019, 1, 13, 13, 0, 0))
        stop = datetime_to_timestamp(datetime(2019, 1, 13, 15, 0, 0))
        self.assertFalse(croniter.match_range("0 12 * * *", start, stop))
        self.assertTrue(croniter.match_range("0 12 * * *", datetime(2019, 1, 13, 12, 0, 0), stop))

    def test_match_range_across_dst_fold(self):
        """New York falls back 2024-11-03 02:00 -> 01:00, so 01:00-01:59 occurs twice."""

        def first_pass(hour, minute):
            return datetime(2024, 11, 3, hour, minute, tzinfo=tz)

        def second_pass(hour, minute):
            return datetime(2024, 11, 3, hour, minute, tzinfo=tz, fold=1)

        for tz in (
            zoneinfo.ZoneInfo("America/New_York"),
            dateutil.tz.gettz("America/New_York"),
        ):
            for expr, start, stop, expected in (
                # One real hour, although both bounds read 01:30.
                ("0 * * * *", first_pass(1, 30), second_pass(1, 30), True),
                # Five real minutes, although the wall clock runs backwards.
                ("0 * * * *", first_pass(1, 55), second_pass(1, 0), True),
                ("50 * * * *", first_pass(1, 55), second_pass(1, 0), False),
                # Only the first 01:45 is in the interval.
                ("45 1 * * *", first_pass(1, 40), second_pass(1, 10), True),
                ("20 1 * * *", first_pass(1, 40), second_pass(1, 10), False),
                # The stop is past the fold and only the second 01:00 is in the interval.
                ("0 1 * * *", first_pass(1, 50), first_pass(2, 5), True),
                # Both bounds are in the second pass.
                ("15 1 * * *", second_pass(1, 10), second_pass(1, 20), True),
                ("15 1 * * *", second_pass(1, 20), second_pass(1, 40), False),
            ):
                with self.subTest(tz=tz, expr=expr, start=start, stop=stop):
                    self.assertEqual(croniter.match_range(expr, start, stop), expected)
                    # The same instants in pytz, which has a tzinfo object per UTC offset.
                    ny = pytz.timezone("America/New_York")
                    self.assertEqual(
                        croniter.match_range(expr, start.astimezone(ny), stop.astimezone(ny)),
                        expected,
                    )

    def test_match_precision_across_dst_change(self):
        """``precision_in_seconds`` is real elapsed time, not a wall clock difference."""
        tz = zoneinfo.ZoneInfo("America/New_York")
        # 00:50 is 80 minutes before the second 01:10.
        testdate = datetime(2024, 11, 3, 1, 10, tzinfo=tz, fold=1)
        self.assertFalse(croniter.match("50 0 * * *", testdate, precision_in_seconds=1800))
        self.assertTrue(croniter.match("50 0 * * *", testdate, precision_in_seconds=4801))
        # 2024-03-10 02:00 -> 03:00: 01:50 is 20 minutes before 03:10.
        testdate = datetime(2024, 3, 10, 3, 10, tzinfo=tz)
        self.assertTrue(croniter.match("50 1 * * *", testdate, precision_in_seconds=1800))

    def test_match_range_open_lower_bound(self):
        """A lower bound that has no UTC equivalent still works."""
        tz = zoneinfo.ZoneInfo("Europe/Berlin")
        start = datetime.min.replace(tzinfo=tz)
        self.assertTrue(
            croniter.match_range("0 0 * * *", start, datetime(2024, 7, 1, 12, 0, tzinfo=tz))
        )

    def test_dst_issue90_st31ny(self):
        """Test DST gap with cron job every day at 02:01.

        Paris jumps forward: 2020-03-29 02:00 -> 03:00 (UTC+1 -> UTC+2).
        So 2020-03-29 02:01 does not exist in local time.

        This fixes https://github.com/taichino/croniter/issues/90#issuecomment-605615205
        """
        expected_schedule = [
            "2020-03-28T02:01:00+01:00",  # only checked for get_prev
            "2020-03-29T03:00:00+02:00",
            "2020-03-30T02:01:00+02:00",
            "2020-03-31T02:01:00+02:00",  # only checked for get_next
        ]

        tz = zoneinfo.ZoneInfo("Europe/Paris")
        now = datetime(2020, 3, 29, 1, 59, 55, tzinfo=tz)
        it = croniter("1 2 * * *", now)
        schedule = [it.get_next(datetime).isoformat() for _ in range(3)]
        self.assertEqual(schedule, expected_schedule[1:])

        schedule = [it.get_prev(datetime).isoformat() for _ in range(3)]
        self.assertEqual(schedule, list(reversed(expected_schedule[:-1])))

    def test_dst_issue90_st31ny_pytz(self):
        """Test DST gap with cron job every day at 02:01.

        Paris jumps forward: 2020-03-29 02:00 -> 03:00 (UTC+1 -> UTC+2).
        So 2020-03-29 02:01 does not exist in local time.

        This fixes https://github.com/taichino/croniter/issues/90#issuecomment-605615205
        """
        expected_schedule = [
            "2020-03-28T02:01:00+01:00",  # only checked for get_prev
            "2020-03-29T03:00:00+02:00",
            "2020-03-30T02:01:00+02:00",
            "2020-03-31T02:01:00+02:00",  # only checked for get_next
        ]

        tz = pytz.timezone("Europe/Paris")
        now = tz.localize(datetime(2020, 3, 29, 1, 59, 55))
        it = croniter("1 2 * * *", now)
        schedule = [it.get_next(datetime).isoformat() for _ in range(3)]
        self.assertEqual(schedule, expected_schedule[1:])

        schedule = [it.get_prev(datetime).isoformat() for _ in range(3)]
        self.assertEqual(schedule, list(reversed(expected_schedule[:-1])))

    def test_dst_iter(self):
        """Test Hebron jumps one hour forward on 2022-03-27 00:00 (UTC+2 -> UTC+3)."""
        tz = zoneinfo.ZoneInfo("Asia/Hebron")
        now = datetime(2022, 3, 25, 0, 0, 0, tzinfo=tz)
        it = croniter("0 0 * * *", now)
        ret = [
            it.get_next(datetime).isoformat(),
            it.get_next(datetime).isoformat(),
            it.get_next(datetime).isoformat(),
        ]
        self.assertEqual(
            ret,
            [
                "2022-03-26T00:00:00+02:00",
                "2022-03-27T01:00:00+03:00",
                "2022-03-28T00:00:00+03:00",
            ],
        )

    def test_dst_iter_pytz(self):
        """Test Hebron jumps one hour forward on 2022-03-27 00:00 (UTC+2 -> UTC+3)."""
        tz = pytz.timezone("Asia/Hebron")
        now = tz.localize(datetime(2022, 3, 25, 0, 0, 0))
        it = croniter("0 0 * * *", now)
        ret = [
            it.get_next(datetime).isoformat(),
            it.get_next(datetime).isoformat(),
            it.get_next(datetime).isoformat(),
        ]
        self.assertEqual(
            ret,
            [
                "2022-03-26T00:00:00+02:00",
                "2022-03-27T01:00:00+03:00",
                "2022-03-28T00:00:00+03:00",
            ],
        )

    def test_dst_negative_dst_zone_ambiguous_pytz(self):
        """Test Europe/Dublin (negative DST encoding) fall-back ambiguity.

        On 2019-10-27 local 01:00 occurs twice (IST +01:00 first, then
        GMT +00:00), so both instants are valid fire times for an hourly
        schedule. croniter used to raise AssertionError from the pytz
        ambiguous-time handling instead of enumerating them.
        """
        tz = pytz.timezone("Europe/Dublin")
        start = tz.localize(datetime(2019, 10, 26, 12, 0))
        it = croniter("0 1 * * *", start)
        ret = [
            it.get_next(datetime).isoformat(),
            it.get_next(datetime).isoformat(),
            it.get_next(datetime).isoformat(),
        ]
        self.assertEqual(
            ret,
            [
                "2019-10-27T01:00:00+01:00",
                "2019-10-27T01:00:00+00:00",
                "2019-10-28T01:00:00+00:00",
            ],
        )

    def test_dst_gap_shift_is_not_a_fire_time(self):
        """Lord Howe jumps forward by 30 minutes: 02:00 (+10:30) -> 02:30 (+11:00).

        For the hourly schedule ``0 * * * *`` the 02:00 slot does not exist on
        2019-10-06, and the alternative resolution walks forward to 02:30,
        which the expression does not name (minute 30 vs minute 0). Before the
        fix every one of ``get_next``, ``get_prev``, ``match`` and
        ``croniter_range`` could surface that manufactured 02:30 as a fire
        time; they must now all skip it.
        """
        tz = zoneinfo.ZoneInfo("Australia/Lord_Howe")

        # ``get_next`` from 01:43 already returned 03:00 on main, but from
        # 01:03 main returned the gap-shifted 02:30+11:00. Cover both paths.
        nxt_from_late = croniter("0 * * * *", datetime(2019, 10, 6, 1, 43, tzinfo=tz)).get_next(
            datetime
        )
        self.assertEqual(nxt_from_late.isoformat(), "2019-10-06T03:00:00+11:00")

        nxt = croniter("0 * * * *", datetime(2019, 10, 6, 1, 3, tzinfo=tz)).get_next(datetime)
        self.assertEqual(nxt.isoformat(), "2019-10-06T03:00:00+11:00")

        prv = croniter("0 * * * *", nxt).get_prev(datetime)
        self.assertEqual(prv.isoformat(), "2019-10-06T01:00:00+10:30")
        self.assertLess(prv, datetime(2019, 10, 6, 1, 3, tzinfo=tz))

        self.assertFalse(croniter.match("0 * * * *", datetime(2019, 10, 6, 2, 30, tzinfo=tz)))
        # 02:30 is a legitimate fire time when the expression names minute 30.
        self.assertTrue(croniter.match("0,30 * * * *", datetime(2019, 10, 6, 2, 30, tzinfo=tz)))

        # ``croniter_range`` walks the same _calc code through the gap and
        # must not list 02:30 either, forward or reverse.
        forward = [
            r.isoformat()
            for r in croniter_range(
                datetime(2019, 10, 6, 0, 0, tzinfo=tz),
                datetime(2019, 10, 6, 5, 0, tzinfo=tz),
                "0 * * * *",
            )
        ]
        self.assertEqual(
            forward,
            [
                "2019-10-06T00:00:00+10:30",
                "2019-10-06T01:00:00+10:30",
                "2019-10-06T03:00:00+11:00",
                "2019-10-06T04:00:00+11:00",
                "2019-10-06T05:00:00+11:00",
            ],
        )
        self.assertNotIn("2019-10-06T02:30:00+11:00", forward)

        reverse = [
            r.isoformat()
            for r in croniter_range(
                datetime(2019, 10, 6, 5, 0, tzinfo=tz),
                datetime(2019, 10, 6, 0, 0, tzinfo=tz),
                "0 * * * *",
            )
        ]
        self.assertEqual(
            reverse,
            [
                "2019-10-06T05:00:00+11:00",
                "2019-10-06T04:00:00+11:00",
                "2019-10-06T03:00:00+11:00",
                "2019-10-06T01:00:00+10:30",
                "2019-10-06T00:00:00+10:30",
            ],
        )
        self.assertNotIn("2019-10-06T02:30:00+11:00", reverse)

    def test_dst_gap_shift_is_not_a_fire_time_pytz(self):
        """Lord Howe jumps forward by 30 minutes: 02:00 (+10:30) -> 02:30 (+11:00).

        Same schedule as the zoneinfo variant: the gap-shifted 02:30 wall
        clock must not be reported by ``get_next``, ``get_prev``,
        ``match`` or ``croniter_range`` as a fire time of ``0 * * * *``.
        """
        tz = pytz.timezone("Australia/Lord_Howe")
        start = tz.localize(datetime(2019, 10, 6, 1, 43))
        nxt = croniter("0 * * * *", start).get_next(datetime)
        self.assertEqual(nxt.isoformat(), "2019-10-06T03:00:00+11:00")

        # ``get_next`` from 01:03 returned the gap-shifted 02:30+11:00 on main.
        nxt_from_early = croniter("0 * * * *", tz.localize(datetime(2019, 10, 6, 1, 3))).get_next(
            datetime
        )
        self.assertEqual(nxt_from_early.isoformat(), "2019-10-06T03:00:00+11:00")

        prv = croniter("0 * * * *", nxt).get_prev(datetime)
        self.assertEqual(prv.isoformat(), "2019-10-06T01:00:00+10:30")
        self.assertLess(prv, start)

        self.assertFalse(croniter.match("0 * * * *", tz.localize(datetime(2019, 10, 6, 2, 30))))
        # 02:30 is a legitimate fire time when the expression names minute 30.
        self.assertTrue(croniter.match("0,30 * * * *", tz.localize(datetime(2019, 10, 6, 2, 30))))

    def test_dst_fold_other_than_one_hour_on_the_hour(self):
        """Repeated wall clock ranges other than one hour starting on the hour.

        Lord Howe falls back by 30 minutes: 02:00 (+11:00) -> 01:30 (+10:30),
        so 01:30-01:59 occurs twice. Chatham falls back by one hour at 03:45
        (+13:45) -> 02:45 (+12:45), so 02:45-03:44 occurs twice. Troll falls
        back by two hours: 03:00 (+02:00) -> 01:00 (+00:00). The second pass
        of those wall clocks was skipped when the search for the other UTC
        offset started before the repeated range.
        """
        lord_howe = zoneinfo.ZoneInfo("Australia/Lord_Howe")
        chatham = zoneinfo.ZoneInfo("Pacific/Chatham")

        it = croniter("18-33 * * * *", datetime(2021, 4, 4, 1, 56, tzinfo=lord_howe))
        self.assertEqual(
            [it.get_next(datetime).isoformat() for _ in range(5)],
            [
                "2021-04-04T01:30:00+10:30",
                "2021-04-04T01:31:00+10:30",
                "2021-04-04T01:32:00+10:30",
                "2021-04-04T01:33:00+10:30",
                "2021-04-04T02:18:00+10:30",
            ],
        )

        # 02:45-02:59 (+12:45) is still to come at 03:37 (+13:45). The same
        # call with "50 2 * * *" already found 02:50 (+12:45).
        nxt = croniter("* 2 * * *", datetime(2023, 4, 2, 3, 37, tzinfo=chatham)).get_next(datetime)
        self.assertEqual(nxt.isoformat(), "2023-04-02T02:45:00+12:45")

        # 03:44 (+13:45) is four minutes before 02:48 (+12:45). The same call
        # with "44 3 * * *" already found it.
        prv = croniter("* 3 * * *", datetime(2023, 4, 2, 2, 48, tzinfo=chatham, fold=1)).get_prev(
            datetime
        )
        self.assertEqual(prv.isoformat(), "2023-04-02T03:44:00+13:45")

        # 01:40 (+00:00) comes an hour after 01:40 (+02:00).
        troll = zoneinfo.ZoneInfo("Antarctica/Troll")
        nxt = croniter("40 0,1 * * *", datetime(2021, 10, 31, 1, 40, tzinfo=troll)).get_next(
            datetime
        )
        self.assertEqual(nxt.isoformat(), "2021-10-31T01:40:00+00:00")

        forward = [
            r.isoformat()
            for r in croniter_range(
                datetime(2021, 4, 4, 1, 0, tzinfo=lord_howe),
                datetime(2021, 4, 4, 2, 30, tzinfo=lord_howe),
                "20,32 * * * *",
            )
        ]
        self.assertEqual(
            forward,
            [
                "2021-04-04T01:20:00+11:00",
                "2021-04-04T01:32:00+11:00",
                "2021-04-04T01:32:00+10:30",
                "2021-04-04T02:20:00+10:30",
            ],
        )

    def test_dst_fold_other_than_one_hour_on_the_hour_pytz(self):
        lord_howe = pytz.timezone("Australia/Lord_Howe")
        chatham = pytz.timezone("Pacific/Chatham")

        start = lord_howe.localize(datetime(2021, 4, 4, 1, 56), is_dst=True)
        nxt = croniter("18-33 * * * *", start).get_next(datetime)
        self.assertEqual(nxt.isoformat(), "2021-04-04T01:30:00+10:30")

        start = chatham.localize(datetime(2023, 4, 2, 3, 37), is_dst=True)
        nxt = croniter("* 2 * * *", start).get_next(datetime)
        self.assertEqual(nxt.isoformat(), "2023-04-02T02:45:00+12:45")

        start = chatham.localize(datetime(2023, 4, 2, 2, 48), is_dst=False)
        prv = croniter("* 3 * * *", start).get_prev(datetime)
        self.assertEqual(prv.isoformat(), "2023-04-02T03:44:00+13:45")

    def test_nth_wday_simple(self):
        def f(y, m, w):
            return croniter._get_nth_weekday_of_month(y, m, w)

        sun, mon, tue, wed, thu, fri, sat = range(7)

        self.assertEqual(f(2000, 1, mon), (3, 10, 17, 24, 31))
        self.assertEqual(f(2000, 2, tue), (1, 8, 15, 22, 29))  # Leap year
        self.assertEqual(f(2000, 3, wed), (1, 8, 15, 22, 29))
        self.assertEqual(f(2000, 4, thu), (6, 13, 20, 27))
        self.assertEqual(f(2000, 2, fri), (4, 11, 18, 25))
        self.assertEqual(f(2000, 2, sat), (5, 12, 19, 26))

    def test_nth_as_last_wday_simple(self):
        def f(y, m, w):
            return croniter._get_nth_weekday_of_month(y, m, w)[-1]

        sun, mon, tue, wed, thu, fri, sat = range(7)
        self.assertEqual(f(2000, 2, tue), 29)
        self.assertEqual(f(2000, 2, sun), 27)
        self.assertEqual(f(2000, 2, mon), 28)
        self.assertEqual(f(2000, 2, wed), 23)
        self.assertEqual(f(2000, 2, thu), 24)
        self.assertEqual(f(2000, 2, fri), 25)
        self.assertEqual(f(2000, 2, sat), 26)

    def test_wdom_core_leap_year(self):
        def f(y, m, w):
            return croniter._get_nth_weekday_of_month(y, m, w)[-1]

        sun, mon, tue, wed, thu, fri, sat = range(7)
        self.assertEqual(f(2000, 2, tue), 29)
        self.assertEqual(f(2000, 2, sun), 27)
        self.assertEqual(f(2000, 2, mon), 28)
        self.assertEqual(f(2000, 2, wed), 23)
        self.assertEqual(f(2000, 2, thu), 24)
        self.assertEqual(f(2000, 2, fri), 25)
        self.assertEqual(f(2000, 2, sat), 26)

    def test_lwom_friday(self):
        it = croniter("0 0 * * L5", datetime(1987, 1, 15), ret_type=datetime)
        items = [next(it) for i in range(12)]
        self.assertListEqual(
            items,
            [
                datetime(1987, 1, 30),
                datetime(1987, 2, 27),
                datetime(1987, 3, 27),
                datetime(1987, 4, 24),
                datetime(1987, 5, 29),
                datetime(1987, 6, 26),
                datetime(1987, 7, 31),
                datetime(1987, 8, 28),
                datetime(1987, 9, 25),
                datetime(1987, 10, 30),
                datetime(1987, 11, 27),
                datetime(1987, 12, 25),
            ],
        )

    def test_lwom_friday_2hours(self):
        # This works with +/- "days=1' in proc_day_of_week_last() and I don't know WHY?!?
        it = croniter("0 1,5 * * L5", datetime(1987, 1, 15), ret_type=datetime)
        items = [next(it) for i in range(12)]
        self.assertListEqual(
            items,
            [
                datetime(1987, 1, 30, 1),
                datetime(1987, 1, 30, 5),
                datetime(1987, 2, 27, 1),
                datetime(1987, 2, 27, 5),
                datetime(1987, 3, 27, 1),
                datetime(1987, 3, 27, 5),
                datetime(1987, 4, 24, 1),
                datetime(1987, 4, 24, 5),
                datetime(1987, 5, 29, 1),
                datetime(1987, 5, 29, 5),
                datetime(1987, 6, 26, 1),
                datetime(1987, 6, 26, 5),
            ],
        )

    def test_lwom_friday_2xh_2xm(self):
        it = croniter("0,30 1,5 * * L5", datetime(1987, 1, 15), ret_type=datetime)
        items = [next(it) for i in range(12)]
        self.assertListEqual(
            items,
            [
                datetime(1987, 1, 30, 1, 0),
                datetime(1987, 1, 30, 1, 30),
                datetime(1987, 1, 30, 5, 0),
                datetime(1987, 1, 30, 5, 30),
                datetime(1987, 2, 27, 1, 0),
                datetime(1987, 2, 27, 1, 30),
                datetime(1987, 2, 27, 5, 0),
                datetime(1987, 2, 27, 5, 30),
                datetime(1987, 3, 27, 1, 0),
                datetime(1987, 3, 27, 1, 30),
                datetime(1987, 3, 27, 5, 0),
                datetime(1987, 3, 27, 5, 30),
            ],
        )

    def test_lwom_saturday_rev(self):
        it = croniter("0 0 * * L6", datetime(2017, 12, 31), ret_type=datetime, is_prev=True)
        items = [next(it) for i in range(12)]
        self.assertListEqual(
            items,
            [
                datetime(2017, 12, 30),
                datetime(2017, 11, 25),
                datetime(2017, 10, 28),
                datetime(2017, 9, 30),
                datetime(2017, 8, 26),
                datetime(2017, 7, 29),
                datetime(2017, 6, 24),
                datetime(2017, 5, 27),
                datetime(2017, 4, 29),
                datetime(2017, 3, 25),
                datetime(2017, 2, 25),
                datetime(2017, 1, 28),
            ],
        )

    def test_lwom_tue_thu(self):
        it = croniter("0 0 * * L2,L4", datetime(2016, 6, 1), ret_type=datetime)
        items = [next(it) for i in range(10)]
        self.assertListEqual(
            items,
            [
                datetime(2016, 6, 28),
                datetime(2016, 6, 30),
                datetime(2016, 7, 26),
                datetime(2016, 7, 28),
                datetime(2016, 8, 25),  # last tuesday comes before the last thursday
                datetime(2016, 8, 30),
                datetime(2016, 9, 27),
                datetime(2016, 9, 29),
                datetime(2016, 10, 25),
                datetime(2016, 10, 27),
            ],
        )

    def test_hash_mixup_all_fri_3rd_sat(self):
        # It appears that it's not possible to MIX a literal dow with a `dow#n` format
        cron_a = "0 0 * * 6#3"
        cron_b = "0 0 * * 5"
        cron_c = "0 0 * * 5,6#3"
        start = datetime(2021, 3, 1)
        expect_a = [datetime(2021, 3, 20)]
        expect_b = [
            datetime(2021, 3, 5),
            datetime(2021, 3, 12),
            datetime(2021, 3, 19),
            datetime(2021, 3, 26),
        ]
        expect_c = sorted(set(expect_a) & set(expect_b))

        def getn(expr, n):
            it = croniter(expr, start, ret_type=datetime)
            return [next(it) for i in range(n)]

        self.assertListEqual(getn(cron_a, 1), expect_a)
        self.assertListEqual(getn(cron_b, 4), expect_b)
        with self.assertRaises(CroniterUnsupportedSyntaxError):
            self.assertListEqual(getn(cron_c, 5), expect_c)

    def test_lwom_mixup_all_fri_last_sat(self):
        # Based on the failure of test_hash_mixup_all_fri_3rd_sat, we should expect
        # this to fail too as this implementation simply extends nth_weekday_of_month
        cron_a = "0 0 * * L6"
        cron_b = "0 0 * * 5"
        cron_c = "0 0 * * 5,L6"
        start = datetime(2021, 3, 1)
        expect_a = [datetime(2021, 3, 27)]
        expect_b = [
            datetime(2021, 3, 5),
            datetime(2021, 3, 12),
            datetime(2021, 3, 19),
            datetime(2021, 3, 26),
        ]
        expect_c = sorted(set(expect_a) | set(expect_b))

        def getn(expr, n):
            it = croniter(expr, start, ret_type=datetime)
            return [next(it) for i in range(n)]

        self.assertListEqual(getn(cron_a, 1), expect_a)
        self.assertListEqual(getn(cron_b, 4), expect_b)
        with self.assertRaises(CroniterUnsupportedSyntaxError):
            self.assertListEqual(getn(cron_c, 5), expect_c)

    def test_mixup_same_dow_literal_and_nth(self):
        # "5,5#3" names every Friday, but the literal 5 used to be absorbed by the
        # 5#3 entry and only the 3rd Friday fired. Reject it like "5,6#3".
        for expr in ("0 0 * * 5,5#3", "0 0 * * 5,L5", "0 0 * * fri,fri#3", "0 0 * * 4-5,5#3"):
            with self.assertRaises(CroniterUnsupportedSyntaxError):
                croniter(expr)
            self.assertFalse(croniter.is_valid(expr))
        # A literal list covering the whole week is still accepted.
        self.assertTrue(croniter.is_valid("0 0 * 1 0-6,sat#3"))

    def test_lwom_mixup_firstlast_sat(self):
        # First saturday, last saturday
        start = datetime(2021, 3, 1)
        cron_a = "0 0 * * 6#1"
        cron_b = "0 0 * * L6"
        cron_c = "0 0 * * L6,6#1"
        expect_a = [datetime(2021, 3, 6), datetime(2021, 4, 3), datetime(2021, 5, 1)]
        expect_b = [datetime(2021, 3, 27), datetime(2021, 4, 24), datetime(2021, 5, 29)]
        expect_c = sorted(expect_a + expect_b)

        def getn(expr, n):
            it = croniter(expr, start, ret_type=datetime)
            return [next(it) for i in range(n)]

        self.assertListEqual(getn(cron_a, 3), expect_a)
        self.assertListEqual(getn(cron_b, 3), expect_b)
        self.assertListEqual(getn(cron_c, 6), expect_c)

    def test_lwom_mixup_4th_and_last(self):
        # 4th and last monday
        start = datetime(2021, 11, 1)
        cron_a = "0 0 * * 1#4"
        cron_b = "0 0 * * L1"
        cron_c = "0 0 * * 1#4,L1"
        expect_a = [datetime(2021, 11, 22), datetime(2021, 12, 27), datetime(2022, 1, 24)]
        expect_b = [datetime(2021, 11, 29), datetime(2021, 12, 27), datetime(2022, 1, 31)]
        expect_c = sorted(set(expect_a) | set(expect_b))

        def getn(expr, n):
            it = croniter(expr, start, ret_type=datetime)
            return [next(it) for i in range(n)]

        self.assertListEqual(getn(cron_a, 3), expect_a)
        self.assertListEqual(getn(cron_b, 3), expect_b)
        self.assertListEqual(getn(cron_c, 5), expect_c)

    def test_configure_second_location(self):
        base = datetime(2010, 8, 25, 0)
        itr = croniter("59 58 1 * * *", base, second_at_beginning=True)
        n = itr.get_next(datetime)
        self.assertEqual(n.year, base.year)
        self.assertEqual(n.month, base.month)
        self.assertEqual(n.day, base.day)
        self.assertEqual(n.hour, 1)
        self.assertEqual(n.minute, 58)
        self.assertEqual(n.second, 59)

    def test_nth_out_of_range(self):
        with self.assertRaises(CroniterBadCronError):
            croniter("0 0 * * 1#7")
        with self.assertRaises(CroniterBadCronError):
            croniter("0 0 * * 1#0")

    def test_nth_out_of_range_without_asserts(self):
        # python -O strips assert statements, so the nth bound must be
        # enforced by an ordinary check or 1#0 and 1#7 pass validation.
        code = (
            "import sys\n"
            "from croniter import croniter\n"
            "bad = [e for e in ('0 0 * * 1#0', '0 0 * * 1#7') if croniter.is_valid(e)]\n"
            "sys.exit(repr(bad) if bad else 0)\n"
        )
        # Point the child at the croniter under test, not whatever it resolves.
        module_file = sys.modules[croniter.__module__].__file__
        src_dir = os.path.dirname(os.path.dirname(os.path.abspath(module_file)))
        proc = subprocess.run(
            [sys.executable, "-O", "-c", code],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PYTHONPATH": src_dir},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_last_out_of_range(self):
        with self.assertRaises(CroniterBadCronError):
            croniter("0 0 * * L-1")
        with self.assertRaises(CroniterBadCronError):
            croniter("0 0 * * L8")

    def test_question_mark(self):
        base = datetime(2010, 8, 25, 15, 56)
        itr = croniter("0 0 1 * ?", base)
        n = itr.get_next(datetime)
        self.assertEqual(n.year, base.year)
        self.assertEqual(n.month, 9)
        self.assertEqual(n.day, 1)
        self.assertEqual(n.hour, 0)
        self.assertEqual(n.minute, 0)

    def test_invalid_question_mark(self):
        self.assertRaises(CroniterBadCronError, croniter, "? * * * *")
        self.assertRaises(CroniterBadCronError, croniter, "* ? * * *")
        self.assertRaises(CroniterBadCronError, croniter, "* * ?,* * *")

    def test_year(self):
        itr1 = croniter("0 0 11 * * 0 2060", datetime(2050, 1, 1))
        n1 = itr1.get_next(datetime)
        self.assertEqual(n1.year, 2060)
        self.assertEqual(n1.month, 1)
        self.assertEqual(n1.day, 11)
        n2 = itr1.get_next(datetime)
        self.assertEqual(n2.year, 2060)
        self.assertEqual(n2.month, 2)
        self.assertEqual(n2.day, 11)

        itr2 = croniter("0 0 11 * * 0 2050-2060", datetime(2055, 1, 30))
        n3 = itr2.get_next(datetime)
        self.assertEqual(n3.year, 2055)
        self.assertEqual(n3.month, 2)
        self.assertEqual(n3.day, 11)

        itr3 = croniter("0 0 29 2 * 0 2025,2021-2023,2028", datetime(2020, 1, 1))
        n4 = itr3.get_next(datetime)
        self.assertEqual(n4.year, 2028)
        self.assertEqual(n4.month, 2)
        self.assertEqual(n4.day, 29)

        itr4 = croniter("0 0 29 2 * 0 2025,*", datetime(2020, 1, 1))
        n5 = itr4.get_next(datetime)
        self.assertEqual(n5.year, 2020)
        self.assertEqual(n5.month, 2)
        self.assertEqual(n5.day, 29)

        itr5 = croniter("0 0 29 2 * 0 2022/3", datetime(2020, 1, 1))
        n6 = itr5.get_next(datetime)
        self.assertEqual(n6.year, 2028)
        self.assertEqual(n6.month, 2)
        self.assertEqual(n6.day, 29)

        itr6 = croniter("0 0 29 2 * 0 2023-2035/3", datetime(2020, 1, 1))
        n7 = itr6.get_next(datetime)
        self.assertEqual(n7.year, 2032)
        self.assertEqual(n7.month, 2)
        self.assertEqual(n7.day, 29)

    def test_year_with_other_field(self):
        itr1 = croniter("0 0 31 11-12 * 0 2023", datetime(2000, 1, 30))
        n1 = itr1.get_next(datetime)
        self.assertEqual(n1.year, 2023)
        self.assertEqual(n1.month, 12)
        self.assertEqual(n1.day, 31)

        itr2 = croniter("0 0 31 1-2 * 0 2023-2025", datetime(2024, 12, 30))
        n2 = itr2.get_next(datetime)
        self.assertEqual(n2.year, 2025)
        self.assertEqual(n2.month, 1)
        self.assertEqual(n2.day, 31)

        itr3 = croniter("0 0 1 1 1 0 2020-2030", datetime(2000, 1, 1), day_or=False)
        n3 = itr3.get_next(datetime)
        self.assertEqual(n3.year, 2024)
        self.assertEqual(n3.month, 1)
        self.assertEqual(n3.day, 1)

    def test_year_get_prev(self):
        itr1 = croniter("0 0 11 * * 0 2000", datetime(2010, 1, 1))
        p1 = itr1.get_prev(datetime)
        self.assertEqual(p1.year, 2000)
        self.assertEqual(p1.month, 12)
        self.assertEqual(p1.day, 11)

        itr2 = croniter("0 0 11 * * 0 2000", datetime(2010, 1, 1))
        p2 = itr2.get_prev(datetime)
        self.assertEqual(p2.year, 2000)
        self.assertEqual(p2.month, 12)
        self.assertEqual(p2.day, 11)

        itr2 = croniter("0 0 29 2 * 0 2010-2030", datetime(2020, 1, 1))
        p2 = itr2.get_prev(datetime)
        self.assertEqual(p2.year, 2016)
        self.assertEqual(p2.month, 2)
        self.assertEqual(p2.day, 29)

    def test_year_match(self):
        self.assertTrue(croniter.match("* * * * * * 2024", datetime(2024, 1, 1)))
        self.assertTrue(
            croniter.match(
                "59 58 23 31 12 * 2024",
                datetime(2024, 12, 31, 23, 58, 59),
                second_at_beginning=True,
            )
        )
        self.assertFalse(croniter.match("* * * * * * 2024-2026", datetime(2027, 1, 1)))
        self.assertFalse(croniter.match("* * * * * * 2024/2", datetime(2025, 1, 1)))

    def test_year_bad_date_error(self):
        with self.assertRaises(CroniterBadDateError):
            itr = croniter("* * * * * * 2020", datetime(2030, 1, 1))
            itr.get_next()
        with self.assertRaises(CroniterBadDateError):
            itr = croniter("* * * * * * 2020", datetime(2000, 1, 1))
            itr.get_prev()
        with self.assertRaises(CroniterBadDateError):
            itr = croniter("* * 29 2 * * 2021-2023", datetime(2000, 1, 1))
            itr.get_next()

    def test_year_with_second_at_beginning(self):
        base = datetime(2050, 1, 1)
        itr = croniter("59 58 23 31 12 * 2070", base, second_at_beginning=True)
        n = itr.get_next(datetime)
        self.assertEqual(n.year, 2070)
        self.assertEqual(n.month, 12)
        self.assertEqual(n.day, 31)
        self.assertEqual(n.hour, 23)
        self.assertEqual(n.minute, 58)
        self.assertEqual(n.second, 59)

    def test_invalid_year(self):
        self.assertRaises(CroniterBadCronError, croniter, "0 0 1 * * 0 1000")
        self.assertRaises(CroniterBadCronError, croniter, "0 0 1 * * 0 99999")
        self.assertRaises(CroniterBadCronError, croniter, "0 0 1 * * 0 2070#3")

    def test_issue_47(self):
        base = datetime(2021, 3, 30, 4, 0)
        itr = croniter("0 6 30 3 *", base)
        prev1 = itr.get_prev(datetime)
        self.assertEqual(prev1.year, base.year - 1)
        self.assertEqual(prev1.month, 3)
        self.assertEqual(prev1.day, 30)
        self.assertEqual(prev1.hour, 6)
        self.assertEqual(prev1.minute, 0)

    maxDiff = None

    def test_issue_142_dow(self):
        ret = []
        for i in range(1, 31):
            ret.append(
                (i, croniter("35 * 1-l/8 * *", datetime(2020, 1, i), ret_type=datetime).get_next())
            )
            i += 1
        self.assertEqual(
            ret,
            [
                (1, datetime(2020, 1, 1, 0, 35)),
                (2, datetime(2020, 1, 9, 0, 35)),
                (3, datetime(2020, 1, 9, 0, 35)),
                (4, datetime(2020, 1, 9, 0, 35)),
                (5, datetime(2020, 1, 9, 0, 35)),
                (6, datetime(2020, 1, 9, 0, 35)),
                (7, datetime(2020, 1, 9, 0, 35)),
                (8, datetime(2020, 1, 9, 0, 35)),
                (9, datetime(2020, 1, 9, 0, 35)),
                (10, datetime(2020, 1, 17, 0, 35)),
                (11, datetime(2020, 1, 17, 0, 35)),
                (12, datetime(2020, 1, 17, 0, 35)),
                (13, datetime(2020, 1, 17, 0, 35)),
                (14, datetime(2020, 1, 17, 0, 35)),
                (15, datetime(2020, 1, 17, 0, 35)),
                (16, datetime(2020, 1, 17, 0, 35)),
                (17, datetime(2020, 1, 17, 0, 35)),
                (18, datetime(2020, 1, 25, 0, 35)),
                (19, datetime(2020, 1, 25, 0, 35)),
                (20, datetime(2020, 1, 25, 0, 35)),
                (21, datetime(2020, 1, 25, 0, 35)),
                (22, datetime(2020, 1, 25, 0, 35)),
                (23, datetime(2020, 1, 25, 0, 35)),
                (24, datetime(2020, 1, 25, 0, 35)),
                (25, datetime(2020, 1, 25, 0, 35)),
                (26, datetime(2020, 2, 1, 0, 35)),
                (27, datetime(2020, 2, 1, 0, 35)),
                (28, datetime(2020, 2, 1, 0, 35)),
                (29, datetime(2020, 2, 1, 0, 35)),
                (30, datetime(2020, 2, 1, 0, 35)),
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

    def test_max_years_between_matches_validation(self):
        # An int >= 1, or None. bool is not an int here. 0, negatives, floats,
        # and strings used to be coerced (0 and negatives became 1, floats
        # were truncated, numeric strings went through int()).
        start = datetime(2020, 9, 24)
        for bad in (True, False, 2.9, "5", "abc"):
            with self.assertRaises(TypeError) as ctx:
                croniter("0 0 * * *", start, max_years_between_matches=bad)
            self.assertIn("int >= 1", str(ctx.exception))
        for bad in (0, -3):
            with self.assertRaises(ValueError) as ctx:
                croniter("0 0 * * *", start, max_years_between_matches=bad)
            self.assertIn("int >= 1", str(ctx.exception))
        it = croniter("0 0 * * *", start, max_years_between_matches=1)
        self.assertEqual(it._max_years_between_matches, 1)

    def test_explicit_year_forward(self):
        start = datetime(2020, 9, 24)
        cron = "0 13 8 1,4,7,10 wed"

        # Expect exception because no explicit range was provided.  Therefore, the
        # caller should be made aware that an implicit limit was hit.
        ccron = croniter(cron, start, day_or=False)
        ccron._max_years_between_matches = 1
        iterable = ccron.all_next()
        with self.assertRaises(CroniterBadDateError):
            next(iterable)

        iterable = croniter(cron, start, day_or=False, max_years_between_matches=5).all_next(
            datetime
        )
        n = next(iterable)
        self.assertEqual(n, datetime(2025, 1, 8, 13))

        # If the explicitly given lookahead isn't enough to reach the next date, that's fine.
        # The caller specified the maximum gap, so no just stop iteration
        iterable = croniter(cron, start, day_or=False, max_years_between_matches=2).all_next(
            datetime
        )
        with self.assertRaises(StopIteration):
            next(iterable)

    def test_issue151(self):
        """."""
        self.assertTrue(croniter.match("* * * * *", datetime(2019, 1, 14, 11, 0, 59, 999999)))

    def test_overflow(self):
        """."""
        self.assertRaises(CroniterBadCronError, croniter, "0-10000000 * * * *", datetime.now())

    def test_issue156(self):
        """."""
        dt = croniter("* * * * *,0", datetime(2019, 1, 14, 11, 0, 59, 999999)).get_next()
        self.assertEqual(1547463660.0, dt)
        self.assertRaises(CroniterBadCronError, croniter, "* * * * *,b")
        dt = croniter("0 0 * * *,sat#3", datetime(2019, 1, 14, 11, 0, 59, 999999)).get_next()
        self.assertEqual(1547856000.0, dt)

    def test_confirm_sort(self):
        m, h, d, mon, dow, s = range(6)
        self.assertListEqual(croniter("0 8,22,10,23 1 1 0").expanded[h], [8, 10, 22, 23])
        self.assertListEqual(croniter("0 0 25-L 1 0").expanded[d], [25, 26, 27, 28, 29, 30, 31])
        self.assertListEqual(croniter("1 1 7,14,21,L * *").expanded[d], [7, 14, 21, "l"])
        self.assertListEqual(croniter("0 0 * * *,sat#3").expanded[dow], ["*", 6])

    def test_issue_k6(self):
        self.assertRaises(CroniterBadCronError, croniter, "0 0 0 0 0")
        self.assertRaises(CroniterBadCronError, croniter, "0 0 0 1 0")

    def test_range_values_out_of_field(self):
        # A range with a bound outside the field is rejected by the bounds check,
        # before its values reach the fast path for plain numbers.
        for expr in ["0 0 0-5 * *", "0 0 * 0-3 *", "0 0 0-5 * * *"]:
            with self.assertRaises(CroniterBadCronError) as ctx:
                croniter(expr)
            self.assertEqual(str(ctx.exception), f"{expr} is out of bands")

    def test_numbers_too_long_for_int(self):
        # A decimal token longer than sys.get_int_max_str_digits() makes int()
        # raise a plain ValueError, which used to escape every entry point that
        # does not funnel through expand(): the constructor, match, match_range
        # and croniter_range. It is now the field's own rejection.
        digits = "9" * (sys.get_int_max_str_digits() + 1)
        for expr in [
            f"{digits} * * * *",
            f"* * * * {digits}",
            f"* * * * * * {digits}",
            f"*/{digits} * * * *",
            f"0-{digits} * * * *",
            f"{digits}-5 * * * *",
            f"{digits}/2 * * * *",
            f"* * {digits}w * *",
        ]:
            self.assertFalse(croniter.is_valid(expr))
            self.assertRaises(CroniterBadCronError, croniter.expand, expr)
            self.assertRaises(CroniterBadCronError, croniter, expr, datetime(2020, 1, 1))
            self.assertRaises(CroniterBadCronError, croniter.match, expr, datetime(2020, 1, 1))
            with self.assertRaises(CroniterBadCronError):
                list(croniter_range(datetime(2020, 1, 1), datetime(2020, 1, 2), expr))

    def test_numbers_too_long_for_int_message(self):
        # expand() turns an unexpected ValueError into a CroniterBadCronError
        # carrying the formatted traceback, so the leak above also put croniter's
        # own file paths and source lines in the message an application shows.
        digits = "9" * (sys.get_int_max_str_digits() + 1)
        with self.assertRaises(CroniterBadCronError) as ctx:
            croniter.expand(f"{digits} * * * *")
        self.assertNotIn("Traceback", str(ctx.exception))

    def test_unexpected_value_error_message_has_no_traceback(self):
        # A plain ValueError from a parsing step croniter does not guard is
        # reported as a bad expression with the underlying message only; the
        # traceback stays on __cause__, out of the message an application shows.
        with mock.patch.object(croniter, "_expand", side_effect=ValueError("boom")):
            with self.assertRaises(CroniterBadCronError) as ctx:
                croniter.expand("* * * * *")
        self.assertEqual(str(ctx.exception), "[* * * * *] is not acceptable: boom")
        self.assertNotIn("Traceback", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, ValueError)

    def test_issue280(self):
        # day-of-month 0 must be rejected in the seconds and years forms too,
        # not silently rewritten to 1 like the 5-field form was before #9
        self.assertRaises(CroniterBadCronError, croniter, "0 0 0 * * *", datetime(2024, 3, 10))
        self.assertRaises(
            CroniterBadCronError,
            croniter,
            "0 0 0 0 * *",
            datetime(2024, 3, 10),
            second_at_beginning=True,
        )
        self.assertRaises(CroniterBadCronError, croniter, "0 0 0 0 * * *", datetime(2024, 3, 10))
        self.assertFalse(croniter.is_valid("0 0 0 * * *"))

    def test_range_low_bound_below_field_minimum(self):
        # An equal range is widened to the whole field and a reversed range skips
        # its high end, so a bound below the field minimum used to slip through:
        # "0-0" as a month ran every month instead of being rejected like "0".
        for expr in (
            "0 0 * 0-0 *",
            "0 0 * 0-0/2 *",
            "0 0 * 6-0 *",
            "0 0 0-0 * *",
            "0 0 5-0 * *",
            "0 0 0-0 * * 0",
            "0 0 1 1 * 0 1960-1960",
            "0 0 1 1 * 0 2000-1960",
        ):
            self.assertFalse(croniter.is_valid(expr), expr)
            self.assertRaises(CroniterBadCronError, croniter, expr)
        # bounds inside the field keep working, including day-of-week 7 and L
        for expr in (
            "* * * * 5-7",
            "* * * * 7-1",
            "* * 5-L * *",
            "* * * apr-jan *",
            "* * * jan-jan *",
        ):
            self.assertTrue(croniter.is_valid(expr), expr)

    def test_issue_k11(self):
        now = datetime(2019, 1, 14, 11, 0, 59, tzinfo=zoneinfo.ZoneInfo("America/New_York"))
        nextnow = croniter("* * * * * ").next(datetime, start_time=now)
        nextnow2 = croniter("* * * * * ", now).next(datetime)
        for nt in nextnow, nextnow2:
            self.assertEqual(nt.tzinfo.key, "America/New_York")
            self.assertEqual(int(croniter._datetime_to_timestamp(nt)), 1547481660)

    def test_issue_k12(self):
        tz = zoneinfo.ZoneInfo("Europe/Athens")
        base = datetime(2010, 1, 23, 12, 18, tzinfo=tz)
        itr = croniter("* * * * *")
        itr.set_current(start_time=base)
        n1 = itr.get_next()  # 19

        self.assertEqual(n1, datetime_to_timestamp(base) + 60)

    def test_issue_k34(self):
        # invalid cron, but should throw appropriate exception
        self.assertRaises(CroniterBadCronError, croniter, "4 0 L/2 2 0")

    def test_issue_k33(self):
        y = 2018
        # At 11:30 PM, between day 1 and 7 of the month, Monday through Friday, only in January
        ret = []
        for i in range(10):
            cron = croniter("30 23 1-7 JAN MON-FRI#1", datetime(y + i, 1, 1), ret_type=datetime)
            for j in range(7):
                d = cron.get_next()
                if d.year == y + i:
                    ret.append(d)
        rets = [
            datetime(2018, 1, 1, 23, 30),
            datetime(2018, 1, 2, 23, 30),
            datetime(2018, 1, 3, 23, 30),
            datetime(2018, 1, 4, 23, 30),
            datetime(2018, 1, 5, 23, 30),
            datetime(2019, 1, 1, 23, 30),
            datetime(2019, 1, 2, 23, 30),
            datetime(2019, 1, 3, 23, 30),
            datetime(2019, 1, 4, 23, 30),
            datetime(2019, 1, 7, 23, 30),
            datetime(2020, 1, 1, 23, 30),
            datetime(2020, 1, 2, 23, 30),
            datetime(2020, 1, 3, 23, 30),
            datetime(2020, 1, 6, 23, 30),
            datetime(2020, 1, 7, 23, 30),
            datetime(2021, 1, 1, 23, 30),
            datetime(2021, 1, 4, 23, 30),
            datetime(2021, 1, 5, 23, 30),
            datetime(2021, 1, 6, 23, 30),
            datetime(2021, 1, 7, 23, 30),
            datetime(2022, 1, 3, 23, 30),
            datetime(2022, 1, 4, 23, 30),
            datetime(2022, 1, 5, 23, 30),
            datetime(2022, 1, 6, 23, 30),
            datetime(2022, 1, 7, 23, 30),
            datetime(2023, 1, 2, 23, 30),
            datetime(2023, 1, 3, 23, 30),
            datetime(2023, 1, 4, 23, 30),
            datetime(2023, 1, 5, 23, 30),
            datetime(2023, 1, 6, 23, 30),
            datetime(2024, 1, 1, 23, 30),
            datetime(2024, 1, 2, 23, 30),
            datetime(2024, 1, 3, 23, 30),
            datetime(2024, 1, 4, 23, 30),
            datetime(2024, 1, 5, 23, 30),
            datetime(2025, 1, 1, 23, 30),
            datetime(2025, 1, 2, 23, 30),
            datetime(2025, 1, 3, 23, 30),
            datetime(2025, 1, 6, 23, 30),
            datetime(2025, 1, 7, 23, 30),
            datetime(2026, 1, 1, 23, 30),
            datetime(2026, 1, 2, 23, 30),
            datetime(2026, 1, 5, 23, 30),
            datetime(2026, 1, 6, 23, 30),
            datetime(2026, 1, 7, 23, 30),
            datetime(2027, 1, 1, 23, 30),
            datetime(2027, 1, 4, 23, 30),
            datetime(2027, 1, 5, 23, 30),
            datetime(2027, 1, 6, 23, 30),
            datetime(2027, 1, 7, 23, 30),
        ]
        self.assertEqual(ret, rets)
        croniter.expand("30 6 1-7 MAY MON#1")

    def test_bug_62_leap(self):
        ret = croniter("15 22 29 2 *", datetime(2024, 2, 29)).get_prev(datetime)
        self.assertEqual(ret, datetime(2020, 2, 29, 22, 15))

    def test_get_prev_leap_year_feb29(self):
        """get_prev should not skip Feb 29 on leap years (issue #203)."""
        expr = "0 0 29 * *"
        for start in [datetime(2024, 3, 2), datetime(2024, 3, 15), datetime(2024, 3, 28)]:
            ret = croniter(expr, start).get_prev(datetime)
            self.assertEqual(ret, datetime(2024, 2, 29))
        # Also verify from January crosses year boundary correctly
        ret = croniter(expr, datetime(2024, 1, 15)).get_prev(datetime)
        self.assertEqual(ret, datetime(2023, 12, 29))

    def test_expand_from_start_time_minute(self):
        seven_seconds_interval_pattern = "*/7 * * * *"
        ret1 = croniter(
            seven_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 11),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 7, 11, 10, 18))

        ret2 = croniter(
            seven_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 12),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret2, datetime(2024, 7, 11, 10, 19))

        ret3 = croniter(
            seven_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 11),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret3, datetime(2024, 7, 11, 10, 4))

        ret4 = croniter(
            seven_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 12),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret4, datetime(2024, 7, 11, 10, 5))

    def test_expand_from_start_time_hour(self):
        seven_hours_interval_pattern = "0 */7 * * *"
        ret1 = croniter(
            seven_hours_interval_pattern,
            start_time=datetime(2024, 7, 11, 15, 0),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 7, 11, 22, 0))

        ret2 = croniter(
            seven_hours_interval_pattern,
            start_time=datetime(2024, 7, 11, 16, 0),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret2, datetime(2024, 7, 11, 23, 0))

        ret3 = croniter(
            seven_hours_interval_pattern,
            start_time=datetime(2024, 7, 11, 15, 0),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret3, datetime(2024, 7, 11, 8, 0))

        ret4 = croniter(
            seven_hours_interval_pattern,
            start_time=datetime(2024, 7, 11, 16, 0),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret4, datetime(2024, 7, 11, 9, 0))

    def test_expand_from_start_time_date(self):
        five_days_interval_pattern = "0 0 */5 * *"
        ret1 = croniter(
            five_days_interval_pattern,
            start_time=datetime(2024, 7, 12),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 7, 17))

        ret2 = croniter(
            five_days_interval_pattern,
            start_time=datetime(2024, 7, 13),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret2, datetime(2024, 7, 18))

        ret3 = croniter(
            five_days_interval_pattern,
            start_time=datetime(2024, 7, 12),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret3, datetime(2024, 7, 7))

        ret4 = croniter(
            five_days_interval_pattern,
            start_time=datetime(2024, 7, 13),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret4, datetime(2024, 7, 8))

    def test_expand_from_start_time_month(self):
        three_monts_interval_pattern = "0 0 1 */3 *"
        ret1 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 7, 1),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 10, 1))

        ret2 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 8, 1),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret2, datetime(2024, 11, 1))

        ret3 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 7, 1),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret3, datetime(2024, 4, 1))

        ret4 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 8, 1),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret4, datetime(2024, 5, 1))

    def test_expand_from_start_time_month_divisible(self):
        # A start month that is a multiple of the step (here 6 % 3 == 0) must
        # still expand to a valid 1-12 month, not month 0.
        three_monts_interval_pattern = "0 0 1 */3 *"
        ret1 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 6, 1),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 9, 1))

        ret2 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 6, 1),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret2, datetime(2024, 3, 1))

    def test_expand_from_start_time_day_of_week(self):
        three_monts_interval_pattern = "0 0 * * */2"
        ret1 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 7, 10),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 7, 12))

        ret2 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 7, 11),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret2, datetime(2024, 7, 13))

        ret3 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 7, 10),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret3, datetime(2024, 7, 8))

        ret4 = croniter(
            three_monts_interval_pattern,
            start_time=datetime(2024, 7, 11),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret4, datetime(2024, 7, 9))

    def test_expand_from_start_time_day_of_week_sunday(self):
        # A Sunday start (cron day-of-week 0) must keep Sunday in a */step
        # schedule.  Sunday is isoweekday 7, so it has to wrap to 0 before the
        # step modulo, otherwise the phase is computed from 7 and Sunday drops
        # out of the expansion.
        every_other_dow = "0 0 * * */2"
        ret1 = croniter(
            every_other_dow,
            start_time=datetime(2024, 7, 14),  # Sunday
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 7, 16))

        ret2 = croniter(
            every_other_dow,
            start_time=datetime(2024, 7, 14),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret2, datetime(2024, 7, 13))

        # The phased schedule still fires on Sundays.
        itr = croniter(
            every_other_dow,
            start_time=datetime(2024, 7, 14),
            expand_from_start_time=True,
        )
        fires = [itr.get_next(datetime) for _ in range(4)]
        self.assertIn(datetime(2024, 7, 21), fires)

    def test_expand_from_start_time_uses_the_start_times_own_timezone(self):
        """The phase comes from the start time's wall clock, not from its UTC form.

        _get_low_from_current_date_number read the timestamp back in UTC, so a
        timezone-aware start_time phased on the UTC hour, day and month rather than
        on the local ones the caller wrote.
        """
        auckland = zoneinfo.ZoneInfo("Pacific/Auckland")
        local = datetime(2025, 1, 1, 5, 0, tzinfo=auckland)
        # The same instant is a different hour, day, month and year in UTC.
        utc_view = local.astimezone(zoneinfo.ZoneInfo("UTC"))
        self.assertEqual((utc_view.hour, utc_view.day, utc_view.month), (16, 31, 12))

        def efst(expr, field, start):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        # Local hour 5 gives phase 0; the UTC hour 16 would have given phase 1.
        self.assertEqual(efst("0 */5 * * *", 1, local), [0, 5, 10, 15, 20])
        # Local month 1 gives phase 1; the UTC month 12 would have given phase 2.
        self.assertEqual(efst("0 0 1 */5 *", 3, local), [1, 6, 11])

    def test_expand_from_start_time_naive_start_is_unaffected_by_timezone_handling(self):
        """A naive start_time is converted as if it were UTC, so it round-trips."""

        def efst(expr, field, start):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        naive = datetime(2024, 7, 11, 10, 7)
        self.assertEqual(efst("*/15 * * * *", 0, naive), [7, 22, 37, 52])
        self.assertEqual(efst("0 */5 * * *", 1, naive), [0, 5, 10, 15, 20])
        self.assertEqual(efst("0 0 */5 * *", 2, naive), [1, 6, 11, 16, 21, 26, 31])
        # An explicitly-UTC start time must agree with the naive one.
        aware = naive.replace(tzinfo=zoneinfo.ZoneInfo("UTC"))
        for expr, field in (("*/15 * * * *", 0), ("0 */5 * * *", 1), ("0 0 */5 * *", 2)):
            self.assertEqual(efst(expr, field, aware), efst(expr, field, naive))

    def test_expand_from_start_time_timezone_invariants(self):
        """Property sweep: the phase must always match the local wall clock.

        Across zones on both sides of UTC, and instants that straddle a date
        boundary, every re-based field must take its phase from the field value the
        caller would read off the start time, never from its UTC form.
        """
        zones = [
            "UTC",
            "Europe/Warsaw",
            "America/New_York",
            "Pacific/Auckland",
            "Asia/Kolkata",
            "Pacific/Kiritimati",
        ]
        instants = [
            datetime(2025, 1, 1, 5, 0),
            datetime(2024, 7, 11, 10, 7),
            datetime(2024, 12, 31, 23, 30),
        ]
        cases = [
            ("0 */5 * * *", 1, "hour"),
            ("0 0 */5 * *", 2, "day"),
            ("0 0 1 */5 *", 3, "month"),
        ]
        for zone in zones:
            for instant in instants:
                start = instant.replace(tzinfo=zoneinfo.ZoneInfo(zone))
                for expr, field, attribute in cases:
                    with self.subTest(zone=zone, instant=instant, expr=expr):
                        got = croniter(
                            expr, start_time=start, expand_from_start_time=True
                        ).expanded[field]
                        local = getattr(start, attribute)
                        lo = croniter.RANGES[field][0]
                        self.assertIn(((local - lo) % 5) + lo, got)

    def test_expand_from_start_time_second(self):
        fifteen_seconds_interval_pattern = "* * * * * */15"
        ret1 = croniter(
            fifteen_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 7, 23),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2024, 7, 11, 10, 7, 38))

        ret2 = croniter(
            fifteen_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 7, 24),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret2, datetime(2024, 7, 11, 10, 7, 39))

        ret3 = croniter(
            fifteen_seconds_interval_pattern,
            start_time=datetime(2024, 7, 11, 10, 7, 23),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret3, datetime(2024, 7, 11, 10, 7, 8))

        # Seconds take their phase from the start time's second, exactly as minutes
        # take theirs from its minute.
        self.assertEqual(
            croniter(
                fifteen_seconds_interval_pattern,
                start_time=datetime(2024, 7, 11, 10, 7, 23),
                expand_from_start_time=True,
            ).expanded[5],
            [8, 23, 38, 53],
        )

    def test_expand_from_start_time_year(self):
        every_25_years_pattern = "0 0 1 1 * 0 */25"
        ret1 = croniter(
            every_25_years_pattern,
            start_time=datetime(2024, 7, 11),
            expand_from_start_time=True,
        ).get_next(datetime)
        self.assertEqual(ret1, datetime(2049, 1, 1))

        ret2 = croniter(
            every_25_years_pattern,
            start_time=datetime(2024, 7, 11),
            expand_from_start_time=True,
        ).get_prev(datetime)
        self.assertEqual(ret2, datetime(2024, 1, 1))

        # The year field does not start at zero, so its phase is taken from the field
        # minimum, as day-of-month and month already do.
        self.assertEqual(
            croniter(
                every_25_years_pattern,
                start_time=datetime(2024, 7, 11),
                expand_from_start_time=True,
            ).expanded[6],
            [1974, 1999, 2024, 2049, 2074, 2099],
        )

    def test_expand_from_start_time_second_and_year_no_longer_raise(self):
        """Both fields used to raise a bare ValueError, outside CroniterError.

        _get_low_from_current_date_number only handled field indices 0-4, so any
        range or step in the seconds or years field aborted with a ValueError that
        code catching CroniterError never saw.
        """
        start = datetime(2024, 7, 11, 10, 7, 23)
        for expr in ("* * * * * */15", "* * * * * 10-20", "0 0 1 1 * 0 */25"):
            with self.subTest(expr=expr):
                croniter(expr, start_time=start, expand_from_start_time=True).get_next(datetime)

    def test_expand_from_start_time_seconds_and_years_invariants(self):
        """Property sweep: no step in these fields may raise or leave its range.

        Every one of these raised the bare ValueError before, whatever the step.
        """
        start = datetime(2024, 7, 11, 10, 7, 23)
        for step in (1, 2, 3, 7, 15, 60, 131):
            for expr, field, lo, hi in (
                (f"* * * * * */{step}", 5, 0, 59),
                (f"0 0 1 1 * 0 */{step}", 6, 1970, 2099),
            ):
                with self.subTest(expr=expr):
                    got = croniter(expr, start_time=start, expand_from_start_time=True).expanded[
                        field
                    ]
                    self.assertTrue(got, "expanded to nothing")
                    if got == ["*"]:
                        # A step of 1 covers the field, which croniter folds to "*".
                        self.assertEqual(step, 1)
                        continue
                    for value in got:
                        self.assertTrue(lo <= value <= hi, f"{value} outside [{lo}, {hi}]")

    def test_expand_from_start_time_seconds_phase_matches_minutes(self):
        """Seconds must re-base by the same rule minutes already use."""
        for second in range(0, 60, 7):
            with self.subTest(second=second):
                start = datetime(2024, 7, 11, 10, 7, second)
                seconds = croniter(
                    "* * * * * */15", start_time=start, expand_from_start_time=True
                ).expanded[5]
                minutes = croniter(
                    "*/15 * * * *",
                    start_time=start.replace(minute=second),
                    expand_from_start_time=True,
                ).expanded[0]
                self.assertEqual(seconds, minutes)

    def test_expand_from_start_time_issue_252(self):
        """The three cases reported in #252, each staying inside its own range.

        "20-40/5" started 18 minutes early and stopped 3 minutes short, and the
        narrow window "0-1/2" widened to every other minute of the whole field.
        """
        start = datetime(2024, 7, 11, 10, 7)

        def efst(expr):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[0]

        self.assertEqual(efst("10-50/15 * * * *"), [22, 37])
        self.assertEqual(efst("20-40/5 * * * *"), [22, 27, 32, 37])
        self.assertEqual(efst("0-1/2 * * * *"), [1])
        # The default expansion of each is unchanged, as #252 notes it should be.
        self.assertEqual(croniter("10-50/15 * * * *", start).expanded[0], [10, 25, 40])
        self.assertEqual(croniter("20-40/5 * * * *", start).expanded[0], [20, 25, 30, 35, 40])
        self.assertEqual(croniter("0-1/2 * * * *", start).expanded[0], [0])

    def test_expand_from_start_time_respects_declared_bounds(self):
        """Re-basing supplies the phase of a cycle, never a bound outside the range.

        expand_from_start_time overwrote the lower bound of every range, so an
        explicitly written range fired below its own start: "* 8-17 * * *" expanded
        to hours 0-17, and "10-50/15" to minutes 7,22,37 from a start at minute 7.
        """
        start = datetime(2024, 7, 11, 10, 7)

        def efst(expr, field):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        m, h, dow = 0, 1, 4
        # A plain range keeps both of its bounds.
        self.assertEqual(efst("10-20 * * * *", m), list(range(10, 21)))
        self.assertEqual(efst("* 8-17 * * *", h), list(range(8, 18)))
        self.assertEqual(efst("* * * * 1-5", dow), [1, 2, 3, 4, 5])
        # A stepped range keeps its phase, advanced into the range.
        self.assertEqual(efst("10-50/15 * * * *", m), [22, 37])
        self.assertEqual(
            croniter("10-50/15 * * * *", start_time=start, expand_from_start_time=True).get_next(
                datetime
            ),
            datetime(2024, 7, 11, 10, 22),
        )
        # A wildcard is unaffected: its lower bound is the field minimum already.
        self.assertEqual(efst("*/15 * * * *", m), [7, 22, 37, 52])
        self.assertEqual(efst("5/15 * * * *", m), [7, 22, 37, 52])
        # A start above the phase advances to the next value of the same phase.
        self.assertEqual(efst("45/15 * * * *", m), [52])
        # When no value of the phase fits, the expression is honoured as written
        # rather than losing its only fire.
        self.assertEqual(efst("50-51/15 * * * *", m), [50])
        self.assertEqual(efst("59/15 * * * *", m), [59])
        # A re-phased range can hold fewer periods than the default phase does: only
        # one multiple of 7 in this phase falls inside 10-20. Inherent to re-phasing a
        # step inside a bounded window, not a value being dropped -- pinned so the
        # difference from the default expansion stays deliberate.
        self.assertEqual(croniter("10-20/7 * * * *", start_time=start).expanded[m], [10, 17])
        self.assertEqual(efst("10-20/7 * * * *", m), [14])

    def test_expand_from_start_time_respects_declared_bounds_in_seconds_and_years(self):
        """The optional fields advance the phase like the five that always could.

        #254 is what made the seconds and years fields reachable here at all -- they
        raised ValueError before it -- and the years field is where the correction is
        largest: "2020-2040/3" used to expand from 1970, eighteen years below its own
        lower bound.
        """
        seconds, years = 5, 6

        def efst(expr, start, field):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        start = datetime(2024, 7, 11, 10, 7, 23)
        # Phase 23 % 15 = 8, below the declared start, so it advances to 23.
        self.assertEqual(efst("* * * * * 10-50/15", start, seconds), [23, 38])
        self.assertEqual(croniter("* * * * * 10-50/15", start).expanded[seconds], [10, 25, 40])
        self.assertEqual(efst("* * * * * 20-40/5", start, seconds), [23, 28, 33, 38])
        # A second below the range keeps the expression as written rather than firing
        # early, exactly as in the five mandatory fields.
        self.assertEqual(efst("* * * * * 50-51/15", start, seconds), [50])

        start = datetime(2024, 7, 11)
        # The years phase is taken from the field minimum, so it starts at 1970 and is
        # advanced up into the range: 1970 + ceil((2020 - 1970) / 3) * 3 = 2021.
        self.assertEqual(
            efst("0 0 1 1 * 0 2020-2040/3", start, years),
            [2021, 2024, 2027, 2030, 2033, 2036, 2039],
        )
        self.assertEqual(
            croniter("0 0 1 1 * 0 2020-2040/3", start).expanded[years],
            [2020, 2023, 2026, 2029, 2032, 2035, 2038],
        )
        self.assertEqual(efst("0 0 1 1 * 0 2025-2026/5", start, years), [2025])
        self.assertEqual(efst("0 0 1 1 * 0 2020-2040", start, years), list(range(2020, 2041)))

    def test_expand_from_start_time_does_not_change_a_range_into_another_kind(self):
        """Re-basing must not collide or unwrap the bounds it re-bases.

        Landing the lower bound on the upper one made an ordinary range read as
        "Jan-Jan" -- the whole cycle -- and re-basing a wrapping range unwrapped it,
        so "6-0" (Sat-Sun) became every day of the week.
        """
        start = datetime(2024, 7, 11, 10, 7)

        def efst(expr, field):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        m, dom, mon, dow = 0, 2, 3, 4
        # An explicitly written equal range still means the whole cycle. A step
        # written on it is a cycle like any other, so it takes its phase from the
        # start time -- the same expansion as the wildcard spelling of the schedule.
        self.assertEqual(efst("5-5 * * * *", m), ["*"])
        self.assertEqual(efst("59-59/15 * * * *", m), [7, 22, 37, 52])
        self.assertEqual(efst("59-59/15 * * * *", m), efst("*/15 * * * *", m))
        self.assertEqual(croniter("59-59/15 * * * *", start).expanded[m], [0, 15, 30, 45])
        self.assertEqual(efst("* * * 12-12 *", mon), ["*"])
        # The month field, where README documents "1-1/3" as Jan/Apr/Jul/Oct.
        self.assertEqual(
            croniter(
                "0 0 1 1-1/3 *", start_time=datetime(2024, 2, 15), expand_from_start_time=True
            ).expanded[mon],
            [2, 5, 8, 11],
        )
        self.assertEqual(
            croniter("0 0 1 1-1/3 *", datetime(2024, 2, 15)).expanded[mon], [1, 4, 7, 10]
        )
        # A range whose phase lands on its own upper bound is not an equal range.
        self.assertEqual(efst("* * 10-11/2 * *", dom), [11])
        self.assertEqual(
            croniter(
                "0 0 1 */15 *", start_time=datetime(2031, 12, 31), expand_from_start_time=True
            ).expanded[mon],
            [12],
        )
        # A wrapping range stays wrapped.
        self.assertEqual(efst("* * * * 6-0", dow), [0, 6])

    def test_expand_from_start_time_at_the_unix_epoch(self):
        """A start time of exactly the epoch re-bases like any other.

        The start time reaches the expansion as a timestamp, which is 0.0 here, and
        the truthiness test that gated re-basing skipped that one instant: the same
        expression one second later re-based, and this one did not.
        """
        epoch = datetime(1970, 1, 1)
        dow = 4

        def efst(expr, start, field):
            return croniter(expr, start_time=start, expand_from_start_time=True).expanded[field]

        # The epoch is a Thursday, so the day-of-week phase is 4 % step.
        self.assertEqual(efst("0 0 * * 2-6/3", epoch, dow), [4])
        self.assertEqual(efst("0 0 * * 2-6/3", epoch + timedelta(seconds=1), dow), [4])
        self.assertEqual(croniter("0 0 * * 2-6/3", epoch).expanded[dow], [2, 5])
        self.assertEqual(efst("0 0 * * */3", epoch, dow), [1, 4])

    def test_expand_from_start_time_with_hashed_divisor(self):
        """A hashed or random divisor takes its phase from the start time.

        The hash offset of ``H/15`` is a phase, not a bound. Emitting it as
        ``{offset}-59/15`` made re-basing read it as a declared lower bound, so with
        ``hash_id="xyz"`` (offset 6) from a start at minute 2 the expansion lost minute
        2 and fired three times an hour instead of four.
        """
        start = datetime(2024, 1, 1, 10, 2)

        def efst(expr, field, **kw):
            return croniter(expr, start_time=start, expand_from_start_time=True, **kw).expanded[
                field
            ]

        # Without the flag the hash supplies the phase, exactly as before.
        self.assertEqual(
            croniter("H/15 * * * *", start, hash_id="xyz").expanded[0], [6, 21, 36, 51]
        )
        # With it, H/15 and R/15 behave like */15 -- the start time supplies the phase.
        self.assertEqual(efst("*/15 * * * *", 0), [2, 17, 32, 47])
        self.assertEqual(efst("H/15 * * * *", 0, hash_id="xyz"), [2, 17, 32, 47])
        self.assertEqual(efst("R/15 * * * *", 0), [2, 17, 32, 47])
        # The same in the hour, day-of-month and month fields.
        self.assertEqual(efst("0 H/6 * * *", 1, hash_id="xyz"), efst("0 */6 * * *", 1))
        self.assertEqual(efst("0 0 H/7 * *", 2, hash_id="xyz"), efst("0 0 */7 * *", 2))
        self.assertEqual(efst("0 0 1 H/5 *", 3, hash_id="xyz"), efst("0 0 1 */5 *", 3))
        # A hashed range keeps its declared bounds, not the hashed offset.
        self.assertEqual(efst("H(10-50)/7 * * * *", 0, hash_id="xyz"), efst("10-50/7 * * * *", 0))

    def test_expand_from_start_time_never_leaves_the_declared_range(self):
        """Property sweep: a re-based expansion may never fall outside its bounds.

        This is the invariant the whole change exists to establish. Before it, 10,571
        of 13,332 swept expansions contained at least one value the expression never
        allowed.
        """
        for lo, hi in [(0, 59), (5, 50), (10, 11), (7, 8), (58, 59), (0, 1), (30, 31)]:
            for step in (1, 2, 3, 7, 15, 60):
                for minute in (0, 7, 23, 41, 59):
                    expr = f"{lo}-{hi}/{step} * * * *"
                    with self.subTest(expr=expr, minute=minute):
                        got = croniter(
                            expr,
                            start_time=datetime(2024, 7, 11, 10, minute),
                            expand_from_start_time=True,
                        ).expanded[0]
                        self.assertTrue(got, "expanded to nothing")
                        if got == ["*"]:
                            # Only a written equal range, or a range covering the whole
                            # field, may legitimately expand to everything.
                            self.assertTrue(lo == hi or (lo, hi) == (0, 59))
                            continue
                        for value in got:
                            self.assertTrue(lo <= value <= hi, f"{value} outside [{lo}, {hi}]")

    def test_expand_from_start_time_never_adds_fires(self):
        """Re-phasing may move or thin a schedule, never make it fire more often.

        It can thin one: "10-20/7" is 10,17 by default but 14 alone from a start at
        minute 7. What it must never do is produce more values than the expression
        means without the flag, which is what discarding the lower bound did.
        """
        for lo, hi in [(0, 59), (5, 50), (10, 20), (30, 31), (2, 9)]:
            for step in (2, 3, 7, 15):
                for minute in (0, 7, 23, 41):
                    expr = f"{lo}-{hi}/{step} * * * *"
                    start = datetime(2024, 7, 11, 10, minute)
                    with self.subTest(expr=expr, minute=minute):
                        plain = croniter(expr, start_time=start).expanded[0]
                        rebased = croniter(
                            expr, start_time=start, expand_from_start_time=True
                        ).expanded[0]
                        if plain == ["*"] or rebased == ["*"]:
                            continue
                        self.assertLessEqual(len(rebased), len(plain))

    def test_expand_from_start_time_fuzz(self):
        """Seeded sweep over random expressions: values stay in range, none empty.

        The optional seconds and years fields are swept alongside the five mandatory
        ones -- they re-base by the same arithmetic, and only #254 made them reachable.
        """
        rnd = random.Random(20260801)
        for _ in range(500):
            parts = []
            # Five fields always, then the optional seconds and years fields, which are
            # written after them: "{m} {h} {dom} {mon} {dow} [{sec} [{year}]]".
            for index in list(range(5)) + [5, 6][: rnd.randint(0, 2)]:
                lo, hi = croniter.RANGES[index]
                if rnd.random() < 0.5:
                    parts.append("*")
                    continue
                a, b = sorted((rnd.randint(lo, hi), rnd.randint(lo, hi)))
                step = rnd.choice([1, 2, 3, 5, 7, 15, 60])
                parts.append(
                    rnd.choice([f"{a}/{step}", f"{a}-{b}/{step}", f"{a}-{b}", f"*/{step}"])
                )
            expr = " ".join(parts)
            start = datetime(2024, 7, 11, 10, 7) + timedelta(minutes=rnd.randint(0, 500000))
            with self.subTest(expr=expr, start=start):
                try:
                    expanded = croniter(
                        expr, start_time=start, expand_from_start_time=True
                    ).expanded
                except CroniterBadCronError:
                    continue
                for index, values in enumerate(expanded):
                    self.assertTrue(values, f"field {index} expanded to nothing")
                    lo, hi = croniter.RANGES[index]
                    for value in values:
                        if value != "*":
                            self.assertTrue(lo <= value <= hi, f"field {index} value {value}")

    def test_get_next_fails_with_expand_from_start_time_true(self):
        expanded_croniter = croniter("0 0 */5 * *", expand_from_start_time=True)
        self.assertRaises(
            ValueError, expanded_croniter.get_next, datetime, start_time=datetime(2024, 7, 12)
        )

    def test_get_next_update_current(self):
        cron = croniter("* * * * * *")

        cron.set_current(datetime(2024, 7, 12), force=True)
        retn = [(cron.get_next(datetime), cron.get_current(datetime)) for a in range(3)]
        self.assertEqual(
            retn,
            [
                (datetime(2024, 7, 12, 0, 0, 1), datetime(2024, 7, 12, 0, 0, 1)),
                (datetime(2024, 7, 12, 0, 0, 2), datetime(2024, 7, 12, 0, 0, 2)),
                (datetime(2024, 7, 12, 0, 0, 3), datetime(2024, 7, 12, 0, 0, 3)),
            ],
        )

        retns = (
            cron.get_next(datetime, start_time=datetime(2024, 7, 12)),
            cron.get_current(datetime),
        )
        self.assertEqual(retn[0], retns)

        cron.set_current(datetime(2024, 7, 12), force=True)
        retp = [(cron.get_prev(datetime), cron.get_current(datetime)) for a in range(3)]
        self.assertEqual(
            retp,
            [
                (datetime(2024, 7, 11, 23, 59, 59), datetime(2024, 7, 11, 23, 59, 59)),
                (datetime(2024, 7, 11, 23, 59, 58), datetime(2024, 7, 11, 23, 59, 58)),
                (datetime(2024, 7, 11, 23, 59, 57), datetime(2024, 7, 11, 23, 59, 57)),
            ],
        )

        retps = (
            cron.get_prev(datetime, start_time=datetime(2024, 7, 12)),
            cron.get_current(datetime),
        )
        self.assertEqual(retp[0], retps)

        cron.set_current(datetime(2024, 7, 12), force=True)
        r = cron.all_next(datetime)
        retan = [(next(r), cron.get_current(datetime)) for a in range(3)]

        r = cron.all_next(datetime, start_time=datetime(2024, 7, 12))
        retans = [(next(r), cron.get_current(datetime)) for a in range(3)]

        cron.set_current(datetime(2024, 7, 12), force=True)
        r = cron.all_prev(datetime)
        retap = [(next(r), cron.get_current(datetime)) for a in range(3)]

        r = cron.all_prev(datetime, start_time=datetime(2024, 7, 12))
        retaps = [(next(r), cron.get_current(datetime)) for a in range(3)]

        self.assertEqual(retp, retap)
        self.assertEqual(retp, retaps)
        self.assertEqual(retn, retan)
        self.assertEqual(retn, retans)

        cron.set_current(datetime(2024, 7, 12), force=True)
        uretn = [
            (cron.get_next(datetime, update_current=False), cron.get_current(datetime))
            for a in range(3)
        ]
        self.assertEqual(
            uretn,
            [
                (datetime(2024, 7, 12, 0, 0, 1), datetime(2024, 7, 12, 0, 0)),
                (datetime(2024, 7, 12, 0, 0, 1), datetime(2024, 7, 12, 0, 0)),
                (datetime(2024, 7, 12, 0, 0, 1), datetime(2024, 7, 12, 0, 0)),
            ],
        )

        cron.set_current(datetime(2024, 7, 12), force=True)
        uretp = [
            (cron.get_prev(datetime, update_current=False), cron.get_current(datetime))
            for a in range(3)
        ]
        self.assertEqual(
            uretp,
            [
                (datetime(2024, 7, 11, 23, 59, 59), datetime(2024, 7, 12, 0, 0)),
                (datetime(2024, 7, 11, 23, 59, 59), datetime(2024, 7, 12, 0, 0)),
                (datetime(2024, 7, 11, 23, 59, 59), datetime(2024, 7, 12, 0, 0)),
            ],
        )

        cron.set_current(datetime(2024, 7, 12), force=True)
        r = cron.all_next(datetime, update_current=False)
        uretan = [(next(r), cron.get_current(datetime)) for a in range(3)]

        cron.set_current(datetime(2024, 7, 12), force=True)
        r = cron.all_prev(datetime, update_current=False)
        uretap = [(next(r), cron.get_current(datetime)) for a in range(3)]

        self.assertEqual(uretp, uretap)
        self.assertEqual(uretn, uretan)

    def test_issue_2038y(self):
        base = datetime(2040, 1, 1, 0, 0)
        itr = croniter("* * * * *", base)
        try:
            itr.get_next()
        except OverflowError:
            raise Exception("overflow not fixed!")

    def test_revert_issue_90_aka_support_dow7(self):
        self.assertTrue(croniter.is_valid("* * * * 1-7"))
        self.assertTrue(croniter.is_valid("* * * * 7"))

    def test_dow7_sunday_in_second_and_year_forms(self):
        # Sunday is 0 or 7 in every field-count form, not only the 5-field one
        for expr, sunday in [
            ("0 0 * * 7 0", "0 0 * * 0 0"),  # 6 fields (seconds)
            ("0 0 * * 7 0 *", "0 0 * * 0 0 *"),  # 7 fields (seconds + year)
        ]:
            self.assertTrue(croniter.is_valid(expr))
            self.assertEqual(croniter.expand(expr)[0][4], croniter.expand(sunday)[0][4])

    def test_sunday_ranges_to(self):
        self._test_sunday_ranges("0 0 * * Sun-Sun", list(range(2, 32)))
        self._test_sunday_ranges("0 0 * * Mon-Sun", list(range(2, 32)))

        self._test_sunday_ranges(
            "0 0 * * Tue-Sun",
            [
                2,
                3,
                4,
                5,
                6,
                7,
                9,
                10,
                11,
                12,
                13,
                14,
                16,
                17,
                18,
                19,
                20,
                21,
                23,
                24,
                25,
                26,
                27,
                28,
                30,
                31,
                1,
                2,
                3,
                4,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Wed-Sun",
            [
                3,
                4,
                5,
                6,
                7,
                10,
                11,
                12,
                13,
                14,
                17,
                18,
                19,
                20,
                21,
                24,
                25,
                26,
                27,
                28,
                31,
                1,
                2,
                3,
                4,
                7,
                8,
                9,
                10,
                11,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Thu-Sun",
            [
                4,
                5,
                6,
                7,
                11,
                12,
                13,
                14,
                18,
                19,
                20,
                21,
                25,
                26,
                27,
                28,
                1,
                2,
                3,
                4,
                8,
                9,
                10,
                11,
                15,
                16,
                17,
                18,
                22,
                23,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Fri-Sun",
            [
                5,
                6,
                7,
                12,
                13,
                14,
                19,
                20,
                21,
                26,
                27,
                28,
                2,
                3,
                4,
                9,
                10,
                11,
                16,
                17,
                18,
                23,
                24,
                25,
                1,
                2,
                3,
                8,
                9,
                10,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Sat-Sun",
            [
                6,
                7,
                13,
                14,
                20,
                21,
                27,
                28,
                3,
                4,
                10,
                11,
                17,
                18,
                24,
                25,
                2,
                3,
                9,
                10,
                16,
                17,
                23,
                24,
                30,
                31,
                6,
                7,
                13,
                14,
            ],
        )

    def test_sunday_ranges_from(self):
        self._test_sunday_ranges(
            "0 0 * * Sun-Mon",
            [
                7,
                8,
                14,
                15,
                21,
                22,
                28,
                29,
                4,
                5,
                11,
                12,
                18,
                19,
                25,
                26,
                3,
                4,
                10,
                11,
                17,
                18,
                24,
                25,
                31,
                1,
                7,
                8,
                14,
                15,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Sun-Tue",
            [
                2,
                7,
                8,
                9,
                14,
                15,
                16,
                21,
                22,
                23,
                28,
                29,
                30,
                4,
                5,
                6,
                11,
                12,
                13,
                18,
                19,
                20,
                25,
                26,
                27,
                3,
                4,
                5,
                10,
                11,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Sun-Wed",
            [
                2,
                3,
                7,
                8,
                9,
                10,
                14,
                15,
                16,
                17,
                21,
                22,
                23,
                24,
                28,
                29,
                30,
                31,
                4,
                5,
                6,
                7,
                11,
                12,
                13,
                14,
                18,
                19,
                20,
                21,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Sun-Thu",
            [
                2,
                3,
                4,
                7,
                8,
                9,
                10,
                11,
                14,
                15,
                16,
                17,
                18,
                21,
                22,
                23,
                24,
                25,
                28,
                29,
                30,
                31,
                1,
                4,
                5,
                6,
                7,
                8,
                11,
                12,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Sun-Fri",
            [
                2,
                3,
                4,
                5,
                7,
                8,
                9,
                10,
                11,
                12,
                14,
                15,
                16,
                17,
                18,
                19,
                21,
                22,
                23,
                24,
                25,
                26,
                28,
                29,
                30,
                31,
                1,
                2,
                4,
                5,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Sun-Sat",
            [
                2,
                3,
                4,
                5,
                6,
                7,
                8,
                9,
                10,
                11,
                12,
                13,
                14,
                15,
                16,
                17,
                18,
                19,
                20,
                21,
                22,
                23,
                24,
                25,
                26,
                27,
                28,
                29,
                30,
                31,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Thu-Tue/2",
            [
                4,
                6,
                8,
                11,
                13,
                15,
                18,
                20,
                22,
                25,
                27,
                29,
                1,
                3,
                5,
                8,
                10,
                12,
                15,
                17,
                19,
                22,
                24,
                26,
                29,
                2,
                4,
                7,
                9,
                11,
            ],
        )

        self._test_sunday_ranges(
            "0 0 * * Thu-Tue/3",
            [
                4,
                7,
                11,
                14,
                18,
                21,
                25,
                28,
                1,
                4,
                8,
                11,
                15,
                18,
                22,
                25,
                29,
                3,
                7,
                10,
                14,
                17,
                21,
                24,
                28,
                31,
                4,
                7,
                11,
                14,
            ],
        )

    def test_reverse_range_with_step_wraps_correctly(self):
        # A wrapping range with a step must keep the step spacing across the
        # wrap. "every step-th element in range order" is the same rule croniter
        # already applies to non-wrapping ranges, e.g. Apr-Jan/3 -> Apr,Jul,Oct,Jan.
        def months(expr):
            return sorted(croniter(expr, datetime(2024, 1, 1)).expanded[3])

        # Apr-Jan/3 (already correct) pins the intended semantics.
        self.assertEqual(months("0 0 1 4-1/3 *"), [1, 4, 7, 10])
        # Nov-Feb/3 = {Nov,Dec,Jan,Feb}, step 3 from Nov -> Nov, Feb.
        self.assertEqual(months("0 0 1 11-2/3 *"), [2, 11])
        # Nov-Mar/3 = {Nov,Dec,Jan,Feb,Mar}, step 3 from Nov -> Nov, Feb.
        self.assertEqual(months("0 0 1 11-3/3 *"), [2, 11])
        # Apr-Mar/2 spans the whole year; step 2 from Apr -> Apr,Jun,Aug,Oct,Dec,Feb.
        # A set containing both 3 and 4 is impossible under a two-month step and
        # would indicate the wrap shifted a value.
        self.assertEqual(months("0 0 1 4-3/2 *"), [2, 4, 6, 8, 10, 12])

    def test_mth_ranges_from(self):
        self._test_mth_cron_ranges(
            "0 0 1 Jan-Dec *",
            [
                "24 2",
                "24 3",
                "24 4",
                "24 5",
                "24 6",
                "24 7",
                "24 8",
                "24 9",
                "24 10",
                "24 11",
                "24 12",
                "25 1",
                "25 2",
                "25 3",
                "25 4",
                "25 5",
            ],
        )
        self._test_mth_cron_ranges(
            "0 0 1 Nov-Mar *",
            [
                "24 2",
                "24 3",
                "24 11",
                "24 12",
                "25 1",
                "25 2",
                "25 3",
                "25 11",
                "25 12",
                "26 1",
                "26 2",
                "26 3",
                "26 11",
                "26 12",
                "27 1",
                "27 2",
            ],
        )
        self._test_mth_cron_ranges(
            "0 0 1 Apr-Feb *",
            [
                "24 2",
                "24 4",
                "24 5",
                "24 6",
                "24 7",
                "24 8",
                "24 9",
                "24 10",
                "24 11",
                "24 12",
                "25 1",
                "25 2",
                "25 4",
                "25 5",
                "25 6",
                "25 7",
            ],
        )
        self._test_mth_cron_ranges(
            "0 0 1 Apr-Mar/3 *",
            [
                "24 4",
                "24 7",
                "24 10",
                "25 1",
                "25 4",
                "25 7",
                "25 10",
                "26 1",
                "26 4",
                "26 7",
                "26 10",
                "27 1",
                "27 4",
                "27 7",
                "27 10",
                "28 1",
            ],
        )
        self._test_mth_cron_ranges(
            "0 0 1 Apr-Mar/2 *",
            [
                "24 2",
                "24 4",
                "24 6",
                "24 8",
                "24 10",
                "24 12",
                "25 2",
                "25 4",
                "25 6",
                "25 8",
                "25 10",
                "25 12",
                "26 2",
                "26 4",
                "26 6",
                "26 8",
            ],
        )
        self._test_mth_cron_ranges(
            "0 0 1 Jan-Aug/2 *",
            [
                "24 3",
                "24 5",
                "24 7",
                "25 1",
                "25 3",
                "25 5",
                "25 7",
                "26 1",
                "26 3",
                "26 5",
                "26 7",
                "27 1",
                "27 3",
                "27 5",
                "27 7",
                "28 1",
            ],
        )
        self._test_mth_cron_ranges(
            "0 0 1 Jan-Aug/4 *",
            [
                "24 5",
                "25 1",
                "25 5",
                "26 1",
                "26 5",
                "27 1",
                "27 5",
                "28 1",
                "28 5",
                "29 1",
                "29 5",
                "30 1",
                "30 5",
                "31 1",
                "31 5",
                "32 1",
            ],
        )

    def test_year_range_no_cyclic_widening_or_wrap(self):
        c = croniter("0 0 1 1 * 0 2026-2026", datetime(2025, 12, 31))
        self.assertEqual(c.expanded[6], [2026])
        self.assertEqual(c.get_next(datetime), datetime(2026, 1, 1))
        with self.assertRaises(CroniterBadDateError):
            c.get_next(datetime)

        with self.assertRaisesRegex(CroniterBadCronError, "2026-2025 is reversed"):
            croniter("0 0 1 1 * 0 2026-2025", datetime(2026, 1, 1))
        self.assertFalse(croniter.is_valid("0 0 1 1 * 0 2026-2025"))

        c_asc = croniter("0 0 1 1 * 0 2026-2028", datetime(2025, 12, 31))
        self.assertEqual(c_asc.expanded[6], [2026, 2027, 2028])

    def _test_cron_ranges(
        self, expr, wanted, generator=None, loops=None, start=None, is_prev=None
    ):
        rets = (generator or gen_x_results)(
            expr, loops=loops or 10, start=start or datetime(2024, 1, 1), is_prev=is_prev
        )
        for ret in rets:
            self.assertEqual(wanted, ret)

    def _test_mth_cron_ranges(self, expr, wanted, loops=None, start=None, is_prev=None):
        return self._test_cron_ranges(
            expr,
            wanted,
            generator=gen_x_mth_results,
            loops=loops or 16,
            start=start,
            is_prev=is_prev,
        )

    def _test_sunday_ranges(self, expr, wanted, loops=None, start=None, is_prev=None):
        return self._test_cron_ranges(
            expr,
            wanted,
            generator=gen_all_sunday_forms,
            loops=loops or 30,
            start=start,
            is_prev=is_prev,
        )


def gen_x_mth_results(expr, loops=None, start=None, is_prev=None):
    start = start or datetime(2024, 1, 1)
    cron = croniter(expr, start_time=start)
    n = cron.get_prev if is_prev else cron.get_next
    return [[f"{str(a.year)[-2:]} {a.month}" for a in [n(datetime) for i in range(loops or 16)]]]


def gen_x_results(expr, loops=None, start=None, is_prev=None):
    start = start or datetime(2024, 1, 1)
    cron = croniter(expr, start_time=start)
    n = cron.get_prev if is_prev else cron.get_next
    return [[a.isoformat() for a in [n(datetime) for i in range(loops or 30)]]]


def gen_all_sunday_forms(expr, loops=None, start=None, is_prev=None):
    start = start or datetime(2024, 1, 1)
    cron = croniter(expr, start_time=start)
    n = cron.get_prev if is_prev else cron.get_next
    ret1 = [a.day for a in [n(datetime) for i in range(loops or 30)]]
    cron = croniter(expr.lower().replace("sun", "7"), start_time=start)
    n = cron.get_prev if is_prev else cron.get_next
    ret2 = [a.day for a in [n(datetime) for i in range(loops or 30)]]
    cron = croniter(expr.lower().replace("sun", "0"), start_time=start)
    n = cron.get_prev if is_prev else cron.get_next
    ret3 = [a.day for a in [n(datetime) for i in range(loops or 30)]]
    return ret1, ret2, ret3


if __name__ == "__main__":
    unittest.main()
