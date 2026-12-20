import random
import sys
import unittest
import uuid
from datetime import datetime, timedelta

from croniter import CroniterBadCronError, CroniterNotAlphaError, croniter, croniter_range
from croniter.tests import base


class CroniterHashBase(base.TestCase):
    epoch = datetime(2020, 1, 1, 0, 0)
    hash_id = "hello"

    def _test_iter(
        self, definition, expectations, delta, epoch=None, hash_id=None, next_type=None
    ):
        if epoch is None:
            epoch = self.epoch
        if hash_id is None:
            hash_id = self.hash_id
        if next_type is None:
            next_type = datetime
        if not isinstance(expectations, (list, tuple)):
            expectations = (expectations,)
        obj = croniter(definition, epoch, hash_id=hash_id)
        testval = obj.get_next(next_type)
        self.assertIn(testval, expectations)
        if delta is not None:
            self.assertEqual(obj.get_next(next_type), testval + delta)


class CroniterHashTest(CroniterHashBase):
    def test_hash_hourly(self):
        """Test manually-defined hourly"""
        self._test_iter("H * * * *", datetime(2020, 1, 1, 0, 10), timedelta(hours=1))

    def test_hash_daily(self):
        """Test manually-defined daily"""
        self._test_iter("H H * * *", datetime(2020, 1, 1, 11, 10), timedelta(days=1))

    def test_hash_weekly(self):
        """Test manually-defined weekly"""
        # croniter 1.0.5 changes the defined weekly range from (0, 6)
        # to (0, 7), to match cron's behavior that Sunday is 0 or 7.
        # This changes the hash, so test for either.
        self._test_iter(
            "H H * * H",
            (datetime(2020, 1, 3, 11, 10), datetime(2020, 1, 5, 11, 10)),
            timedelta(weeks=1),
        )

    def test_hash_monthly(self):
        """Test manually-defined monthly"""
        self._test_iter("H H H * *", datetime(2020, 1, 1, 11, 10), timedelta(days=31))

    def test_hash_yearly(self):
        """Test manually-defined yearly"""
        self._test_iter("H H H H *", datetime(2020, 9, 1, 11, 10), timedelta(days=365))

    def test_hash_second(self):
        """Test seconds

        If a sixth field is provided, seconds are included in the datetime()
        """
        self._test_iter("H H * * * H", datetime(2020, 1, 1, 11, 10, 32), timedelta(days=1))

    def test_hash_year(self):
        """Test years

        provide a seventh field as year
        """
        self._test_iter("H H * * * H H", datetime(2066, 1, 1, 11, 10, 32), timedelta(days=1))

    def test_hash_id_change(self):
        """Test a different hash_id returns different results given same definition and epoch"""
        self._test_iter("H H * * *", datetime(2020, 1, 1, 11, 10), timedelta(days=1))
        self._test_iter(
            "H H * * *", datetime(2020, 1, 1, 0, 24), timedelta(days=1), hash_id="different id"
        )

    def test_hash_epoch_change(self):
        """Test a different epoch returns different results given same definition and hash_id"""
        self._test_iter("H H * * *", datetime(2020, 1, 1, 11, 10), timedelta(days=1))
        self._test_iter(
            "H H * * *",
            datetime(2011, 11, 12, 11, 10),
            timedelta(days=1),
            epoch=datetime(2011, 11, 11, 11, 11),
        )

    def test_hash_range(self):
        """Test a hashed range definition"""
        self._test_iter("H H H(3-5) * *", datetime(2020, 1, 5, 11, 10), timedelta(days=31))
        self._test_iter(
            "H H * * * 0 H(2025-2030)", datetime(2029, 1, 1, 11, 10), timedelta(days=1)
        )

    def test_hash_division(self):
        """Test a hashed division definition"""
        self._test_iter("H H/3 * * *", datetime(2020, 1, 1, 2, 10), timedelta(hours=3))
        self._test_iter(
            "H H H H * H H/2", datetime(2020, 9, 1, 11, 10, 32), timedelta(days=365 * 2)
        )

    def test_hash_range_division(self):
        """Test a hashed range + division definition"""
        self._test_iter("H(30-59)/10 H * * *", datetime(2020, 1, 1, 11, 30), timedelta(minutes=10))

    def test_hash_division_unchanged_when_divisor_fits(self):
        """Test that a divisor smaller than its range keeps its existing hash"""
        self.assertEqual(croniter("H/15 * * * *", hash_id="2").expanded[0], [7, 22, 37, 52])
        self.assertEqual(
            croniter("H(30-59)/10 * * * *", hash_id="hello").expanded[0], [30, 40, 50]
        )

    def test_expand_accepts_str_hash_id(self):
        """expand() must accept a str hash_id like the constructor and is_valid() do

        The hash_id parameter is declared Optional[Union[bytes, str]] on every
        entry point, but expand() used to pass the str through to crc32 and
        raise a raw TypeError instead of encoding it.
        """
        self.assertEqual(
            croniter.expand("H H * * *", hash_id="hello"),
            croniter.expand("H H * * *", hash_id=b"hello"),
        )
        self.assertEqual(
            croniter.expand("H H * * *", hash_id="hello")[0],
            croniter("H H * * *", hash_id="hello").expanded,
        )

    def test_expand_rejects_invalid_hash_id_type(self):
        """expand() must raise the library's own TypeError for bad hash_id types

        The constructor says "hash_id must be bytes or UTF-8 string";
        expand() used to leak binascii's low-level TypeError instead.
        """
        with self.assertRaises(TypeError) as ctx:
            croniter.expand("H H * * *", hash_id=123)
        self.assertEqual(str(ctx.exception), "hash_id must be bytes or UTF-8 string")

    def test_hash_division_offset_at_field_max(self):
        """Test a division whose hashed offset lands on the field maximum

        "H/60" is one hashed minute an hour, but the offset used to be emitted as
        "59-59/60" -- an explicit equal range, which croniter reads as the whole
        field. Minute 59 was lost and minute 0 came up twice as often as any other.
        """
        self.assertEqual(croniter("H/60 * * * *", hash_id="79").expanded[0], [59])
        expansions = [croniter("H/60 * * * *", hash_id=str(i)).expanded[0] for i in range(300)]
        self.assertEqual(sorted({e[0] for e in expansions}), list(range(60)))
        self.assertEqual({len(e) for e in expansions}, {1})

    def test_hash_range_division_offset_at_range_end(self):
        """Test a hashed range + division whose offset lands on the range end"""
        self.assertEqual(croniter("H(50-59)/10 * * * *", hash_id="0").expanded[0], [59])
        expansions = [
            croniter("H(50-59)/10 * * * *", hash_id=str(i)).expanded[0] for i in range(300)
        ]
        self.assertEqual(sorted({e[0] for e in expansions}), list(range(50, 60)))
        self.assertEqual({len(e) for e in expansions}, {1})

    def test_hash_divisor_wider_than_range(self):
        """Test a divisor wider than the range it is drawn from

        The offset is drawn from the first period, so it used to be able to land
        outside the range the expression declares.
        """
        self.assertEqual(croniter("H(50-52)/10 * * * *", hash_id="0").expanded[0], [52])
        self.assertEqual(croniter("H(50-52)/10 * * * *", hash_id="hello").expanded[0], [51])
        expansions = [
            croniter("H(50-52)/10 * * * *", hash_id=str(i)).expanded[0] for i in range(300)
        ]
        self.assertEqual(sorted({e[0] for e in expansions}), [50, 51, 52])
        self.assertEqual({len(e) for e in expansions}, {1})

    def test_hash_divisor_wider_than_field(self):
        """Test a divisor wider than the field, which used to fail for some hashes"""
        self.assertEqual(croniter("H/100 * * * *", hash_id="79").expanded[0], [59])
        expansions = [croniter("H/100 * * * *", hash_id=str(i)).expanded[0] for i in range(300)]
        self.assertEqual(sorted({e[0] for e in expansions}), list(range(60)))
        self.assertEqual({len(e) for e in expansions}, {1})

    def test_hash_division_invariants(self):
        """Property sweep over every field with a divisor at least as wide as it.

        Three properties, each of which one of the bugs above broke: a wide divisor
        yields exactly one value per hash id; that value lies inside the field; and
        across enough ids every value in the field is reachable. "H/60" satisfied the
        first two but only reached 59 of the 60 minutes.
        """
        for expr, pos, lo, hi in [
            ("H/60 * * * *", 0, 0, 59),
            ("* H/24 * * *", 1, 0, 23),
            ("* * H/31 * *", 2, 1, 31),
            ("* * * H/12 *", 3, 1, 12),
            ("* * * * H/7", 4, 0, 6),
            ("* * * * * H/60", 5, 0, 59),
            ("0 0 1 1 * 0 H/130", 6, 1970, 2099),
        ]:
            with self.subTest(expr=expr):
                seen = set()
                for i in range(1200):
                    got = croniter(expr, hash_id=str(i)).expanded[pos]
                    self.assertEqual(len(got), 1, f"id={i} expanded to {got}")
                    self.assertTrue(lo <= got[0] <= hi, f"id={i} produced {got[0]}")
                    seen.add(got[0])
                self.assertEqual(sorted(seen), list(range(lo, hi + 1)))

    def test_hash_range_division_never_escapes_its_range(self):
        """A divisor wider than its range must still land inside the range.

        The offset was drawn from the first period regardless of where the range
        ends, so "H(50-52)/10" drew from 50-59 and fired outside 50-52 for most
        hash ids.
        """
        for begin, end, divisor in [(50, 52, 10), (5, 6, 30), (1, 3, 60), (10, 11, 2), (0, 1, 59)]:
            expr = f"H({begin}-{end})/{divisor} * * * *"
            with self.subTest(expr=expr):
                seen = set()
                for i in range(300):
                    for value in croniter(expr, hash_id=str(i)).expanded[0]:
                        self.assertTrue(begin <= value <= end, f"id={i} produced {value}")
                        seen.add(value)
                self.assertEqual(sorted(seen), list(range(begin, end + 1)))

    def test_hash_range_outside_field(self):
        """A hashed or random range must lie inside its field.

        The bounds were only checked through the value drawn from them, so
        "H(0-99)" in the minute field was accepted for the hash ids landing on
        0-59 and rejected for the rest, and is_valid("R(0-99) * * * *") changed
        its answer from one call to the next.
        """
        for expr in [
            "H(0-99) * * * *",
            "* H(20-30) * * *",
            "* * H(0-5) * *",
            "* * H(0-20)/5 * *",
            "* * * H(0-12) *",
            "* * * * H(0-8)",
            "* * * * * H(30-60)",
            "0 0 1 1 * 0 H(1960-1980)",
        ]:
            with self.subTest(expr=expr):
                for i in range(100):
                    with self.assertRaises(CroniterBadCronError):
                        croniter(expr, hash_id=str(i))
                for _ in range(100):
                    self.assertFalse(croniter.is_valid(expr.replace("H", "R")))
        # 7 is Sunday in day-of-week, inside a hashed range as anywhere else.
        for i in range(100):
            self.assertTrue(croniter.is_valid("* * * * H(0-7)", hash_id=str(i)))

    def test_is_valid_empty_hash_id(self):
        """is_valid treats an empty hash_id like the constructor does"""
        for expr in ("H H * * *", "@daily"):
            with self.subTest(expr=expr):
                croniter(expr, hash_id="")
                self.assertTrue(croniter.is_valid(expr, hash_id=""))
                self.assertTrue(croniter.is_valid(expr, hash_id=b""))
        self.assertFalse(croniter.is_valid("H H * * *"))

    def test_is_valid_falsy_non_string_hash_id(self):
        """Falsy hash_id values of the wrong type are rejected, as in the constructor"""
        for hash_id in (0, False, [], ()):
            with self.subTest(hash_id=hash_id):
                with self.assertRaises(TypeError):
                    croniter("* * * * *", hash_id=hash_id)
                with self.assertRaises(TypeError):
                    croniter.is_valid("* * * * *", hash_id=hash_id)

    def test_hash_invalid_range(self):
        """Test validation logic for range_begin and range_end values"""
        try:
            self._test_iter(
                "H(11-10) H * * *", datetime(2020, 1, 1, 11, 31), timedelta(minutes=10)
            )
        except CroniterBadCronError as ex:
            self.assertEqual(str(ex), "Range end must be greater than range begin")

    def test_hash_range_and_divisor_too_long_for_int(self):
        """A hashed bound or divisor longer than int() will parse is rejected"""
        digits = "9" * (sys.get_int_max_str_digits() + 1)
        for definition in [
            f"H(0-{digits}) H * * *",
            f"H({digits}-0) H * * *",
            f"H/{digits} H * * *",
            f"H(0-30)/{digits} H * * *",
        ]:
            self.assertFalse(croniter.is_valid(definition, hash_id=self.hash_id))
            with self.assertRaises(CroniterBadCronError):
                croniter(definition, self.epoch, hash_id=self.hash_id)

    def test_hash_id_bytes(self):
        """Test hash_id as a bytes object"""
        self._test_iter(
            "H H * * *",
            datetime(2020, 1, 1, 14, 53),
            timedelta(days=1),
            hash_id=b"\x01\x02\x03\x04",
        )

    def test_hash_float(self):
        """Test result as a float object"""
        self._test_iter("H H * * *", 1577877000.0, (60 * 60 * 24), next_type=float)

    def test_invalid_definition(self):
        """Test an invalid definition raises CroniterNotAlphaError"""
        with self.assertRaises(CroniterNotAlphaError):
            croniter("X X * * *", self.epoch, hash_id=self.hash_id)

    def test_invalid_hash_id_type(self):
        """Test an invalid hash_id type raises TypeError"""
        with self.assertRaises(TypeError):
            croniter("H H * * *", self.epoch, hash_id={1: 2})

    def test_invalid_divisor(self):
        """Test an invalid divisor type raises CroniterBadCronError"""
        with self.assertRaises(CroniterBadCronError):
            croniter("* * H/0 * *", self.epoch, hash_id=self.hash_id)

    def test_hash_id_in_match_and_range(self):
        """match, match_range and croniter_range take hash_id like the constructor"""
        definition = "H H * * *"
        fire = croniter(definition, self.epoch, hash_id=self.hash_id).get_next(datetime)
        self.assertEqual(fire, datetime(2020, 1, 1, 11, 10))
        for call in (
            lambda **kw: croniter.match(definition, fire, **kw),
            lambda **kw: croniter.match_range(definition, fire, fire, **kw),
            lambda **kw: list(croniter_range(self.epoch, fire, definition, **kw)),
        ):
            with self.assertRaises(CroniterBadCronError):
                call()
            self.assertTrue(call(hash_id=self.hash_id))
        self.assertEqual(
            list(croniter_range(self.epoch, fire, definition, hash_id=self.hash_id)), [fire]
        )


class CroniterWordAliasTest(CroniterHashBase):
    def test_hash_word_midnight(self):
        """Test built-in @midnight

        @midnight is actually up to 3 hours after midnight, not exactly midnight
        """
        self._test_iter("@midnight", datetime(2020, 1, 1, 2, 10, 32), timedelta(days=1))

    def test_hash_word_hourly(self):
        """Test built-in @hourly"""
        self._test_iter("@hourly", datetime(2020, 1, 1, 0, 10, 32), timedelta(hours=1))

    def test_hash_word_daily(self):
        """Test built-in @daily"""
        self._test_iter("@daily", datetime(2020, 1, 1, 11, 10, 32), timedelta(days=1))

    def test_hash_word_weekly(self):
        """Test built-in @weekly"""
        # croniter 1.0.5 changes the defined weekly range from (0, 6)
        # to (0, 7), to match cron's behavior that Sunday is 0 or 7.
        # This changes the hash, so test for either.
        self._test_iter(
            "@weekly",
            (datetime(2020, 1, 3, 11, 10, 32), datetime(2020, 1, 5, 11, 10, 32)),
            timedelta(weeks=1),
        )

    def test_hash_word_monthly(self):
        """Test built-in @monthly"""
        self._test_iter("@monthly", datetime(2020, 1, 22, 11, 10, 32), timedelta(days=31))

    def test_hash_word_yearly(self):
        """Test built-in @yearly"""
        self._test_iter("@yearly", datetime(2020, 9, 22, 11, 10, 32), timedelta(days=365))

    def test_hash_word_monthly_and_yearly_day_exists_in_every_month(self):
        """Hashed @monthly/@yearly draw the day of month from 1-28

        A bare "h" in the day-of-month field draws 1-31, so "@monthly"
        skipped short months (a day-31 schedule fired 7 times a year) and
        "@yearly" could name a date that never occurs -- hash_id "job-31"
        drew 31 November and "job-159" drew 30 February, and get_next
        raised CroniterBadDateError instead of firing. Jenkins draws the
        hashed day for these keywords from 1-28, which exists in every
        month.
        """
        for keyword in ("@monthly", "@yearly", "@annually"):
            for i in range(200):
                obj = croniter(keyword, self.epoch, hash_id=f"job-{i}")
                self.assertTrue(1 <= obj.expanded[2][0] <= 28, (keyword, i, obj.expanded))
                obj.get_next(datetime)  # must not raise CroniterBadDateError
        # The two hash ids that used to name impossible dates now fire.
        yearly = croniter("@yearly", datetime(2026, 1, 1), hash_id="job-31")
        self.assertEqual(yearly.get_next(datetime), datetime(2026, 11, 13, 17, 10, 41))
        yearly = croniter("@yearly", datetime(2026, 1, 1), hash_id="job-159")
        self.assertEqual(yearly.get_next(datetime), datetime(2026, 2, 20, 6, 49, 48))
        # And @monthly fires in consecutive months, February included.
        monthly = croniter("@monthly", datetime(2026, 1, 1), hash_id="job-31")
        self.assertEqual([monthly.get_next(datetime).month for _ in range(12)], list(range(1, 13)))

    def test_hash_word_annually(self):
        """Test built-in @annually

        @annually is the same as @yearly
        """
        obj_annually = croniter("@annually", self.epoch, hash_id=self.hash_id)
        obj_yearly = croniter("@yearly", self.epoch, hash_id=self.hash_id)
        self.assertEqual(obj_annually.get_next(datetime), obj_yearly.get_next(datetime))
        self.assertEqual(obj_annually.get_next(datetime), obj_yearly.get_next(datetime))

    def test_hash_word_second_at_beginning(self):
        """second_at_beginning must not reorder the hashed expansion of a keyword"""
        for keyword in (
            "@midnight",
            "@hourly",
            "@daily",
            "@weekly",
            "@monthly",
            "@yearly",
            "@annually",
        ):
            with self.subTest(keyword=keyword):
                obj = croniter(keyword, self.epoch, hash_id=self.hash_id)
                obj_sab = croniter(
                    keyword, self.epoch, hash_id=self.hash_id, second_at_beginning=True
                )
                self.assertEqual(obj_sab.expanded, obj.expanded)
                for _ in range(3):
                    self.assertEqual(obj_sab.get_next(datetime), obj.get_next(datetime))
        # @hourly used to fire every minute of one weekday
        obj = croniter("@hourly", self.epoch, hash_id=self.hash_id, second_at_beginning=True)
        first = obj.get_next(datetime)
        self.assertEqual(first, datetime(2020, 1, 1, 0, 10, 32))
        self.assertEqual(obj.get_next(datetime), first + timedelta(hours=1))


class CroniterHashExpanderBase(base.TestCase):
    def setUp(self):
        _rd = random.Random()
        _rd.seed(100)
        self.HASH_IDS = [uuid.UUID(int=_rd.getrandbits(128)).bytes for _ in range(350)]


class CroniterHashExpanderExpandMinutesTest(CroniterHashExpanderBase):
    MIN_VALUE = 0
    MAX_VALUE = 59
    TOTAL = 60

    def test_expand_minutes(self):
        minutes = set()
        expression = "H * * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            minutes.add(expanded[0][0][0])
        assert len(minutes) == self.TOTAL
        assert min(minutes) == self.MIN_VALUE
        assert max(minutes) == self.MAX_VALUE

    def test_expand_minutes_range_2_minutes(self):
        minutes = set()
        expression = "H/2 * * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _minutes = expanded[0][0]
            assert len(_minutes) == 30
            minutes.update(_minutes)
        assert len(minutes) == self.TOTAL
        assert min(minutes) == self.MIN_VALUE
        assert max(minutes) == self.MAX_VALUE

    def test_expand_minutes_range_3_minutes(self):
        minutes = set()
        expression = "H/3 * * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _minutes = expanded[0][0]
            assert len(_minutes) == 20
            minutes.update(_minutes)
        assert len(minutes) == self.TOTAL
        assert min(minutes) == self.MIN_VALUE
        assert max(minutes) == self.MAX_VALUE

    def test_expand_minutes_range_15_minutes(self):
        minutes = set()
        expression = "H/15 * * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _minutes = expanded[0][0]
            assert len(_minutes) == 4
            minutes.update(_minutes)
        assert len(minutes) == self.TOTAL
        assert min(minutes) == self.MIN_VALUE
        assert max(minutes) == self.MAX_VALUE

    def test_expand_minutes_with_full_range(self):
        minutes = set()
        expression = "H(0-59) * * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            minutes.add(expanded[0][0][0])
        assert len(minutes) == self.TOTAL
        assert min(minutes) == self.MIN_VALUE
        assert max(minutes) == self.MAX_VALUE


class CroniterHashExpanderExpandHoursTest(CroniterHashExpanderBase):
    MIN_VALUE = 0
    MAX_VALUE = 23
    TOTAL = 24

    def test_expand_hours(self):
        hours = set()
        expression = "H H * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            hours.add(expanded[0][1][0])
        assert len(hours) == self.TOTAL
        assert min(hours) == self.MIN_VALUE
        assert max(hours) == self.MAX_VALUE

    def test_expand_hours_range_every_2_hours(self):
        hours = set()
        expression = "H H/2 * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _hours = expanded[0][1]
            assert len(_hours) == 12
            hours.update(_hours)
        assert len(hours) == self.TOTAL
        assert min(hours) == self.MIN_VALUE
        assert max(hours) == self.MAX_VALUE

    def test_expand_hours_range_4_hours(self):
        hours = set()
        expression = "H H/4 * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _hours = expanded[0][1]
            assert len(_hours) == 6
            hours.update(_hours)
        assert len(hours) == self.TOTAL
        assert min(hours) == self.MIN_VALUE
        assert max(hours) == self.MAX_VALUE

    def test_expand_hours_range_8_hours(self):
        hours = set()
        expression = "H H/8 * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _hours = expanded[0][1]
            assert len(_hours) == 3
            hours.update(_hours)
        assert len(hours) == self.TOTAL
        assert min(hours) == self.MIN_VALUE
        assert max(hours) == self.MAX_VALUE

    def test_expand_hours_range_10_hours(self):
        hours = set()
        expression = "H H/10 * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _hours = expanded[0][1]
            assert len(_hours) in {2, 3}
            hours.update(_hours)
        assert len(hours) == self.TOTAL
        assert min(hours) == self.MIN_VALUE
        assert max(hours) == self.MAX_VALUE

    def test_expand_hours_range_12_hours(self):
        hours = set()
        expression = "H H/12 * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _hours = expanded[0][1]
            assert len(_hours) == 2
            hours.update(_hours)
        assert len(hours) == self.TOTAL
        assert min(hours) == self.MIN_VALUE
        assert max(hours) == self.MAX_VALUE

    def test_expand_hours_with_full_range(self):
        minutes = set()
        expression = "* H(0-23) * * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            minutes.add(expanded[0][1][0])
        assert len(minutes) == self.TOTAL
        assert min(minutes) == self.MIN_VALUE
        assert max(minutes) == self.MAX_VALUE


class CroniterHashExpanderExpandMonthDaysTest(CroniterHashExpanderBase):
    MIN_VALUE = 1
    MAX_VALUE = 31
    TOTAL = 31

    def test_expand_month_days(self):
        month_days = set()
        expression = "H H H * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            month_days.add(expanded[0][2][0])
        assert len(month_days) == self.TOTAL
        assert min(month_days) == self.MIN_VALUE
        assert max(month_days) == self.MAX_VALUE

    def test_expand_month_days_range_2_days(self):
        month_days = set()
        expression = "0 0 H/2 * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _days = expanded[0][2]
            assert len(_days) in {15, 16}
            month_days.update(_days)
        assert len(month_days) == self.TOTAL
        assert min(month_days) == self.MIN_VALUE
        assert max(month_days) == self.MAX_VALUE

    def test_expand_month_days_range_5_days(self):
        month_days = set()
        expression = "H H H/5 * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _days = expanded[0][2]
            assert len(_days) in {6, 7}
            month_days.update(_days)
        assert len(month_days) == self.TOTAL
        assert min(month_days) == self.MIN_VALUE
        assert max(month_days) == self.MAX_VALUE

    def test_expand_month_days_range_12_days(self):
        month_days = set()
        expression = "H H H/12 * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _days = expanded[0][2]
            assert len(_days) in {2, 3}
            month_days.update(_days)
        assert len(month_days) == self.TOTAL
        assert min(month_days) == self.MIN_VALUE
        assert max(month_days) == self.MAX_VALUE

    def test_expand_month_days_with_full_range(self):
        month_days = set()
        expression = "* * H(1-31) * *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            month_days.add(expanded[0][2][0])
        assert len(month_days) == self.TOTAL
        assert min(month_days) == self.MIN_VALUE
        assert max(month_days) == self.MAX_VALUE


class CroniterHashExpanderExpandMonthTest(CroniterHashExpanderBase):
    MIN_VALUE = 1
    MAX_VALUE = 12
    TOTAL = 12

    def test_expand_month_days(self):
        month_days = set()
        expression = "H H * H *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            month_days.add(expanded[0][3][0])
        assert len(month_days) == self.TOTAL
        assert min(month_days) == self.MIN_VALUE
        assert max(month_days) == self.MAX_VALUE

    def test_expand_month_days_range_2_months(self):
        months = set()
        expression = "H H * H/2 *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _months = expanded[0][3]
            assert len(_months) == 6
            months.update(_months)
        assert len(months) == self.TOTAL
        assert min(months) == self.MIN_VALUE
        assert max(months) == self.MAX_VALUE

    def test_expand_month_days_range_3_months(self):
        months = set()
        expression = "H H * H/3 *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _months = expanded[0][3]
            assert len(_months) == 4
            months.update(_months)
        assert len(months) == self.TOTAL
        assert min(months) == self.MIN_VALUE
        assert max(months) == self.MAX_VALUE

    def test_expand_month_days_range_5_months(self):
        months = set()
        expression = "H H * H/5 *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _months = expanded[0][3]
            assert len(_months) in {2, 3}
            months.update(_months)
        assert len(months) == self.TOTAL
        assert min(months) == self.MIN_VALUE
        assert max(months) == self.MAX_VALUE

    def test_expand_months_with_full_range(self):
        months = set()
        expression = "* * * H(1-12) *"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            months.add(expanded[0][3][0])
        assert len(months) == self.TOTAL
        assert min(months) == self.MIN_VALUE
        assert max(months) == self.MAX_VALUE


class CroniterHashExpanderExpandWeekDays(CroniterHashExpanderBase):
    MIN_VALUE = 0
    MAX_VALUE = 6
    TOTAL = 7

    def test_expand_week_days(self):
        week_days = set()
        expression = "H H * * H"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            week_days.add(expanded[0][4][0])
        assert len(week_days) == self.TOTAL
        assert min(week_days) == self.MIN_VALUE
        assert max(week_days) == self.MAX_VALUE

    def test_expand_week_days_range_2_days(self):
        days = set()
        expression = "H H * * H/2"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _days = expanded[0][4]
            assert len(_days) in {3, 4}
            days.update(_days)
        assert len(days) == self.TOTAL
        assert min(days) == self.MIN_VALUE
        assert max(days) == self.MAX_VALUE

    def test_expand_week_days_range_4_days(self):
        days = set()
        expression = "H H * * H/4"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            _days = expanded[0][4]
            assert len(_days) in {1, 2}
            days.update(_days)
        assert len(days) == self.TOTAL
        assert min(days) == self.MIN_VALUE
        assert max(days) == self.MAX_VALUE

    def test_expand_week_days_with_full_range(self):
        days = set()
        expression = "* * * * H(0-6)"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            days.add(expanded[0][4][0])
        assert len(days) == self.TOTAL
        assert min(days) == self.MIN_VALUE
        assert max(days) == self.MAX_VALUE


class CroniterHashExpanderExpandYearsTest(CroniterHashExpanderBase):
    def test_expand_years_by_division(self):
        years = set()
        year_min, year_max = croniter.RANGES[6]
        expression = "* * * * * * H/10"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            assert len(expanded[0][6]) == 13
            years.update(expanded[0][6])
        assert len(years) == year_max - year_min + 1
        assert min(years) == year_min
        assert max(years) == year_max

    def test_expand_years_by_range(self):
        years = set()
        expression = "* * * * * * H(2020-2030)"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            years.add(expanded[0][6][0])
        assert len(years) == 11
        assert min(years) == 2020
        assert max(years) == 2030

    def test_expand_years_by_range_and_division(self):
        years = set()
        expression = "* * * * * * H(2020-2050)/10"
        for hash_id in self.HASH_IDS:
            expanded = croniter.expand(expression, hash_id=hash_id)
            years.update(expanded[0][6])
        assert len(years) == 31
        assert min(years) == 2020
        assert max(years) == 2050


if __name__ == "__main__":
    unittest.main()
