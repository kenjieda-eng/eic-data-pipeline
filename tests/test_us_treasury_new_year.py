"""2027-01-01: 米国債の年ごとの CSV（daily-treasury-rate-archives/par-yield-curve-rates-{YYYY}.csv）は、
年が替わった直後は当年の分がまだ無い（404。最初の営業日のあとに出る）。当年だけを読む作りだと、1/1 の nightly が
「no data fetched」で exit 1 になり、12 月最後の取得のあとに出た前年の最後の数日（2026-12-31 など）も取り逃す。
1 月は前年も読むことを確かめる。ネットに出ない・data/ に触らない（ROOT を一時フォルダに差し替える）。
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

import scripts.fetch_us_treasury as m


@pytest.mark.parametrize(
    "now, years",
    [
        (datetime(2027, 1, 1, 12, 0), [2026, 2027]),
        (datetime(2027, 1, 31, 23, 0), [2026, 2027]),
        (datetime(2027, 2, 1, 0, 0), [2027]),
        (datetime(2026, 12, 31, 12, 0), [2026]),
    ],
)
def test_daily_years(now, years):
    assert m.daily_years(now) == years


def _year_df(rows: list[tuple[str, float]]) -> pd.DataFrame:
    df = pd.DataFrame(
        {"Date": [d for d, _ in rows], "2 Yr": [v - 0.2 for _, v in rows], "5 Yr": [v - 0.1 for _, v in rows],
         "10 Yr": [v for _, v in rows], "30 Yr": [v + 0.4 for _, v in rows]}
    )
    df["_iso_date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y")
    return df


def test_main_on_new_years_day_reads_previous_year(monkeypatch, tmp_path: Path):
    cfg = m.load_source_map()

    class FixedDT(datetime):
        @classmethod
        def now(cls, tz=None):  # 2027-01-01 03:46 UTC = 12:46 JST（1/1 の nightly と同じ時刻）
            return datetime(2027, 1, 1, 3, 46, tzinfo=timezone.utc)

    asked: list[int] = []

    def fake_fetch_year(year, source_cfg, raw_dir, today_tag):
        asked.append(year)
        if year == 2027:
            raise RuntimeError("404 Client Error: Not Found")  # 当年の CSV はまだ無い
        return _year_df([("12/30/2026", 5.06), ("12/31/2026", 5.21)])

    monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.setattr(m, "datetime", FixedDT)
    monkeypatch.setattr(m, "load_source_map", lambda: cfg)
    monkeypatch.setattr(m, "fetch_year", fake_fetch_year)
    assert m.main([]) == 0
    assert asked == [2026, 2027]
    with (tmp_path / "data" / "processed" / "finance" / "us-treasury-10y.csv").open(encoding="utf-8") as f:
        last = list(csv.DictReader(f))[-1]
    assert (last["date"], float(last["value"])) == ("2026-12-31", 5.21)


def test_main_in_february_reads_current_year_only(monkeypatch, tmp_path: Path):
    cfg = m.load_source_map()

    class FixedDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 2, 1, 3, 46, tzinfo=timezone.utc)

    asked: list[int] = []

    def fake_fetch_year(year, source_cfg, raw_dir, today_tag):
        asked.append(year)
        return _year_df([("01/29/2027", 5.10)])

    monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.setattr(m, "datetime", FixedDT)
    monkeypatch.setattr(m, "load_source_map", lambda: cfg)
    monkeypatch.setattr(m, "fetch_year", fake_fetch_year)
    assert m.main([]) == 0
    assert asked == [2027]
