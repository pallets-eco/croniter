#!/usr/bin/env python
import binascii
import calendar
import copy
import datetime
import math
import numbers
import platform
import random
import re
import struct
import sys
from time import time
from typing import Any, Literal, Optional, Union

from dateutil.relativedelta import relativedelta
from dateutil.tz import datetime_exists, tzutc

ExpandedExpression = list[Union[int, Literal["*", "l"]]]


def is_32bit() -> bool:
    """
    Detect if Python is running in 32-bit mode.
    Returns True if running on 32-bit Python, False for 64-bit.
    """
    # Method 1: Check pointer size
    bits = struct.calcsize("P") * 8

    # Method 2: Check platform architecture string
    try:
        architecture = platform.architecture()[0]
    except RuntimeError:
        architecture = None

    # Method 3: Check maxsize
    is_small_maxsize = sys.maxsize <= 2**32

    # Evaluate all available methods
    is_32 = False

    if bits == 32:
        is_32 = True
    elif architecture and "32" in architecture:
        is_32 = True
    elif is_small_maxsize:
        is_32 = True

    return is_32


try:
    # https://github.com/python/cpython/issues/101069 detection
    if is_32bit():
        datetime.datetime.fromtimestamp(3999999999)
    OVERFLOW32B_MODE = False
except OverflowError:
    OVERFLOW32B_MODE = True


UTC_DT = datetime.timezone.utc
EPOCH = datetime.datetime.fromtimestamp(0, UTC_DT)

M_ALPHAS: dict[str, Union[int, str]] = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
DOW_ALPHAS: dict[str, Union[int, str]] = {
    "sun": 0,
    "mon": 1,
    "tue": 2,
    "wed": 3,
    "thu": 4,
    "fri": 5,
    "sat": 6,
}

MINUTE_FIELD = 0
HOUR_FIELD = 1
DAY_FIELD = 2
MONTH_FIELD = 3
DOW_FIELD = 4
SECOND_FIELD = 5
YEAR_FIELD = 6

UNIX_FIELDS = (MINUTE_FIELD, HOUR_FIELD, DAY_FIELD, MONTH_FIELD, DOW_FIELD)
SECOND_FIELDS = (MINUTE_FIELD, HOUR_FIELD, DAY_FIELD, MONTH_FIELD, DOW_FIELD, SECOND_FIELD)
YEAR_FIELDS = (
    MINUTE_FIELD,
    HOUR_FIELD,
    DAY_FIELD,
    MONTH_FIELD,
    DOW_FIELD,
    SECOND_FIELD,
    YEAR_FIELD,
)

step_search_re = re.compile(r"^([^-]+)-([^-/]+)(/(\d+))?$", re.ASCII)
star_step_re = re.compile(r"^\*(\/.+)$")
start_step_re = re.compile(r"^(.+)\/(.+)$")
only_int_re = re.compile(r"^\d+$", re.ASCII)
# ``str.split()`` also splits on Unicode whitespace (no-break space, ideographic
# space, ...), which cron does not treat as a field separator.
field_re = re.compile(r"\S+", re.ASCII)

DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
WEEKDAYS = "|".join(DOW_ALPHAS.keys())
MONTHS = "|".join(M_ALPHAS.keys())
star_or_int_re = re.compile(r"^(\d+|\*)$", re.ASCII)
special_dow_re = re.compile(
    rf"^(?P<pre>((?P<he>(({WEEKDAYS})(-({WEEKDAYS}))?)"
    rf"|(({MONTHS})(-({MONTHS}))?)|(\d+(-(\d+))?)|\w+)#)|l)(?P<last>\d+)$",
    re.ASCII,
)
nearest_weekday_re = re.compile(r"^(?:(\d+)w|w(\d+))$", re.ASCII)
re_star = re.compile("[*]")
hash_expression_re = re.compile(
    r"^(?P<hash_type>h|r)(\((?P<range_begin>\d+)-(?P<range_end>\d+)\))?(\/(?P<divisor>\d+))?$",
    re.ASCII,
)

CRON_FIELDS = {
    "unix": UNIX_FIELDS,
    "second": SECOND_FIELDS,
    "year": YEAR_FIELDS,
    len(UNIX_FIELDS): UNIX_FIELDS,
    len(SECOND_FIELDS): SECOND_FIELDS,
    len(YEAR_FIELDS): YEAR_FIELDS,
}
UNIX_CRON_LEN = len(UNIX_FIELDS)
SECOND_CRON_LEN = len(SECOND_FIELDS)
YEAR_CRON_LEN = len(YEAR_FIELDS)
# retrocompat
VALID_LEN_EXPRESSION = {a for a in CRON_FIELDS if isinstance(a, int)}

MARKER = object()


def datetime_to_timestamp(d):
    if d.tzinfo is not None:
        d = d.replace(tzinfo=None) - d.utcoffset()

    return (d - datetime.datetime(1970, 1, 1)).total_seconds()


def _is_leap(year: int) -> bool:
    return year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)


def _last_day_of_month(year: int, month: int) -> int:
    """Calculate the last day of the given month (honor leap years)."""
    last_day = DAYS[month - 1]
    if month == 2 and _is_leap(year):
        last_day += 1
    return last_day


def _shift_months(d: datetime.datetime, months: int) -> datetime.datetime:
    """Shift `d` by whole calendar months, clamping the day of month."""
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    return d.replace(year=year, month=month, day=min(d.day, _last_day_of_month(year, month)))


def _is_successor(
    date: datetime.datetime, previous_date: datetime.datetime, is_prev: bool
) -> bool:
    """Check if the given date is a successor (after/before) of the previous date."""
    if is_prev:
        return date.astimezone(UTC_DT) < previous_date.astimezone(UTC_DT)
    return date.astimezone(UTC_DT) > previous_date.astimezone(UTC_DT)


def _instant(date: datetime.datetime) -> datetime.datetime:
    """Return a form of the given date that orders by real elapsed time.

    Comparing two aware datetimes that share a tzinfo ignores that tzinfo and
    compares the wall clocks, so across a DST transition the comparison
    disagrees with the order the instants actually occurred in. Naive datetimes
    and plain dates pass through unchanged.
    """
    if not isinstance(date, datetime.datetime) or date.utcoffset() is None:
        return date
    return date.astimezone(UTC_DT)


def _shift(date: datetime.datetime, delta: relativedelta) -> datetime.datetime:
    """Move the given date by delta of real elapsed time, keeping its timezone.

    Arithmetic on an aware datetime moves the wall clock and resets ``fold``, so
    a step of one microsecond can move the instant by a whole DST offset.
    """
    if not isinstance(date, datetime.datetime) or date.utcoffset() is None:
        return date + delta
    return (_instant(date) + delta).astimezone(date.tzinfo)


def _timezone_delta(date1: datetime.datetime, date2: datetime.datetime) -> datetime.timedelta:
    """Calculate the timezone difference of the given dates."""
    offset1 = date1.utcoffset()
    offset2 = date2.utcoffset()
    assert offset1 is not None
    assert offset2 is not None
    return offset2 - offset1


def _add_tzinfo(
    date: datetime.datetime, previous_date: datetime.datetime, is_prev: bool
) -> tuple[datetime.datetime, bool]:
    """Add the tzinfo from the previous date to the given date.

    In case the new date is ambiguous, determine the correct date
    based on it being closer to the previous date but still a successor
    (after/before based on `is_prev`).

    In case the date does not exist, jump forward to the next existing date.
    """
    localize = getattr(previous_date.tzinfo, "localize", None)
    if localize is not None:
        # pylint: disable-next=import-outside-toplevel
        import pytz

        try:
            result = localize(date, is_dst=None)
        except pytz.NonExistentTimeError:
            while True:
                date += datetime.timedelta(minutes=1)
                try:
                    result = localize(date, is_dst=None)
                except pytz.NonExistentTimeError:
                    continue
                break
            return result, False
        except pytz.AmbiguousTimeError:
            candidates = [
                localize(date, is_dst=True),
                localize(date, is_dst=False),
            ]
            # Depending on the sign of the zone's DST offset, either
            # interpretation can be the earlier instant, so order by the
            # actual absolute times instead of assuming is_dst ordering.
            candidates.sort(key=lambda value: value.astimezone(UTC_DT))
            if is_prev:
                candidates.reverse()
            for candidate in candidates:
                if _is_successor(candidate, previous_date, is_prev):
                    return candidate, True
            return candidates[-1], True
        return result, True

    result = date.replace(fold=1 if is_prev else 0, tzinfo=previous_date.tzinfo)
    if not datetime_exists(result):
        while not datetime_exists(result):
            result += datetime.timedelta(minutes=1)
        return result, False

    # result is closer to the previous date
    farther = date.replace(fold=0 if is_prev else 1, tzinfo=previous_date.tzinfo)
    # Comparing the UTC offsets in the check for the date being ambiguous.
    if result.utcoffset() != farther.utcoffset():
        # TODO: Check negative DST
        assert (result.astimezone(UTC_DT) > farther.astimezone(UTC_DT)) == is_prev
        if not _is_successor(result, previous_date, is_prev):
            assert _is_successor(farther, previous_date, is_prev)
            result = farther
    return result, True


class CroniterError(ValueError):
    """General top-level Croniter base exception"""


class CroniterBadTypeRangeError(TypeError):
    """."""


class CroniterBadCronError(CroniterError):
    """Syntax, unknown value, or range error within a cron expression"""


class CroniterUnsupportedSyntaxError(CroniterBadCronError):
    """Valid cron syntax, but likely to produce inaccurate results"""

    # Extending CroniterBadCronError, which may be contridatory, but this allows
    # catching both errors with a single exception.  From a user perspective
    # these will likely be handled the same way.


class CroniterBadDateError(CroniterError):
    """Unable to find next/prev timestamp match"""


class CroniterNotAlphaError(CroniterBadCronError):
    """Cron syntax contains an invalid day or month abbreviation"""


class croniter:
    MONTHS_IN_YEAR = 12

    # This helps with expanding `*` fields into `lower-upper` ranges. Each item
    # in this tuple maps to the corresponding field index
    RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6), (0, 59), (1970, 2099))

    ALPHACONV: tuple[dict[str, Union[int, str]], ...] = (
        {},  # 0: min
        {},  # 1: hour
        {"l": "l"},  # 2: dom
        # 3: mon
        copy.deepcopy(M_ALPHAS),
        # 4: dow
        copy.deepcopy(DOW_ALPHAS),
        # 5: second
        {},
        # 6: year
        {},
    )

    LOWMAP: tuple[dict[int, int], ...] = ({}, {}, {0: 1}, {0: 1}, {7: 0}, {}, {})

    LEN_MEANS_ALL = (60, 24, 31, 12, 7, 60, 130)

    def __init__(
        self,
        expr_format: str,
        start_time: Optional[Union[datetime.datetime, float]] = None,
        ret_type: type = float,
        day_or: bool = True,
        max_years_between_matches: Optional[int] = None,
        is_prev: bool = False,
        hash_id: Optional[Union[bytes, str]] = None,
        implement_cron_bug: bool = False,
        second_at_beginning: bool = False,
        expand_from_start_time: bool = False,
    ) -> None:
        self._ret_type = ret_type
        self._day_or = day_or
        self._implement_cron_bug = implement_cron_bug
        self.second_at_beginning = bool(second_at_beginning)
        self._expand_from_start_time = expand_from_start_time

        if hash_id is not None:
            if not isinstance(hash_id, (bytes, str)):
                raise TypeError("hash_id must be bytes or UTF-8 string")
            if not isinstance(hash_id, bytes):
                hash_id = hash_id.encode("UTF-8")

        self._max_years_btw_matches_explicitly_set = max_years_between_matches is not None
        if max_years_between_matches is None:
            max_years_between_matches = 50
        elif isinstance(max_years_between_matches, bool) or not isinstance(
            max_years_between_matches, int
        ):
            # bool subclasses int. int(True) used to become 1, floats were
            # truncated, and numeric strings were parsed by int().
            raise TypeError(
                "max_years_between_matches must be an int >= 1 or None, "
                f"not {type(max_years_between_matches).__name__} "
                f"(got {max_years_between_matches!r})"
            )
        elif max_years_between_matches < 1:
            raise ValueError(
                "max_years_between_matches must be an int >= 1 or None "
                f"(got {max_years_between_matches!r})"
            )
        self._max_years_between_matches = max_years_between_matches

        if start_time is None:
            start_time = time()

        self.tzinfo: Optional[datetime.tzinfo] = None

        self.start_time = 0.0
        self.dst_start_time = 0.0
        self.cur = 0.0
        self.set_current(start_time, force=True)

        self.expanded, self.nth_weekday_of_month, self.expressions, self.nearest_weekday = (
            self._expand(
                expr_format,
                hash_id=hash_id,
                from_timestamp=self.dst_start_time if self._expand_from_start_time else None,
                from_timestamp_tz=self.tzinfo if self._expand_from_start_time else None,
                second_at_beginning=second_at_beginning,
            )
        )
        self.fields = CRON_FIELDS[len(self.expanded)]
        self._is_prev = is_prev

    @classmethod
    def _alphaconv(cls, index, key, expressions):
        try:
            return cls.ALPHACONV[index][key]
        except KeyError:
            raise CroniterNotAlphaError(f"[{' '.join(expressions)}] is not acceptable")

    def get_next(self, ret_type=None, start_time=None, update_current=True):
        return self._get_next(
            ret_type=ret_type, start_time=start_time, is_prev=False, update_current=update_current
        )

    def get_prev(self, ret_type=None, start_time=None, update_current=True):
        return self._get_next(
            ret_type=ret_type, start_time=start_time, is_prev=True, update_current=update_current
        )

    def get_current(self, ret_type=None):
        ret_type = ret_type or self._ret_type
        if issubclass(ret_type, datetime.datetime):
            return self.timestamp_to_datetime(self.cur)
        return self.cur

    def set_current(
        self, start_time: Optional[Union[datetime.datetime, float]], force: bool = True
    ) -> float:
        if (force or (self.cur is None)) and start_time is not None:
            if isinstance(start_time, datetime.datetime):
                self.tzinfo = start_time.tzinfo
                start_time = self.datetime_to_timestamp(start_time)
            elif not isinstance(start_time, numbers.Real):
                raise CroniterBadTypeRangeError(
                    "start_time must be a datetime or a UNIX timestamp (a real number), "
                    f"not {type(start_time).__name__!r}"
                )
            self.start_time = start_time
            self.dst_start_time = start_time
            self.cur = start_time
        return self.cur

    @staticmethod
    def datetime_to_timestamp(d: datetime.datetime) -> float:
        """
        Converts a `datetime` object `d` into a UNIX timestamp.
        """
        return datetime_to_timestamp(d)

    _datetime_to_timestamp = datetime_to_timestamp  # retrocompat

    def timestamp_to_datetime(self, timestamp: float, tzinfo: Any = MARKER) -> datetime.datetime:
        """
        Converts a UNIX `timestamp` into a `datetime` object.
        """
        if tzinfo is MARKER:  # allow to give tzinfo=None even if self.tzinfo is set
            tzinfo = self.tzinfo
        if OVERFLOW32B_MODE:
            # degraded mode to workaround Y2038
            # see https://github.com/python/cpython/issues/101069
            result = EPOCH.replace(tzinfo=None) + datetime.timedelta(seconds=timestamp)
        else:
            result = datetime.datetime.fromtimestamp(timestamp, tz=tzutc()).replace(tzinfo=None)
        if tzinfo:
            result = result.replace(tzinfo=UTC_DT).astimezone(tzinfo)
        return result

    _timestamp_to_datetime = timestamp_to_datetime  # retrocompat

    def _get_next(self, ret_type=None, start_time=None, is_prev=None, update_current=None):
        # The expansion is computed once, from the start time given at construction;
        # a new start_time here would iterate from an anchor out of phase with it.
        if start_time is not None and self._expand_from_start_time:
            raise ValueError(
                "start_time is not supported when using expand_from_start_time = True."
            )
        if update_current is None:
            update_current = True
        self.set_current(start_time, force=True)
        if is_prev is None:
            is_prev = self._is_prev
        self._is_prev = is_prev

        ret_type = ret_type or self._ret_type

        if not issubclass(ret_type, (float, datetime.datetime)):
            raise TypeError("Invalid ret_type, only 'float' or 'datetime' is acceptable.")

        result = self._calc_next(is_prev)
        timestamp = self.datetime_to_timestamp(result)
        if update_current:
            self.cur = timestamp
        if issubclass(ret_type, datetime.datetime):
            return result
        return timestamp

    # iterator protocol, to enable direct use of croniter
    # objects in a loop, like "for dt in croniter("5 0 * * *'): ..."
    # or for combining multiple croniters into single
    # dates feed using 'itertools' module
    def all_next(self, ret_type=None, start_time=None, update_current=None):
        """
        Returns a generator yielding consecutive dates.

        May be used instead of an implicit call to __iter__ whenever a
        non-default `ret_type` needs to be specified.
        """
        # In a Python 3.7+ world:  contextlib.suppress and contextlib.nullcontext could
        # be used instead
        try:
            while True:
                self._is_prev = False
                yield self._get_next(
                    ret_type=ret_type, start_time=start_time, update_current=update_current
                )
                start_time = None
        except CroniterBadDateError:
            if self._max_years_btw_matches_explicitly_set:
                return
            raise

    def all_prev(self, ret_type=None, start_time=None, update_current=None):
        """
        Returns a generator yielding previous dates.
        """
        try:
            while True:
                self._is_prev = True
                yield self._get_next(
                    ret_type=ret_type, start_time=start_time, update_current=update_current
                )
                start_time = None
        except CroniterBadDateError:
            if self._max_years_btw_matches_explicitly_set:
                return
            raise

    def iter(self, *args, **kwargs):
        return (self.all_prev if self._is_prev else self.all_next)(*args, **kwargs)

    def __iter__(self):
        return self

    __next__ = next = _get_next

    def _calc_next(self, is_prev: bool) -> datetime.datetime:
        current = self.timestamp_to_datetime(self.cur)
        expanded = self.expanded[:]
        nth_weekday_of_month = self.nth_weekday_of_month.copy()

        # exception to support day of month and day of week as defined in cron
        #
        # The union split below is only valid while both day fields are clean
        # operands. '#' and 'W' are not carried by the DAY/DOW fields but by
        # nth_weekday_of_month and self.nearest_weekday, so blanking either
        # field leaves that side free of the other restriction: the union then
        # fires it outright and silently drops the sibling field -- '0 0 2w * 3'
        # fired on the 2w day whatever the weekday, '0 0 13 * fri#2' fired on
        # every 2nd Friday whatever the day of month. Such combinations are
        # intersections, the semantics test_issue_k33 pins down (#249), so keep
        # them out of the split entirely and let the single _calc below
        # intersect both restrictions.
        if (
            (expanded[DAY_FIELD][0] != "*" and expanded[DOW_FIELD][0] != "*")
            and self._day_or
            and not nth_weekday_of_month
            and not self.nearest_weekday
        ):
            # If requested, handle a bug in vixie cron/ISC cron where day_of_month and
            # day_of_week form an intersection (AND) instead of a union (OR) if either
            # field is an asterisk or starts with an asterisk (https://crontab.guru/cron-bug.html)
            if self._implement_cron_bug and (
                re_star.match(self.expressions[DAY_FIELD])
                or re_star.match(self.expressions[DOW_FIELD])
            ):
                # To produce a schedule identical to the cron bug, we'll bypass the code
                # that makes a union of DOM and DOW, and instead skip to the code that
                # does an intersect instead
                pass
            else:
                # Under OR semantics an unsatisfiable side -- the 31st in a month
                # that has no 31st, say -- contributes no dates rather than ruling
                # out the expression, so the other side must still be able to
                # match. Only both sides failing means there is no such date.
                bak = expanded[DOW_FIELD]
                expanded[DOW_FIELD] = ["*"]
                try:
                    t1 = self._calc(current, expanded, nth_weekday_of_month, is_prev)
                except CroniterBadDateError:
                    t1 = None
                expanded[DOW_FIELD] = bak
                expanded[DAY_FIELD] = ["*"]

                try:
                    t2 = self._calc(current, expanded, nth_weekday_of_month, is_prev)
                except CroniterBadDateError:
                    t2 = None

                if t1 is None:
                    if t2 is None:
                        raise CroniterBadDateError(
                            "failed to find prev date" if is_prev else "failed to find next date"
                        )
                    return t2
                if t2 is None:
                    return t1
                if is_prev:
                    return t1 if t1 > t2 else t2
                return t1 if t1 < t2 else t2

        return self._calc(current, expanded, nth_weekday_of_month, is_prev)

    def _calc(
        self,
        now: datetime.datetime,
        expanded: list[ExpandedExpression],
        nth_weekday_of_month: dict[int, set[int]],
        is_prev: bool,
    ) -> datetime.datetime:
        # Date arithmetic past datetime.max or before datetime.min fails with
        # a bare OverflowError or ValueError from the datetime/dateutil layer.
        # That is just an exhausted search, so report it the same way as any
        # other unsatisfiable schedule.
        try:
            return self._calc_inner(now, expanded, nth_weekday_of_month, is_prev)
        except CroniterBadDateError:
            raise
        except (OverflowError, ValueError):
            if is_prev:
                raise CroniterBadDateError("failed to find prev date") from None
            raise CroniterBadDateError("failed to find next date") from None

    def _calc_inner(
        self,
        now: datetime.datetime,
        expanded: list[ExpandedExpression],
        nth_weekday_of_month: dict[int, set[int]],
        is_prev: bool,
    ) -> datetime.datetime:
        if is_prev:
            nearest_diff_method = self._get_prev_nearest_diff
            unaware_time = now.replace(tzinfo=None) - datetime.timedelta(microseconds=1)
        else:
            nearest_diff_method = self._get_next_nearest_diff
            if len(expanded) > UNIX_CRON_LEN:
                unaware_time = now.replace(tzinfo=None) + datetime.timedelta(seconds=1)
            else:
                unaware_time = now.replace(tzinfo=None) + datetime.timedelta(minutes=1)
        # Calculate the next cron time in local time a.k.a. timezone unaware time.
        if len(expanded) > UNIX_CRON_LEN:
            unaware_time = unaware_time.replace(microsecond=0)
        else:
            unaware_time = unaware_time.replace(second=0, microsecond=0)

        month = unaware_time.month
        year = current_year = unaware_time.year

        def proc_year(d):
            if len(expanded) == YEAR_CRON_LEN:
                try:
                    expanded[YEAR_FIELD].index("*")
                except ValueError:
                    # use None as range_val to indicate no loop
                    diff_year = nearest_diff_method(d.year, expanded[YEAR_FIELD], None)
                    if diff_year is None:
                        return None, d
                    if diff_year != 0:
                        if is_prev:
                            d = d.replace(
                                year=d.year + diff_year,
                                month=12,
                                day=31,
                                hour=23,
                                minute=59,
                                second=59,
                            )
                        else:
                            d = d.replace(
                                year=d.year + diff_year,
                                month=1,
                                day=1,
                                hour=0,
                                minute=0,
                                second=0,
                            )
                        return True, d
            return False, d

        def proc_month(d):
            try:
                expanded[MONTH_FIELD].index("*")
            except ValueError:
                diff_month = nearest_diff_method(
                    d.month, expanded[MONTH_FIELD], self.MONTHS_IN_YEAR
                )
                reset_day = 1

                if diff_month is not None and diff_month != 0:
                    if is_prev:
                        d = _shift_months(d, diff_month)
                        reset_day = _last_day_of_month(d.year, d.month)
                        d = d.replace(day=reset_day, hour=23, minute=59, second=59)
                    else:
                        month = d.month - 1 + diff_month
                        d = d.replace(
                            year=d.year + month // 12,
                            month=month % 12 + 1,
                            day=reset_day,
                            hour=0,
                            minute=0,
                            second=0,
                        )
                    return True, d
            return False, d

        def proc_day_of_month(d):
            try:
                expanded[DAY_FIELD].index("*")
            except ValueError:
                days = _last_day_of_month(year, month)
                if "l" in expanded[DAY_FIELD] and days == d.day:
                    return False, d

                if is_prev:
                    prev_month = (month - 2) % self.MONTHS_IN_YEAR + 1
                    prev_year = year - 1 if month == 1 else year
                    days_in_prev_month = _last_day_of_month(prev_year, prev_month)
                    diff_day = nearest_diff_method(d.day, expanded[DAY_FIELD], days_in_prev_month)
                else:
                    diff_day = nearest_diff_method(d.day, expanded[DAY_FIELD], days)

                if diff_day is not None and diff_day != 0:
                    if is_prev:
                        d = (d + datetime.timedelta(days=diff_day)).replace(
                            hour=23, minute=59, second=59
                        )
                    else:
                        d = (d + datetime.timedelta(days=diff_day)).replace(
                            hour=0, minute=0, second=0
                        )
                    return True, d
            return False, d

        def proc_day_of_week(d):
            try:
                expanded[DOW_FIELD].index("*")
            except ValueError:
                diff_day_of_week = nearest_diff_method(d.isoweekday() % 7, expanded[DOW_FIELD], 7)
                if diff_day_of_week is not None and diff_day_of_week != 0:
                    if is_prev:
                        d = (d + datetime.timedelta(days=diff_day_of_week)).replace(
                            hour=23, minute=59, second=59
                        )
                    else:
                        d = (d + datetime.timedelta(days=diff_day_of_week)).replace(
                            hour=0, minute=0, second=0
                        )
                    return True, d
            return False, d

        def proc_day_of_week_nth(d):
            if "*" in nth_weekday_of_month:
                s = nth_weekday_of_month["*"]
                for i in range(0, 7):
                    if i in nth_weekday_of_month:
                        nth_weekday_of_month[i].update(s)
                    else:
                        nth_weekday_of_month[i] = s
                del nth_weekday_of_month["*"]

            candidates = []
            for wday, nth in nth_weekday_of_month.items():
                c = self._get_nth_weekday_of_month(d.year, d.month, wday)
                for n in nth:
                    if n == "l":
                        candidate = c[-1]
                    elif len(c) < n:
                        continue
                    else:
                        candidate = c[n - 1]
                    if (is_prev and candidate <= d.day) or (not is_prev and d.day <= candidate):
                        candidates.append(candidate)

            if not candidates:
                if is_prev:
                    d = (d - datetime.timedelta(days=d.day)).replace(hour=23, minute=59, second=59)
                else:
                    days = _last_day_of_month(year, month)
                    d = (d + datetime.timedelta(days=(days - d.day + 1))).replace(
                        hour=0, minute=0, second=0
                    )
                return True, d

            candidates.sort()
            diff_day = (candidates[-1] if is_prev else candidates[0]) - d.day
            if diff_day != 0:
                if is_prev:
                    d = (d + datetime.timedelta(days=diff_day)).replace(
                        hour=23, minute=59, second=59
                    )
                else:
                    d = (d + datetime.timedelta(days=diff_day)).replace(hour=0, minute=0, second=0)
                return True, d
            return False, d

        def proc_nearest_weekday(d):
            """Process W (nearest weekday) day-of-month entries."""
            candidates = []
            for w_day in self.nearest_weekday:
                candidate = self._get_nearest_weekday(d.year, d.month, w_day)
                if (is_prev and candidate <= d.day) or (not is_prev and d.day <= candidate):
                    candidates.append(candidate)

            if not candidates:
                if is_prev:
                    d = (d - datetime.timedelta(days=d.day)).replace(hour=23, minute=59, second=59)
                else:
                    days = _last_day_of_month(year, month)
                    d = (d + datetime.timedelta(days=(days - d.day + 1))).replace(
                        hour=0, minute=0, second=0
                    )
                return True, d

            candidates.sort()
            diff_day = (candidates[-1] if is_prev else candidates[0]) - d.day
            if diff_day != 0:
                if is_prev:
                    d = (d + datetime.timedelta(days=diff_day)).replace(
                        hour=23, minute=59, second=59
                    )
                else:
                    d = (d + datetime.timedelta(days=diff_day)).replace(hour=0, minute=0, second=0)
                return True, d
            return False, d

        def proc_hour(d):
            try:
                expanded[HOUR_FIELD].index("*")
            except ValueError:
                diff_hour = nearest_diff_method(d.hour, expanded[HOUR_FIELD], 24)
                if diff_hour is not None and diff_hour != 0:
                    if is_prev:
                        d = (d + datetime.timedelta(hours=diff_hour)).replace(minute=59, second=59)
                    else:
                        d = (d + datetime.timedelta(hours=diff_hour)).replace(minute=0, second=0)
                    return True, d
            return False, d

        def proc_minute(d):
            try:
                expanded[MINUTE_FIELD].index("*")
            except ValueError:
                diff_min = nearest_diff_method(d.minute, expanded[MINUTE_FIELD], 60)
                if diff_min is not None and diff_min != 0:
                    if is_prev:
                        d = (d + datetime.timedelta(minutes=diff_min)).replace(second=59)
                    else:
                        d = (d + datetime.timedelta(minutes=diff_min)).replace(second=0)
                    return True, d
            return False, d

        def proc_second(d):
            if len(expanded) > UNIX_CRON_LEN:
                try:
                    expanded[SECOND_FIELD].index("*")
                except ValueError:
                    diff_sec = nearest_diff_method(d.second, expanded[SECOND_FIELD], 60)
                    if diff_sec is not None and diff_sec != 0:
                        d = d + datetime.timedelta(seconds=diff_sec)
                        return True, d
            else:
                d = d.replace(second=0)
            return False, d

        procs = [
            proc_year,
            proc_month,
            (proc_nearest_weekday if self.nearest_weekday else proc_day_of_month),
            (proc_day_of_week_nth if nth_weekday_of_month else proc_day_of_week),
            proc_hour,
            proc_minute,
            proc_second,
        ]

        while abs(year - current_year) <= self._max_years_between_matches:
            next = False
            stop = False
            for proc in procs:
                (changed, unaware_time) = proc(unaware_time)
                # `None` can be set mostly for year processing
                # so please see proc_year / _get_prev_nearest_diff / _get_next_nearest_diff
                if changed is None:
                    stop = True
                    break
                if changed:
                    month, year = unaware_time.month, unaware_time.year
                    next = True
                    break
            if stop:
                break
            if next:
                continue

            unaware_time = unaware_time.replace(microsecond=0)
            if now.tzinfo is None:
                return unaware_time

            # Add timezone information back and handle DST changes
            aware_time, exists = _add_tzinfo(unaware_time, now, is_prev)

            if not exists and (
                not _is_successor(aware_time, now, is_prev) or "*" in expanded[HOUR_FIELD]
            ):
                # The calculated local date does not exist and moving the time forward
                # to the next valid time isn't the correct solution. Search for the
                # next matching cron time that exists.
                while not exists:
                    unaware_time = self._calc(
                        unaware_time, expanded, nth_weekday_of_month, is_prev
                    )
                    aware_time, exists = _add_tzinfo(unaware_time, now, is_prev)

            offset_delta = _timezone_delta(now, aware_time)
            if not offset_delta:
                # There was no DST change.
                return aware_time

            # There was a DST change. So check if there is a alternative cron time
            # for the other UTC offset.
            alternative_unaware_time = now.replace(tzinfo=None) + offset_delta
            while True:
                alternative_unaware_time = self._calc(
                    alternative_unaware_time, expanded, nth_weekday_of_month, is_prev
                )
                alternative_aware_time, exists = _add_tzinfo(
                    alternative_unaware_time, now, is_prev
                )

                if not exists:
                    # The alternative crossed a DST gap and was shifted forward to
                    # the next existing wall clock. Such a manufactured time is not
                    # a fire time the expression names, so keep the regular
                    # candidate instead.
                    return aware_time

                if _is_successor(alternative_aware_time, now, is_prev):
                    break

                # The alternative time is an ancestor of now. That does not end
                # the search: the wall clocks between `now + offset_delta` and
                # the start of the repeated range of a DST fold still map to the
                # old UTC offset. Only a one-hour fold that starts at a full hour
                # hides this, so zones such as Australia/Lord_Howe (30 minutes),
                # Pacific/Chatham (02:45-03:44) and Antarctica/Troll (two hours)
                # lost their second pass. Keep searching until the alternative
                # passes the regular candidate.
                if is_prev:
                    passed = alternative_unaware_time <= unaware_time
                else:
                    passed = alternative_unaware_time >= unaware_time
                if passed:
                    return aware_time

            if _is_successor(aware_time, alternative_aware_time, is_prev):
                return alternative_aware_time

            return aware_time

        if is_prev:
            raise CroniterBadDateError("failed to find prev date")
        raise CroniterBadDateError("failed to find next date")

    @staticmethod
    def _get_next_nearest_diff(x, to_check, range_val):
        """
        `range_val` is the range of a field.
        If no available time, we can move to next loop(like next month).
        `range_val` can also be set to `None` to indicate that there is no loop.
        ( Currently, should only used for `year` field )
        """
        for i, d in enumerate(to_check):
            if range_val is not None:
                if d == "l":
                    # if 'l' then it is the last day of month
                    # => its value of range_val
                    d = range_val
                elif d > range_val:
                    continue
            if d >= x:
                return d - x
        # When range_val is None and x not exists in to_check,
        # `None` will be returned to suggest no more available time
        if range_val is None:
            return None
        return to_check[0] - x + range_val

    @staticmethod
    def _get_prev_nearest_diff(x, to_check, range_val):
        """
        `range_val` is the range of a field.
        If no available time, we can move to previous loop(like previous month).
        Range_val can also be set to `None` to indicate that there is no loop.
        ( Currently should only used for `year` field )
        """
        candidates = to_check[:]
        candidates.reverse()
        for d in candidates:
            if d != "l" and d <= x:
                return d - x
        if "l" in candidates:
            return -x
        # When range_val is None and x not exists in to_check,
        # `None` will be returned to suggest no more available time
        if range_val is None:
            return None
        candidate = candidates[0]
        for c in candidates:
            # fixed: c < range_val
            # this code will reject all 31 day of month, 12 month, 59 second,
            # 23 hour and so on.
            # if candidates has just a element, this will not harmful.
            # but candidates have multiple elements, then values equal to
            # range_val will rejected.
            if c <= range_val:
                candidate = c
                break
        # fix crontab "0 6 30 3 *" condidates only a element, then get_prev error
        # return 2021-03-02 06:00:00
        if candidate > range_val:
            return -range_val
        return candidate - x - range_val

    @staticmethod
    def _get_nth_weekday_of_month(year: int, month: int, day_of_week: int) -> tuple[int, ...]:
        """For a given year/month return a list of days in nth-day-of-month order.
        The last weekday of the month is always [-1].
        """
        weekday = (day_of_week + 6) % 7  # cron day-of-week -> datetime weekday
        first = 1 + (weekday - datetime.date(year, month, 1).weekday()) % 7
        return tuple(range(first, _last_day_of_month(year, month) + 1, 7))

    @staticmethod
    def _get_nearest_weekday(year, month, day):
        """Get the nearest weekday (Mon-Fri) to the given day in the given month.

        Rules:
        - If the day is a weekday, return it.
        - If Saturday, return Friday (day-1), unless that crosses into previous month,
          then return Monday (day+2).
        - If Sunday, return Monday (day+1), unless that crosses into next month,
          then return Friday (day-2).
        """
        last_day = _last_day_of_month(year, month)
        day = min(day, last_day)
        weekday = calendar.weekday(year, month, day)  # 0=Mon, 6=Sun
        if weekday < 5:  # Mon-Fri
            return day
        if weekday == 5:  # Saturday
            if day > 1:
                return day - 1  # Friday
            else:
                return day + 2  # Monday (1st is Sat, so 3rd is Mon)
        # Sunday
        if day < last_day:
            return day + 1  # Monday
        else:
            return day - 2  # Friday (last day is Sun, go back to Fri)

    @classmethod
    def value_alias(cls, val, field_index, len_expressions=UNIX_CRON_LEN):
        if isinstance(len_expressions, (list, dict, tuple, set)):
            len_expressions = len(len_expressions)
        if val in cls.LOWMAP[field_index] and not (
            # do not support 0 as a month either for classical 5 fields cron,
            # 6fields second repeat form or 7 fields year form
            # but still let conversion happen if day field is shifted
            (field_index in [DAY_FIELD, MONTH_FIELD] and len_expressions == UNIX_CRON_LEN)
            or (field_index in [DAY_FIELD, MONTH_FIELD] and len_expressions == SECOND_CRON_LEN)
            or (field_index in [DAY_FIELD, MONTH_FIELD] and len_expressions == YEAR_CRON_LEN)
        ):
            val = cls.LOWMAP[field_index][val]
        return val

    # Maximum days in each month (non-leap year for Feb)
    DAYS_IN_MONTH = {
        1: 31,
        2: 28,
        3: 31,
        4: 30,
        5: 31,
        6: 30,
        7: 31,
        8: 31,
        9: 30,
        10: 31,
        11: 30,
        12: 31,
    }

    @classmethod
    def _expand(
        cls,
        expr_format,
        hash_id=None,
        second_at_beginning=False,
        from_timestamp=None,
        from_timestamp_tz=None,
        strict=False,
        strict_year=None,
        day_or=True,
    ):
        if not isinstance(expr_format, str):
            raise CroniterBadTypeRangeError(
                f"expr_format must be a str, not {type(expr_format).__name__!r}"
            )
        # Normalize hash_id the same way __init__ and is_valid do: every
        # entry point (constructor, expand, is_valid) funnels through here,
        # so a str hash_id must be encoded -- not rejected by crc32 -- and
        # other types must get the library's own TypeError message.
        if hash_id is not None:
            if not isinstance(hash_id, (bytes, str)):
                raise TypeError("hash_id must be bytes or UTF-8 string")
            if not isinstance(hash_id, bytes):
                hash_id = hash_id.encode("UTF-8")
        # Split the expression in components, and normalize L -> l, MON -> mon,
        # etc. Keep expr_format untouched so we can use it in the exception
        # messages.
        expr_aliases = {
            "@midnight": ("0 0 * * *", "h h(0-2) * * * h"),
            "@hourly": ("0 * * * *", "h * * * * h"),
            "@daily": ("0 0 * * *", "h h * * * h"),
            "@weekly": ("0 0 * * 0", "h h * * h h"),
            # The hashed day of month is drawn from 1-28, as in Jenkins, so
            # the schedule fires in every month: a bare "h" there draws
            # 1-31, which makes "@monthly" skip short months and can make
            # "@yearly" name a date that never occurs (31 November,
            # 30 February) and raise CroniterBadDateError instead of firing.
            "@monthly": ("0 0 1 * *", "h h h(1-28) * * h"),
            "@yearly": ("0 0 1 1 *", "h h h(1-28) h * h"),
            "@annually": ("0 0 1 1 *", "h h h(1-28) h * h"),
        }

        efl = expr_format.lower()
        hash_id_expr = 1 if hash_id is not None else 0
        try:
            efl = expr_aliases[efl][hash_id_expr]
        except KeyError:
            pass
        else:
            # The hashed expansions put seconds in the 6th field. That is our
            # spelling, not the caller's, so second_at_beginning does not apply.
            second_at_beginning = False

        expressions = field_re.findall(efl)

        if len(expressions) not in VALID_LEN_EXPRESSION:
            raise CroniterBadCronError(
                "Exactly 5, 6 or 7 columns has to be specified for iterator expression."
            )

        if len(expressions) > UNIX_CRON_LEN and second_at_beginning:
            # move second to it's own(6th) field to process by same logical
            expressions.insert(SECOND_FIELD, expressions.pop(0))

        expanded = []
        nth_weekday_of_month = {}
        nearest_weekday = set()
        dow_literals = set()

        for field_index, expr in enumerate(expressions):
            for expanderid, expander in EXPANDERS.items():
                expr = expander(cls).expand(
                    efl, field_index, expr, hash_id=hash_id, from_timestamp=from_timestamp
                )

            if "?" in expr:
                if expr != "?":
                    raise CroniterBadCronError(
                        f"[{expr_format}] is not acceptable."
                        f" Question mark can not used with other characters"
                    )
                if field_index not in [DAY_FIELD, DOW_FIELD]:
                    raise CroniterBadCronError(
                        f"[{expr_format}] is not acceptable. "
                        f"Question mark can only used in day_of_month or day_of_week"
                    )
                # currently just trade `?` as `*`
                expr = "*"

            e_list = expr.split(",")
            res = []
            seen = set()

            while len(e_list) > 0:
                e = e_list.pop()
                nth = None

                # Plain numbers, and the ints that a range expansion below adds,
                # need only the alias and the bounds checks. A bare "*" needs no
                # parsing at all.
                if isinstance(e, int) or (e.isascii() and e.isdigit()):
                    # ``int()`` refuses a decimal string longer than
                    # ``sys.get_int_max_str_digits()`` (4300 digits by default) and
                    # raises a plain ValueError for it. A number that long is out of
                    # the field whatever it says, so report it the way the field does
                    # rather than let CPython's error reach the caller.
                    try:
                        t = cls.value_alias(int(e), field_index, expressions)
                        in_field = cls.RANGES[field_index][0] <= t <= cls.RANGES[field_index][1]
                    except ValueError:
                        in_field = False
                    if not in_field:
                        raise CroniterBadCronError(
                            f"[{expr_format}] is not acceptable, out of range"
                        )
                    res.append(t)
                    if field_index == DOW_FIELD:
                        # A plain weekday is a literal, which the same-weekday
                        # literal and '#'/'L' mix check further down needs.
                        dow_literals.add(t)
                    continue
                if e == "*":
                    res.append(e)
                    continue

                if field_index == DOW_FIELD:
                    # Handle special case in the dow expression: 2#3, l3
                    special_dow_rem = special_dow_re.match(str(e))
                    if special_dow_rem:
                        g = special_dow_rem.groupdict()
                        he, last = g.get("he", ""), g.get("last", "")
                        if he:
                            e = he
                            try:
                                nth = int(last)
                            except ValueError:
                                nth = None
                            # A plain check, not an assert: ``python -O`` strips
                            # asserts, which let ``1#0`` and ``1#7`` through.
                            if nth is None or not 1 <= nth <= 5:
                                raise CroniterBadCronError(
                                    f"[{expr_format}] is not acceptable."
                                    f" Invalid day_of_week value: '{last}'"
                                )
                        elif last:
                            e = last
                            nth = g["pre"]  # 'l'

                if field_index == DAY_FIELD:
                    # Handle W (nearest weekday) in day-of-month: 15w, w15
                    w_match = nearest_weekday_re.match(str(e))
                    if w_match:
                        w_value = w_match.group(1) or w_match.group(2)
                        try:
                            w_day = int(w_value)
                        except ValueError:
                            # Too long for int() to parse, so out of range.
                            w_day = 0
                        if w_day < 1 or w_day > 31:
                            raise CroniterBadCronError(
                                f"[{expr_format}] is not acceptable,"
                                f" nearest weekday day value '{w_value}' out of range"
                            )
                        if len(e_list) > 0 or len(res) > 0:
                            raise CroniterBadCronError(
                                f"[{expr_format}] is not acceptable."
                                f" 'W' can only be used with a single day value,"
                                f" not in a list or range"
                            )
                        nearest_weekday.add(w_day)
                        res.append(w_day)
                        continue

                # Before matching step_search_re, normalize "*" to "{min}-{max}".
                # Example: in the minute field, "*/5" normalizes to "0-59/5"
                t = star_step_re.sub(
                    r"%d-%d\1" % (cls.RANGES[field_index][0], cls.RANGES[field_index][1]),
                    str(e),
                )
                m = step_search_re.search(t)

                # "{start}/{step}" is its own shape, not a range. It is normalized
                # below to "{start}-{max}/{step}" so that one regex parses both, but
                # the two must not be conflated afterwards: "Jan-Jan" is an explicit
                # equal range that croniter deliberately expands to the whole cycle,
                # whereas "DEC/3" is a start with a step and denotes just [DEC].
                start_with_step = False
                if not m:
                    # Before matching step_search_re,
                    # normalize "{start}/{step}" to "{start}-{max}/{step}".
                    # Example: in the minute field, "10/5" normalizes to "10-59/5"
                    t = start_step_re.sub(r"\1-%d/\2" % (cls.RANGES[field_index][1]), str(e))
                    m = step_search_re.search(t)
                    start_with_step = bool(m)

                if m:
                    # early abort if low/high are out of bounds
                    (low, high, step) = m.group(1), m.group(2), m.group(4) or 1
                    # A day-of-month "{start}-l" is rewritten to "{start}-31" here, so
                    # at day 31 its two bounds collide although no equal range was
                    # written. Remember that, the way "{start}/{step}" is remembered
                    # below, so the widening further down leaves the token alone.
                    high_is_last_day = field_index == DAY_FIELD and high == "l"
                    if high_is_last_day:
                        high = "31"

                    if not only_int_re.search(low):
                        low = str(cls._alphaconv(field_index, low, expressions))

                    if not only_int_re.search(high):
                        high = str(cls._alphaconv(field_index, high, expressions))

                    # normally, it's already guarded by the RE that should not accept
                    # not-int values.
                    if not only_int_re.search(str(step)):
                        raise CroniterBadCronError(
                            f"[{expr_format}] step '{step}'"
                            f" in field {field_index} is not acceptable"
                        )
                    try:
                        step = int(step)
                    except ValueError:
                        # Too long for int() to parse, so not a usable step.
                        step = 0
                    if step == 0:
                        raise CroniterBadCronError(
                            f"[{expr_format}] step '{m.group(4)}'"
                            f" in field {field_index} is not acceptable"
                        )

                    for band in low, high:
                        if not only_int_re.search(str(band)):
                            raise CroniterBadCronError(
                                f"[{expr_format}] bands '{low}-{high}'"
                                f" in field {field_index} are not acceptable"
                            )

                    try:
                        low, high = (
                            cls.value_alias(int(_val), field_index, expressions)
                            for _val in (low, high)
                        )
                    except ValueError:
                        raise CroniterBadCronError(
                            f"[{expr_format}] bands '{low}-{high}'"
                            f" in field {field_index} are not acceptable"
                        ) from None

                    # Check the low end too: an equal range is widened to the whole
                    # field and a reversed one skips its high end below, so neither
                    # bound is otherwise re-checked ("0-0" and "6-0" as months).
                    field_min, field_max = cls.RANGES[field_index]
                    if min(low, high) < field_min or max(low, high) > field_max:
                        raise CroniterBadCronError(f"{expr_format} is out of bands")

                    # "{start}/{step}" normalizes to "{start}-{max}/{step}", so when
                    # the start IS the field maximum the two bounds collide and the
                    # token becomes indistinguishable from an explicitly written equal
                    # range. That is the whole bug: "59/15" was read the way "Jan-Jan"
                    # is -- the whole cycle -- and so fired at :00/:15/:30/:45 instead
                    # of :59. Recognising the collision here is what keeps the two
                    # apart, both in the widening just below and in the range built
                    # further down.
                    #
                    # Deliberately ``low == high`` and not the wider ``low + step >
                    # high``. Only the collision is a false equal range: a token whose
                    # step merely overshoots its range -- "50-51/15" -- still describes
                    # a cycle, and re-basing must stay free to supply its phase.
                    #
                    # The day-of-month "{start}-l" rewrite above collides the same way,
                    # and is kept apart here for the same reason: "31-l" is the 31st,
                    # not every day of the month.
                    start_at_field_max = (start_with_step or high_is_last_day) and low == high

                    # An equal range that was *written* as one -- "Jan-Jan", "Sun-Sun"
                    # -- means the whole cycle, so widen it to the field's own bounds
                    # here rather than in a branch further down. Widening it before
                    # re-basing is what makes the two spellings of one schedule agree:
                    # "1-1/3" and "*/3" are the same expression, and both now take the
                    # phase of their cycle from ``start_time``.
                    #
                    # ``start_with_step`` and ``high_is_last_day`` are load-bearing:
                    # "{start}/{step}" normalizes to "{start}-{max}/{step}" and a
                    # day-of-month "{start}-l" to "{start}-31", so at the field maximum
                    # the bounds of either collide without the user having written an
                    # equal range at all. That is #246's bug, and widening "59/15" or
                    # "31-l" back to the whole field here would reintroduce it.
                    if (
                        low == high
                        and not start_with_step
                        and not high_is_last_day
                        and field_index != YEAR_FIELD
                    ):
                        low, high = cls.RANGES[field_index]

                    # ``from_timestamp`` re-bases the start of a *cycle* on the start
                    # time. A single point has no cycle to re-base: "59/15" is minute
                    # 59, not a cycle starting there. (The bounds test below rejects it
                    # anyway, since the only phase inside ``low == high`` is ``low``
                    # itself; skipping the work here says so outright.)
                    if from_timestamp is not None and not start_at_field_max:
                        # Re-basing supplies the *phase* of the cycle, not its bounds:
                        # take the first value of that phase lying inside the range the
                        # expression declares. From a start at minute 7, "10-50/15" is
                        # 22,37 -- not 7,22,37, which fires below its own lower bound.
                        # If no value of the phase fits, the expression is honoured as
                        # written, so an expansion can never come out empty. Note that
                        # a re-phased range can hold fewer periods than the one it
                        # replaces -- "10-20/7" is 10,17 by default but 14 alone from
                        # a start at minute 7 -- which is inherent to re-phasing inside
                        # a bounded window, not a value being dropped.
                        phase = cls._get_low_from_current_date_number(
                            field_index, int(step), int(from_timestamp), from_timestamp_tz
                        )
                        if phase < low:
                            phase += -(-(low - phase) // step) * step
                        # This one test is what keeps re-basing honest, and it covers
                        # the wrapping ranges (Apr-Jan, Sat-Sun) too: there ``high``
                        # lies below ``low``, no phase can satisfy it, and the range is
                        # left as written rather than silently unwrapped. Its lower
                        # half restates what the advance above already guarantees; it
                        # is written out so the test reads as the range check it is.
                        if low <= phase <= high:
                            low = phase

                    # Handle when the second bound of the range is in backtracking order:
                    # eg: X-Sun or X-7 (Sat-Sun) in DOW, or X-Jan (Apr-Jan) in MONTH
                    if start_at_field_max:
                        rng = [low]
                    elif low > high:
                        if field_index == YEAR_FIELD:
                            raise CroniterBadCronError(
                                f"[{expr_format}] is not acceptable, year range {low}-{high} is reversed"
                            )
                        whole_field_range = list(
                            range(cls.RANGES[field_index][0], cls.RANGES[field_index][1] + 1, 1)
                        )
                        # Add FirstBound -> ENDRANGE, respecting step
                        rng = list(range(low, cls.RANGES[field_index][1] + 1, step))
                        # Then 0 -> SecondBound, but skipping n first occurences according to step
                        # EG to respect such expressions : Apr-Jan/3
                        to_skip = 0
                        if rng:
                            already_skipped = list(reversed(whole_field_range)).index(rng[-1])
                            curpos = whole_field_range.index(rng[-1])
                            if ((curpos + step) > len(whole_field_range)) and (
                                already_skipped < step
                            ):
                                to_skip = step - already_skipped - 1
                        rng += list(range(cls.RANGES[field_index][0] + to_skip, high + 1, step))
                    else:
                        try:
                            rng = list(range(low, high + 1, step))
                        except ValueError as exc:
                            raise CroniterBadCronError(f"invalid range: {exc}")

                    if field_index == DOW_FIELD and nth and nth != "l":
                        rng = [f"{item}#{nth}" for item in rng]
                    e_list += [a for a in rng if a not in seen]
                    seen.update(rng)
                else:
                    if t.startswith("-"):
                        raise CroniterBadCronError(
                            f"[{expr_format}] is not acceptable, negative numbers not allowed"
                        )
                    if not star_or_int_re.search(t):
                        t = cls._alphaconv(field_index, t, expressions)

                    try:
                        t = int(t)
                    except ValueError:
                        pass

                    t = cls.value_alias(t, field_index, expressions)

                    if t not in ["*", "l"] and (
                        int(t) < cls.RANGES[field_index][0] or int(t) > cls.RANGES[field_index][1]
                    ):
                        raise CroniterBadCronError(
                            f"[{expr_format}] is not acceptable, out of range"
                        )

                    res.append(t)

                    if field_index == DOW_FIELD and nth:
                        if t not in nth_weekday_of_month:
                            nth_weekday_of_month[t] = set()
                        nth_weekday_of_month[t].add(nth)
                    elif field_index == DOW_FIELD and t != "*":
                        dow_literals.add(t)

            res = set(res)
            res = sorted(res, key=lambda i: f"{i:02}" if isinstance(i, int) else i)
            # "l" is not one of the field's values, so it must not count towards
            # them: "2-31,L" has 31 entries but does not cover day 1.
            if len(res) == cls.LEN_MEANS_ALL[field_index] and "l" not in res:
                # A step like "*/5" contains "*" but is a restricted field, not the
                # unconstrained wildcard.
                if (field_index == DAY_FIELD and expressions[DOW_FIELD] != "*") or (
                    field_index == DOW_FIELD and expressions[DAY_FIELD] != "*"
                ):
                    pass
                else:
                    res = ["*"]

            expanded.append(["*"] if (len(res) == 1 and res[0] == "*") else res)

        # Check to make sure the dow combo in use is supported
        if nth_weekday_of_month:
            dow_expanded_set = set(expanded[DOW_FIELD])
            dow_expanded_set = dow_expanded_set.difference(nth_weekday_of_month.keys())
            dow_expanded_set.discard("*")
            # A literal weekday that also has a '#n' or 'L' entry ("5,5#3") is removed
            # by the difference above, and the nth entry then replaces it: the
            # schedule fires on the 3rd Friday only. Reject it like "5,6#3".
            if len(dow_literals) != cls.LEN_MEANS_ALL[DOW_FIELD]:
                dow_expanded_set |= dow_literals & nth_weekday_of_month.keys()
            # Skip: if it's all weeks instead of wildcard
            if dow_expanded_set and len(set(expanded[DOW_FIELD])) != cls.LEN_MEANS_ALL[DOW_FIELD]:
                raise CroniterUnsupportedSyntaxError(
                    f"day-of-week field does not support mixing literal values and nth"
                    f" day of week syntax.  Cron: '{expr_format}'"
                    f"    dow={dow_expanded_set} vs nth={nth_weekday_of_month}"
                )

        if strict:
            # Cross-validate day-of-month against month (and optionally year)
            # to reject impossible combinations like "0 0 31 2 *" (Feb 31st).
            days = expanded[DAY_FIELD]
            months = expanded[MONTH_FIELD]
            # Only a literal day-of-month can name a day a month is too short for.
            # "l" is the month's own last day, and a "W" day is clamped to it, so a
            # field holding either always resolves, whatever the month.
            # A restricted plain day-of-week also rescues the expression: under
            # the default day_or=True semantics it is unioned with day-of-month
            # (see _calc_next), so "0 0 31 2 1" fires on February Mondays even
            # though February has no 31st. The "#" and "L" weekday forms are
            # excluded because they intersect with day-of-month instead, so an
            # impossible day-of-month still rules those expressions out. With
            # day_or=False both fields must hold, so nothing is rescued.
            dow_rescues = day_or and expanded[DOW_FIELD] != ["*"] and not nth_weekday_of_month
            if "l" not in days and days != ["*"] and months != ["*"] and not dow_rescues:
                int_days = [d for d in days if isinstance(d, int) and d not in nearest_weekday]
                int_months = [m for m in months if isinstance(m, int)]
                if int_days and int_months:
                    # Determine max days per month, accounting for leap years
                    days_in_month = dict(cls.DAYS_IN_MONTH)
                    if 2 in int_months:
                        has_leap_year = True  # assume possible by default
                        if strict_year is not None:
                            # Year explicitly provided as parameter
                            if isinstance(strict_year, int):
                                has_leap_year = calendar.isleap(strict_year)
                            else:
                                has_leap_year = any(calendar.isleap(y) for y in strict_year)
                        elif len(expanded) > YEAR_FIELD:
                            years = expanded[YEAR_FIELD]
                            if years != ["*"]:
                                int_years = [y for y in years if isinstance(y, int)]
                                if int_years:
                                    has_leap_year = any(calendar.isleap(y) for y in int_years)
                        if has_leap_year:
                            days_in_month[2] = 29
                    min_day = min(int_days)
                    max_possible = max(days_in_month[m] for m in int_months)
                    if min_day > max_possible:
                        raise CroniterBadCronError(
                            f"[{expr_format}] is not acceptable. Day(s) {int_days}"
                            f" can never occur in month(s) {int_months}"
                        )

            # The "#" / "L" weekday forms and a "W" day-of-month intersect with
            # the sibling day field instead of unioning with it, so a combination
            # can be unsatisfiable even though each field is in range on its own:
            # the last Friday of a month is never in days 1-7 ("0 0 1-7 * L5"),
            # and the nearest weekday to the 15th is never the last Monday
            # ("0 0 15W * L1"). A "#" form can also name a weekday occurrence the
            # named month and year do not have ("0 0 * 2 1#5 0 2023"). Strict
            # validation is the caller asking whether the schedule can ever
            # fire, so check that a candidate day actually exists. Without a
            # year restriction the Gregorian calendar repeats every 400 years,
            # which bounds the search; a year field or strict_year narrows it
            # to the years named there, as in the February check above.
            if nth_weekday_of_month or (nearest_weekday and expanded[DOW_FIELD] != ["*"]):
                if strict_year is not None:
                    search_years = (
                        [strict_year] if isinstance(strict_year, int) else list(strict_year)
                    )
                elif len(expanded) > YEAR_FIELD and expanded[YEAR_FIELD] != ["*"]:
                    search_years = [y for y in expanded[YEAR_FIELD] if isinstance(y, int)]
                else:
                    search_years = range(2000, 2400)
                search_months = (
                    range(1, 13)
                    if months == ["*"]
                    else [m for m in months if isinstance(m, int)]
                )
                found = False
                for year in search_years:
                    if isinstance(year, bool) or not isinstance(year, int):
                        raise TypeError(
                            "strict_year must be an int or an iterable of ints, "
                            f"not {type(year).__name__!r}"
                        )
                    for month in search_months:
                        last_day = _last_day_of_month(year, month)
                        if nth_weekday_of_month:
                            candidates = set()
                            for weekday, nth_values in nth_weekday_of_month.items():
                                occurrences = cls._get_nth_weekday_of_month(year, month, weekday)
                                for nth in nth_values:
                                    if nth == "l":
                                        candidates.add(occurrences[-1])
                                    elif nth <= len(occurrences):
                                        candidates.add(occurrences[nth - 1])
                            for day in candidates:
                                if nearest_weekday:
                                    found = day == cls._get_nearest_weekday(
                                        year, month, next(iter(nearest_weekday))
                                    )
                                elif days == ["*"]:
                                    found = True
                                else:
                                    found = day in days or ("l" in days and day == last_day)
                                if found:
                                    break
                        else:
                            # A "W" day against a plain day-of-week: the clamped
                            # nearest weekday either falls on a named weekday in
                            # some searched month or it never does.
                            day = cls._get_nearest_weekday(
                                year, month, next(iter(nearest_weekday))
                            )
                            weekday = (calendar.weekday(year, month, day) + 1) % 7
                            found = weekday in expanded[DOW_FIELD]
                        if found:
                            break
                    if found:
                        break
                if not found:
                    raise CroniterBadCronError(
                        f"[{expr_format}] is not acceptable. The day-of-month and "
                        "day-of-week combination can never occur in the named "
                        "month(s) and year(s)"
                    )

        return expanded, nth_weekday_of_month, expressions, nearest_weekday

    @classmethod
    def expand(
        cls,
        expr_format: str,
        hash_id: Optional[Union[bytes, str]] = None,
        second_at_beginning: bool = False,
        from_timestamp: Optional[float] = None,
        from_timestamp_tz: Optional[datetime.tzinfo] = None,
        strict: bool = False,
        strict_year: Optional[Union[int, list[int]]] = None,
        day_or: bool = True,
    ) -> tuple[list[ExpandedExpression], dict[int, set[int]]]:
        """
        Expand a cron expression format into a noramlized format of
        list[list[int | 'l' | '*']]. The first list representing each element
        of the epxression, and each sub-list representing the allowed values
        for that expression component.

        A tuple is returned, the first value being the expanded epxression
        list, and the second being a `nth_weekday_of_month` mapping.

        Examples:

        # Every minute
        >>> croniter.expand('* * * * *')
        ([['*'], ['*'], ['*'], ['*'], ['*']], {})

        # On the hour
        >>> croniter.expand('0 0 * * *')
        ([[0], [0], ['*'], ['*'], ['*']], {})

        # Hours 0-5 and 10 monday through friday
        >>> croniter.expand('0-5,10 * * * mon-fri')
        ([[0, 1, 2, 3, 4, 5, 10], ['*'], ['*'], ['*'], [1, 2, 3, 4, 5]], {})

        Note that some special values such as nth day of week are expanded to a
        special mapping format for later processing:

        # Every minute on the 3rd tuesday of the month
        >>> croniter.expand('* * * * 2#3')
        ([['*'], ['*'], ['*'], ['*'], [2]], {2: {3}})

        # Every hour on the last day of the month
        >>> croniter.expand('0 * l * *')
        ([[0], ['*'], ['l'], ['*'], ['*']], {})

        # On the hour every 15 seconds
        >>> croniter.expand('0 0 * * * */15')
        ([[0], [0], ['*'], ['*'], ['*'], [0, 15, 30, 45]], {})

        With ``strict=True``, pass the same ``day_or`` the schedule is run with:
        under the default ``day_or=True`` a restricted plain day-of-week fires on
        its own, so it rescues an impossible day-of-month ("0 0 31 2 1" runs on
        February Mondays); with ``day_or=False`` it does not.
        """
        try:
            expanded, nth_weekday_of_month, _expressions, _nearest_weekday = cls._expand(
                expr_format,
                hash_id=hash_id,
                second_at_beginning=second_at_beginning,
                from_timestamp=from_timestamp,
                from_timestamp_tz=from_timestamp_tz,
                strict=strict,
                strict_year=strict_year,
                day_or=day_or,
            )
            return expanded, nth_weekday_of_month
        except ValueError as exc:
            if isinstance(exc, CroniterError):
                raise
            # A plain ValueError here is a parsing step croniter did not guard.
            # Report it as a bad expression, with the underlying message only:
            # the traceback stays on ``__cause__`` for logs and debuggers, never
            # in the message an application may show to whoever typed the
            # expression.
            raise CroniterBadCronError(f"[{expr_format}] is not acceptable: {exc}") from exc

    @classmethod
    def _get_low_from_current_date_number(cls, field_index, step, from_timestamp, tzinfo=None):
        # Read the start time back in its own timezone. A naive start_time was
        # converted to a timestamp as if it were UTC, so UTC round-trips it to the
        # same wall clock and nothing changes for that case.
        dt = datetime.datetime.fromtimestamp(from_timestamp, tz=tzinfo or UTC_DT)
        if field_index == MINUTE_FIELD:
            return dt.minute % step
        if field_index == HOUR_FIELD:
            return dt.hour % step
        if field_index == DAY_FIELD:
            return ((dt.day - 1) % step) + 1
        if field_index == MONTH_FIELD:
            return ((dt.month - 1) % step) + 1
        if field_index == DOW_FIELD:
            return (dt.isoweekday() % 7) % step
        if field_index == SECOND_FIELD:
            return dt.second % step
        if field_index == YEAR_FIELD:
            # Like day and month, the year field does not start at 0, so the phase is
            # taken from the field minimum rather than from the value itself.
            year_start = cls.RANGES[YEAR_FIELD][0]
            return ((dt.year - year_start) % step) + year_start

        raise ValueError(f"Can't get current date number for field index {field_index}")

    @classmethod
    def is_valid(
        cls,
        expression,
        hash_id=None,
        encoding="UTF-8",
        second_at_beginning=False,
        strict=False,
        strict_year=None,
        day_or=True,
    ):
        if hash_id is not None:
            if not isinstance(hash_id, (bytes, str)):
                raise TypeError("hash_id must be bytes or UTF-8 string")
            if not isinstance(hash_id, bytes):
                hash_id = hash_id.encode(encoding)
        try:
            cls.expand(
                expression,
                hash_id=hash_id,
                second_at_beginning=second_at_beginning,
                strict=strict,
                strict_year=strict_year,
                day_or=day_or,
            )
        except (CroniterError, CroniterBadTypeRangeError):
            return False
        return True

    @classmethod
    def match(
        cls,
        cron_expression,
        testdate,
        day_or=True,
        second_at_beginning=False,
        precision_in_seconds=None,
        hash_id=None,
    ):
        return cls.match_range(
            cron_expression,
            testdate,
            testdate,
            day_or,
            second_at_beginning,
            precision_in_seconds,
            hash_id=hash_id,
        )

    @classmethod
    def match_range(
        cls,
        cron_expression,
        from_datetime,
        to_datetime,
        day_or=True,
        second_at_beginning=False,
        precision_in_seconds=None,
        hash_id=None,
    ):
        if isinstance(to_datetime, (float, int)):
            to_datetime = datetime.datetime.fromtimestamp(to_datetime, tzutc()).replace(
                tzinfo=None
            )
        if isinstance(from_datetime, (float, int)):
            from_datetime = datetime.datetime.fromtimestamp(from_datetime, tzutc()).replace(
                tzinfo=None
            )
        cron = cls(
            cron_expression,
            to_datetime,
            ret_type=datetime.datetime,
            day_or=day_or,
            second_at_beginning=second_at_beginning,
            hash_id=hash_id,
        )
        tdp = cron.get_current(datetime.datetime)
        if not tdp.microsecond:
            tdp += relativedelta(microseconds=1)
        cron.set_current(tdp, force=True)
        try:
            tdt = cron.get_prev()
        except CroniterBadDateError:
            return False
        if precision_in_seconds is None:
            precision_in_seconds = 1 if len(cron.expanded) > UNIX_CRON_LEN else 60
        duration_in_second = (to_datetime - from_datetime).total_seconds() + precision_in_seconds
        return (max(tdp, tdt) - min(tdp, tdt)).total_seconds() < duration_in_second


def _range_bound_kind(value):
    """Group croniter_range bounds that can be compared with each other.

    An ``int`` and a ``float`` are both UNIX timestamps, so they belong together. A
    ``datetime`` is a ``date`` subclass but cannot be ordered against a plain ``date``,
    so the two are kept apart.
    """
    if isinstance(value, (int, float)):
        return float
    if isinstance(value, datetime.datetime):
        return datetime.datetime
    if isinstance(value, datetime.date):
        return datetime.date
    return type(value)


def croniter_range(
    start,
    stop,
    expr_format,
    ret_type=None,
    day_or=True,
    exclude_ends=False,
    _croniter=None,
    second_at_beginning=False,
    expand_from_start_time=False,
    hash_id=None,
):
    """
    Generator that provides all times from start to stop matching the given cron expression.
    If the cron expression matches either 'start' and/or 'stop', those times will be returned as
    well unless 'exclude_ends=True' is passed.

    You can think of this function as sibling to the builtin range function for datetime objects.
    Like range(start,stop,step), except that here 'step' is a cron expression.
    """
    _croniter = _croniter or croniter
    auto_rt = datetime.datetime
    # type is used in first if branch for perfs reasons
    if type(start) is not type(stop) and _range_bound_kind(start) != _range_bound_kind(stop):
        raise CroniterBadTypeRangeError(
            f"The start and stop must be same type.  {type(start)} != {type(stop)}"
        )
    if isinstance(start, (float, int)):
        start, stop = (
            datetime.datetime.fromtimestamp(t, tzutc()).replace(tzinfo=None) for t in (start, stop)
        )
        auto_rt = float
    if ret_type is None:
        ret_type = auto_rt
    elif not (isinstance(ret_type, type) and issubclass(ret_type, (float, datetime.datetime))):
        raise TypeError("Invalid ret_type, only 'float' or 'datetime' is acceptable.")
    forward = _instant(start) < _instant(stop)
    # The nudge below belongs to the iteration, not to the expression: it puts the
    # cursor one microsecond outside the interval so that a fire time landing on a
    # bound is still returned. ``expand_from_start_time`` takes the phase of a
    # stepped field from the start time, so it has to read the start time the
    # caller asked for, not the nudged one.
    expand_start = start
    if isinstance(start, datetime.date) and not isinstance(start, datetime.datetime):
        # The iterator needs a datetime, which a date start otherwise only becomes
        # through the nudge; the requested start of a day is its midnight.
        expand_start = datetime.datetime.combine(start, datetime.time())
    if not exclude_ends:
        ms1 = relativedelta(microseconds=1)
        if forward:  # Forward (normal) time order
            start = _shift(start, -ms1)
            stop = _shift(stop, ms1)
        else:  # Reverse time order
            start = _shift(start, ms1)
            stop = _shift(stop, -ms1)
    year_span = math.floor(abs(stop.year - start.year)) + 1
    ic = _croniter(
        expr_format,
        expand_start,
        ret_type=datetime.datetime,
        day_or=day_or,
        max_years_between_matches=year_span,
        second_at_beginning=second_at_beginning,
        expand_from_start_time=expand_from_start_time,
        hash_id=hash_id,
    )
    # Expanded, so the cursor can move to the nudged bound, the way match_range does.
    ic.set_current(start, force=True)
    # define a continue (cont) condition function and step function for the main while loop
    stop_instant = _instant(stop)
    if forward:

        def cont(v):
            return _instant(v) < stop_instant

        step = ic.get_next
    else:  # Reverse

        def cont(v):
            return _instant(v) > stop_instant

        step = ic.get_prev
    try:
        dt = step()
        while cont(dt):
            if issubclass(ret_type, float):
                yield ic.get_current(float)
            else:
                yield dt
            dt = step()
    except CroniterBadDateError:
        # Stop iteration when this exception is raised; no match found within the given year range
        return


class HashExpander:
    def __init__(self, cronit):
        self.cron = cronit

    def do(self, idx, hash_type="h", hash_id=None, range_end=None, range_begin=None):
        """Return a hashed/random integer given range/hash information"""
        if range_end is None:
            range_end = self.cron.RANGES[idx][1]
        if range_begin is None:
            range_begin = self.cron.RANGES[idx][0]
        if hash_type == "r":
            crc = random.randint(0, 0xFFFFFFFF)
        else:
            crc = binascii.crc32(hash_id) & 0xFFFFFFFF
        return ((crc >> idx) % (range_end - range_begin + 1)) + range_begin

    def match(self, efl, idx, expr, hash_id=None, **kw):
        return hash_expression_re.match(expr)

    def _expand_divisor(self, idx, m, hash_id, range_begin, range_end, from_timestamp=None):
        """Hash a start offset into the first period, then step to range_end.

        The offset is drawn from the first period, [range_begin, range_begin +
        divisor - 1], but never past range_end: a divisor wider than the range has
        only the range itself to draw from. And when the offset lands on range_end
        the step cannot reach a second value, so the result is that single value --
        emitting "{end}-{end}/{divisor}" instead would read as an explicit equal
        range, which croniter expands to the whole field.

        Under ``expand_from_start_time`` the phase of the cycle comes from the start
        time, not from the hash, so the declared range is emitted as written and the
        re-basing in ``_expand`` supplies the phase inside it. Emitting the hashed
        offset there instead would make re-basing read that offset as a declared
        lower bound: ``H/15`` with an offset of 6 from a start at minute 2 would fire
        at 17,32,47 rather than 2,17,32,47, losing one period an hour.
        """
        divisor = int(m["divisor"])
        if from_timestamp is not None:
            return f"{range_begin}-{range_end}/{divisor}"
        x = self.do(
            idx,
            hash_type=m["hash_type"],
            hash_id=hash_id,
            range_begin=range_begin,
            range_end=min(range_begin + divisor - 1, range_end),
        )
        if x == range_end:
            return str(x)
        return f"{x}-{range_end}/{divisor}"

    def expand(self, efl, idx, expr, hash_id=None, match="", **kw):
        """Expand a hashed/random expression to its normal representation"""
        if match == "":
            match = self.match(efl, idx, expr, hash_id, **kw)
        if not match:
            return expr
        m = match.groupdict()

        if m["hash_type"] == "h" and hash_id is None:
            raise CroniterBadCronError("Hashed definitions must include hash_id")

        if m["range_begin"] and m["range_end"]:
            try:
                range_begin, range_end = int(m["range_begin"]), int(m["range_end"])
            except ValueError:
                raise CroniterBadCronError(f"[{expr}] is not acceptable, out of range") from None
            if range_begin >= range_end:
                raise CroniterBadCronError("Range end must be greater than range begin")
            # Check the bounds themselves, not just the value drawn from them: otherwise
            # "H(0-99)" in the minute field is valid or not depending on the hash id, and
            # "R(0-99)" depending on the draw.
            field_min, field_max = self.cron.RANGES[idx]
            for bound in (range_begin, range_end):
                if not field_min <= self.cron.value_alias(bound, idx) <= field_max:
                    raise CroniterBadCronError(f"[{expr}] is not acceptable, out of range")

        if m["range_begin"] and m["range_end"] and m["divisor"]:
            # Example: H(30-59)/10 -> 34-59/10 (i.e. 34,44,54)
            try:
                divisor = int(m["divisor"])
            except ValueError:
                # Too long for int() to parse, so not a usable divisor.
                divisor = 0
            if divisor == 0:
                raise CroniterBadCronError(f"Bad expression: {expr}")

            return self._expand_divisor(
                idx,
                m,
                hash_id,
                int(m["range_begin"]),
                int(m["range_end"]),
                from_timestamp=kw.get("from_timestamp"),
            )
        if m["range_begin"] and m["range_end"]:
            # Example: H(0-29) -> 12
            return str(
                self.do(
                    idx,
                    hash_type=m["hash_type"],
                    hash_id=hash_id,
                    range_end=int(m["range_end"]),
                    range_begin=int(m["range_begin"]),
                )
            )
        if m["divisor"]:
            # Example: H/15 -> 7-59/15 (i.e. 7,22,37,52)
            try:
                divisor = int(m["divisor"])
            except ValueError:
                # Too long for int() to parse, so not a usable divisor.
                divisor = 0
            if divisor == 0:
                raise CroniterBadCronError(f"Bad expression: {expr}")

            return self._expand_divisor(
                idx,
                m,
                hash_id,
                self.cron.RANGES[idx][0],
                self.cron.RANGES[idx][1],
                from_timestamp=kw.get("from_timestamp"),
            )

        # Example: H -> 32
        return str(self.do(idx, hash_type=m["hash_type"], hash_id=hash_id))


EXPANDERS = {"hash": HashExpander}
