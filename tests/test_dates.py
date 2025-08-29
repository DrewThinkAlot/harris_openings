from src.utils.dates import to_iso, within_30_60
from datetime import datetime, timedelta

def test_iso_roundtrip():
    assert to_iso("2025-10-15") == "2025-10-15"

def test_month_word():
    out = to_iso("Opening in October 2025")
    assert out.startswith("2025-10-")

def test_window():
    d30 = (datetime.today().date() + timedelta(days=30)).isoformat()
    d61 = (datetime.today().date() + timedelta(days=61)).isoformat()
    assert within_30_60(d30) is True
    assert within_30_60(d61) is False
