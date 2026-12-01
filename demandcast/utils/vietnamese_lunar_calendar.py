# -*- coding: utf-8 -*-
"""
License: AGPL-3.0.

Description:

    This module converts dates of the Vietnamese lunar calendar to the
    Gregorian calendar. It is used in assemble.py to place the major
    holidays of Viet Nam that follow the lunar calendar (Tet and the
    Hung Kings Commemoration Day).

    The Vietnamese lunar calendar follows the same rules as the Chinese
    one, but with the new moons and solar terms computed for the time
    zone of Viet Nam (UTC+7) instead of China (UTC+8), so some months
    (and some Lunar New Years, e.g., 2007 and 2030) start one day
    earlier. The algorithm is that of Hồ Ngọc Đức ("Thuật toán tính âm
    lịch"), with the astronomical formulas of Jean Meeus (Astronomical
    Algorithms, 1998). It is accurate for the years 1800-2199.

    Source: https://www.xemamlich.uhm.vn/calrules.html 
"""

import datetime
import math

# Define the time zone of Viet Nam, in hours from UTC.
TIME_ZONE = 7

# Define the number of days of a mean lunar month (synodic month), and
# the Julian day number of the reference new moon of 1 January 1900.
SYNODIC_MONTH = 29.530588853
REFERENCE_NEW_MOON = 2415021.076998695


def _julian_day_number(date: datetime.date) -> int:
    """
    Get the Julian day number of a Gregorian date.

    Parameters
    ----------
    date : datetime.date
        The date.

    Returns
    -------
    int
        The Julian day number.
    """
    return date.toordinal() + 1721425


def _date_from_julian_day_number(julian_day_number: int) -> datetime.date:
    """
    Get the Gregorian date of a Julian day number.

    Parameters
    ----------
    julian_day_number : int
        The Julian day number.

    Returns
    -------
    datetime.date
        The date.
    """
    return datetime.date.fromordinal(julian_day_number - 1721425)


def _new_moon(k: int) -> float:
    """
    Get the time of the k-th new moon after 1 January 1900.

    Parameters
    ----------
    k : int
        The number of the new moon.

    Returns
    -------
    float
        The Julian date of the new moon (UTC).
    """
    t = k / 1236.85
    t2 = t * t
    t3 = t2 * t
    dr = math.pi / 180

    julian_date = (
        2415020.75933 + 29.53058868 * k + 0.0001178 * t2 - 0.000000155 * t3
    )
    julian_date += 0.00033 * math.sin((166.56 + 132.87 * t - 0.009173 * t2) * dr)

    # Mean anomalies of the Sun and of the Moon, and argument of latitude
    # of the Moon.
    m = 359.2242 + 29.10535608 * k - 0.0000333 * t2 - 0.00000347 * t3
    m_moon = 306.0253 + 385.81691806 * k + 0.0107306 * t2 + 0.00001236 * t3
    f = 21.2964 + 390.67050646 * k - 0.0016528 * t2 - 0.00000239 * t3

    correction = (
        (0.1734 - 0.000393 * t) * math.sin(m * dr)
        + 0.0021 * math.sin(2 * dr * m)
        - 0.4068 * math.sin(m_moon * dr)
        + 0.0161 * math.sin(dr * 2 * m_moon)
        - 0.0004 * math.sin(dr * 3 * m_moon)
        + 0.0104 * math.sin(dr * 2 * f)
        - 0.0051 * math.sin(dr * (m + m_moon))
        - 0.0074 * math.sin(dr * (m - m_moon))
        + 0.0004 * math.sin(dr * (2 * f + m))
        - 0.0004 * math.sin(dr * (2 * f - m))
        - 0.0006 * math.sin(dr * (2 * f + m_moon))
        + 0.0010 * math.sin(dr * (2 * f - m_moon))
        + 0.0005 * math.sin(dr * (2 * m_moon + m))
    )

    # Difference between the terrestrial time and the universal time.
    if t < -11:
        delta_t = (
            0.001
            + 0.000839 * t
            + 0.0002261 * t2
            - 0.00000845 * t3
            - 0.000000081 * t * t3
        )
    else:
        delta_t = -0.000278 + 0.000265 * t + 0.000262 * t2

    return julian_date + correction - delta_t


def _new_moon_day(k: int) -> int:
    """
    Get the local day of the k-th new moon after 1 January 1900.

    Parameters
    ----------
    k : int
        The number of the new moon.

    Returns
    -------
    int
        The Julian day number of the day of the new moon in Viet Nam.
    """
    return math.floor(_new_moon(k) + 0.5 + TIME_ZONE / 24)


def _sun_longitude_sector(julian_day_number: int) -> int:
    """
    Get the sector of the longitude of the Sun at the start of a day.

    Parameters
    ----------
    julian_day_number : int
        The Julian day number of the day in Viet Nam.

    Returns
    -------
    int
        The longitude of the Sun divided into 12 sectors of 30 degrees
        (0 to 11), at the start of the day in Viet Nam.
    """
    t = (julian_day_number - 0.5 - TIME_ZONE / 24 - 2451545.0) / 36525
    t2 = t * t
    dr = math.pi / 180

    # Mean anomaly and mean longitude of the Sun, and equation of the
    # centre.
    m = 357.52910 + 35999.05030 * t - 0.0001559 * t2 - 0.00000048 * t * t2
    mean_longitude = 280.46645 + 36000.76983 * t + 0.0003032 * t2
    centre = (
        (1.914600 - 0.004817 * t - 0.000014 * t2) * math.sin(dr * m)
        + (0.019993 - 0.000101 * t) * math.sin(dr * 2 * m)
        + 0.000290 * math.sin(dr * 3 * m)
    )

    longitude = (mean_longitude + centre) * dr
    longitude -= 2 * math.pi * math.floor(longitude / (2 * math.pi))
    return math.floor(longitude / math.pi * 6)


def _start_of_month_11(year: int) -> int:
    """
    Get the first day of the 11th lunar month of a year.

    The 11th lunar month is the month that contains the winter solstice.

    Parameters
    ----------
    year : int
        The Gregorian year in which the month ends (it starts in
        November or December of the year).

    Returns
    -------
    int
        The Julian day number of the first day of the month.
    """
    offset = _julian_day_number(datetime.date(year, 12, 31)) - 2415021
    k = math.floor(offset / SYNODIC_MONTH)
    start = _new_moon_day(k)

    # If the Sun is past 270 degrees at the new moon, the winter solstice
    # is in the previous month.
    if _sun_longitude_sector(start) >= 9:
        start = _new_moon_day(k - 1)
    return start


def _leap_month_offset(start_of_month_11: int) -> int:
    """
    Get the offset of the leap month from the 11th lunar month.

    The leap month is the first month after the 11th month in which the
    Sun does not enter a new sector of 30 degrees (no major solar term).

    Parameters
    ----------
    start_of_month_11 : int
        The Julian day number of the first day of the 11th month.

    Returns
    -------
    int
        The number of months from the 11th month to the leap month.
    """
    k = math.floor((start_of_month_11 - REFERENCE_NEW_MOON) / SYNODIC_MONTH + 0.5)
    i = 1
    sector = _sun_longitude_sector(_new_moon_day(k + i))
    while True:
        last_sector = sector
        i += 1
        sector = _sun_longitude_sector(_new_moon_day(k + i))
        if sector == last_sector or i >= 14:
            break
    return i - 1


def to_gregorian(
    lunar_year: int, lunar_month: int, lunar_day: int, leap: bool = False
) -> datetime.date:
    """
    Convert a date of the Vietnamese lunar calendar to the Gregorian
    calendar.

    Parameters
    ----------
    lunar_year : int
        The lunar year (e.g., 2026 for the year that starts with the
        Lunar New Year of 17 February 2026).
    lunar_month : int
        The lunar month, from 1 to 12.
    lunar_day : int
        The lunar day, from 1 to 30.
    leap : bool, optional
        Whether the month is the leap (intercalary) month of the year.

    Returns
    -------
    datetime.date
        The Gregorian date.

    Raises
    ------
    ValueError
        If the leap month is requested but is not the leap month of the
        year.
    """
    # Get the 11th months around the month of interest.
    if lunar_month < 11:
        start_11 = _start_of_month_11(lunar_year - 1)
        end_11 = _start_of_month_11(lunar_year)
    else:
        start_11 = _start_of_month_11(lunar_year)
        end_11 = _start_of_month_11(lunar_year + 1)

    offset = (lunar_month - 11) % 12

    # Years with 13 months have a leap month.
    if end_11 - start_11 > 365:
        leap_offset = _leap_month_offset(start_11)
        leap_month = (leap_offset - 2) % 12
        if leap and lunar_month != leap_month:
            raise ValueError(
                f"Month {lunar_month} is not the leap month of the lunar year "
                f"{lunar_year}."
            )
        if leap or offset >= leap_offset:
            offset += 1
    elif leap:
        raise ValueError(f"The lunar year {lunar_year} has no leap month.")

    k = math.floor(0.5 + (start_11 - REFERENCE_NEW_MOON) / SYNODIC_MONTH)
    start_of_month = _new_moon_day(k + offset)
    return _date_from_julian_day_number(start_of_month + lunar_day - 1)
