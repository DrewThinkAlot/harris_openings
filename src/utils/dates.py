from datetime import datetime, timedelta
from typing import Optional, Tuple
import re
import calendar


def _get_current_year_and_month() -> Tuple[int, int]:
    """Get current year and month for relative date calculations"""
    today = datetime.today()
    return today.year, today.month


def _parse_quarter(quarter_str: str, year: Optional[int] = None) -> Optional[datetime]:
    """Parse quarter strings like 'Q1', 'Q2 2024', etc."""
    if not year:
        year, _ = _get_current_year_and_month()

    quarter_map = {
        'q1': 1, 'q2': 4, 'q3': 7, 'q4': 10,
        '1st quarter': 1, 'first quarter': 1,
        '2nd quarter': 4, 'second quarter': 4,
        '3rd quarter': 7, 'third quarter': 7,
        '4th quarter': 10, 'fourth quarter': 10
    }

    quarter_lower = quarter_str.lower().strip()
    for key, month in quarter_map.items():
        if key in quarter_lower:
            try:
                return datetime(year, month, 1)
            except ValueError:
                return None

    return None


def _parse_season(season_str: str, year: Optional[int] = None) -> Optional[datetime]:
    """Parse season strings like 'spring', 'summer', etc."""
    if not year:
        year, _ = _get_current_year_and_month()

    season_map = {
        'spring': 3, 'summer': 6, 'fall': 9, 'autumn': 9, 'winter': 12
    }

    season_lower = season_str.lower().strip()
    for season, month in season_map.items():
        if season in season_lower:
            try:
                return datetime(year, month, 1)
            except ValueError:
                return None

    return None


def _parse_relative_date(relative_str: str) -> Optional[datetime]:
    """Parse relative dates like 'next month', 'in 2 weeks', etc."""
    today = datetime.today()

    # Next month
    if re.search(r'next\s+month', relative_str, re.I):
        next_month = today.month + 1 if today.month < 12 else 1
        next_year = today.year if today.month < 12 else today.year + 1
        try:
            return datetime(next_year, next_month, 1)
        except ValueError:
            return None

    # In X weeks/months
    weeks_match = re.search(r'in\s+(\d{1,2})\s+weeks?', relative_str, re.I)
    if weeks_match:
        weeks = int(weeks_match.group(1))
        return today + timedelta(weeks=weeks)

    months_match = re.search(r'in\s+(\d{1,2})\s+months?', relative_str, re.I)
    if months_match:
        months = int(months_match.group(1))
        year = today.year + (today.month + months - 1) // 12
        month = (today.month + months - 1) % 12 + 1
        try:
            return datetime(year, month, 1)
        except ValueError:
            return None

    return None


def _parse_fuzzy_month_date(date_str: str) -> Optional[datetime]:
    """Parse fuzzy month dates like 'late September', 'early October', 'mid-November'"""
    current_year, current_month = _get_current_year_and_month()

    # Month name lookup
    months = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
    month_abbrevs = {m.lower()[:3]: i for i, m in enumerate(calendar.month_name) if m}
    month_lookup = {**months, **month_abbrevs}

    # Patterns for fuzzy dates
    patterns = [
        r'(early|mid|late)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*,?\s*(\d{4})?',
        r'(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*(early|mid|late),?\s*(\d{4})?',
        r'(early|mid|late)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*(\d{4})?'
    ]

    for pattern in patterns:
        match = re.search(pattern, date_str, re.I)
        if match:
            groups = [g for g in match.groups() if g]
            fuzzy_part = None
            month_part = None
            year_part = None

            for group in groups:
                if group.lower() in ['early', 'mid', 'late']:
                    fuzzy_part = group.lower()
                elif group.lower() in month_lookup:
                    month_part = group.lower()
                elif group.isdigit() and len(group) == 4:
                    year_part = int(group)

            if month_part:
                month = month_lookup.get(month_part[:4] if month_part.startswith('sept') else month_part[:3])
                if month:
                    year = year_part or current_year

                    # Adjust year if the month is in the past and no year specified
                    if not year_part and month < current_month:
                        year += 1

                    # Calculate day based on fuzzy modifier
                    if fuzzy_part == 'early':
                        day = 5
                    elif fuzzy_part == 'late':
                        day = 25
                    else:  # mid or default
                        day = 15

                    try:
                        return datetime(year, month, day)
                    except ValueError:
                        # Handle invalid dates (e.g., Feb 30)
                        return datetime(year, month, 28)

    return None


def to_iso(d: str) -> Optional[str]:
    """
    Enhanced tolerant parser for various date formats including fuzzy dates.

    Supports:
    - ISO format (2024-09-15)
    - Standard formats (September 15, 2024)
    - Fuzzy dates (late September, early October)
    - Relative dates (next month, in 2 weeks)
    - Quarter dates (Q4, Q1 2024)
    - Season dates (spring, summer, fall, winter)
    """
    d = (d or "").strip()
    if not d:
        return None

    # Try ISO format first
    try:
        return datetime.fromisoformat(d).date().isoformat()
    except Exception:
        pass

    # Try standard date parsing
    try:
        # Handle various standard formats
        for fmt in [
            '%B %d, %Y', '%b %d, %Y', '%B %d %Y', '%b %d %Y',
            '%m/%d/%Y', '%d/%m/%Y', '%Y-%m-%d', '%Y/%m/%d'
        ]:
            try:
                return datetime.strptime(d, fmt).date().isoformat()
            except ValueError:
                continue
    except Exception:
        pass

    # Try fuzzy month dates (late September, early October, etc.)
    fuzzy_date = _parse_fuzzy_month_date(d)
    if fuzzy_date:
        return fuzzy_date.date().isoformat()

    # Try quarter dates (Q1, Q4 2024, etc.)
    quarter_date = _parse_quarter(d)
    if quarter_date:
        return quarter_date.date().isoformat()

    # Try season dates (spring, summer, etc.)
    season_date = _parse_season(d)
    if season_date:
        return season_date.date().isoformat()

    # Try relative dates (next month, in 2 weeks, etc.)
    relative_date = _parse_relative_date(d)
    if relative_date:
        return relative_date.date().isoformat()

    # Fallback to original month parsing logic
    months = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
    month_abbrevs = {m.lower()[:3]: i for i, m in enumerate(calendar.month_name) if m}
    month_lookup = {**months, **month_abbrevs}

    m = re.search(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*(\d{1,2})?,?\s*(\d{4})?', d, re.I)
    if m:
        mon = m.group(1).lower()
        day = int(m.group(2)) if m.group(2) else 15
        year = int(m.group(3)) if m.group(3) else datetime.today().year

        month = month_lookup.get(mon[:4] if mon.startswith('sept') else mon[:3])
        if month:
            try:
                # Handle year adjustment for past months
                if not m.group(3) and month < datetime.today().month:
                    year += 1
                return datetime(year, month, min(day, 28)).date().isoformat()
            except Exception:
                return None

    return None


def within_30_60(iso_date: str) -> bool:
    try:
        dt = datetime.fromisoformat(iso_date).date()
    except Exception:
        return False
    today = datetime.today().date()
    return (today + timedelta(days=30)) <= dt <= (today + timedelta(days=60))
