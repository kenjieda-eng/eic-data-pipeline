"""2027-01-01: EIA が 2026-12 の更新で、地域集計の EU27・OECD と人口・GDP を公表しなくなった件の回帰テスト。

- source_map の retired 宣言（14 系列）と、取得を続ける 7 系列
- fetch_eia_intl.main() が retired を取得も検証もしない（API の呼び出しは 2 回だけ、分母は呼ばない）
- EU27・OECD・人口・GDP が 0 行の応答でもゲートを通り、7 系列が 2025 年まで書かれる
- 取得を続ける系列が欠けたら、これまでどおりゲートで落ちて何も書かない
ネットに出ない・鍵はダミー・data/ に触らない（ROOT を一時フォルダに差し替える）。
"""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

import scripts.fetch_eia_intl as m

RETIRED = {"eia-co2-eu27", "eia-co2-oecd"} | {
    f"eia-co2-per-{k}-{r}" for k in ("capita", "gdp") for r in ("world", "jp", "cn", "us", "eu27", "oecd")
}
ACTIVE = {
    "eia-co2-world", "eia-co2-jp", "eia-co2-cn", "eia-co2-us",
    "eia-co2-jp-coal", "eia-co2-jp-oil", "eia-co2-jp-gas",
}
FIRST_YEAR = {"WORL": 1949, "USA": 1949, "JPN": 1980, "CHN": 1980}
LAST_YEAR = 2025


@pytest.fixture(scope="module")
def cfg() -> dict:
    return m.load_source_map()


def _row(cid: str, pid: str, year: int, value: float) -> dict:
    return {
        "countryRegionId": cid, "productId": pid, "period": str(year), "value": value,
        "unit": "MMTCD", "countryRegionName": cid, "productName": pid, "countryRegionTypeId": "c",
    }


def _fake_fetch_all(calls: list, drop: set[str] = frozenset()):
    """EIA の 2026-12 以降の応答をまねる: 4 地域 × 4008 と JPN × (4002, 4006, 4010) だけが返る。"""

    def fake(api_base, api_key, *, activity_id, product_ids, country_region_ids, unit_filter,
             raw_dir, today_tag, slug):
        calls.append({"activity_id": activity_id, "product_ids": list(product_ids),
                      "country_region_ids": list(country_region_ids), "slug": slug})
        rows: list[dict] = []
        if activity_id != "8":
            return rows  # 人口・GDP は 0 行（呼ばれないはずだが、呼ばれても 0 行）
        for cid in country_region_ids:
            if cid in drop or cid not in FIRST_YEAR:
                continue  # EU27・OECD は 0 行
            for y in range(FIRST_YEAR[cid], LAST_YEAR + 1):
                if product_ids == ["4008"]:
                    rows.append(_row(cid, "4008", y, 100.0 + y % 7))
                else:
                    parts = {"4002": 40.0 + y % 3, "4006": 35.0 + y % 5, "4010": 25.0 + y % 2}
                    rows += [_row(cid, p, y, parts[p]) for p in product_ids]
        # JPN の合計は内訳の和（ゲート b の加算整合）
        if product_ids == ["4008"] and "JPN" in country_region_ids and "JPN" not in drop:
            rows = [r for r in rows if r["countryRegionId"] != "JPN"]
            rows += [_row("JPN", "4008", y, (40.0 + y % 3) + (35.0 + y % 5) + (25.0 + y % 2))
                     for y in range(FIRST_YEAR["JPN"], LAST_YEAR + 1)]
        return rows

    return fake


def _run(monkeypatch, tmp_path: Path, cfg: dict, calls: list, drop: set[str] = frozenset()) -> int:
    monkeypatch.setenv("EIA_API_KEY", "dummy-key-for-test")
    monkeypatch.setattr(m, "ROOT", tmp_path)
    monkeypatch.setattr(m, "load_source_map", lambda: cfg)
    monkeypatch.setattr(m, "fetch_all", _fake_fetch_all(calls, drop))
    return m.main([])


def test_retired_declaration(cfg):
    src = cfg["sources"][m.SOURCE_KEY]
    retired = src.get("retired") or {}
    assert set(retired) == RETIRED
    assert all((v or {}).get("successor_id") is None for v in retired.values())
    # 終端の系列も catalog に残るよう、indicator_ids と indicators からは消さない
    assert set(src["indicator_ids"]) == RETIRED | ACTIVE
    assert RETIRED <= set(src["indicators"])


def test_main_fetches_only_active(monkeypatch, tmp_path, cfg):
    calls: list = []
    assert _run(monkeypatch, tmp_path, cfg, calls) == 0
    # 呼び出しは ①（4 地域 × 4008）と ②（JPN × 3）の 2 回だけ。分母（33・34）は呼ばない
    assert [c["activity_id"] for c in calls] == ["8", "8"]
    assert sorted(calls[0]["country_region_ids"]) == ["CHN", "JPN", "USA", "WORL"]
    assert calls[0]["product_ids"] == ["4008"]
    assert calls[1]["country_region_ids"] == ["JPN"]
    out = tmp_path / "data" / "processed" / "international"
    written = {p.stem for p in out.glob("*.csv")}
    assert written == ACTIVE
    for ind_id in ACTIVE:
        with (out / f"{ind_id}.csv").open(encoding="utf-8") as f:
            dates = [r["date"] for r in csv.DictReader(f)]
        assert dates[-1] == f"{LAST_YEAR}-01-01"


def test_active_series_missing_still_fails(monkeypatch, tmp_path, cfg):
    calls: list = []
    assert _run(monkeypatch, tmp_path, cfg, calls, drop={"CHN"}) == 1
    out = tmp_path / "data" / "processed" / "international"
    assert not list(out.glob("*.csv"))


def test_check_gates_skips_inactive_floors():
    series = {"eia-co2-jp": [(str(y), 1.0) for y in range(1980, 2026)]}
    problems = m.check_gates([], series, [], "MMTCD", set(), active_ids={"eia-co2-jp"})
    assert not [p for p in problems if p.startswith("[c]")]
    problems_all = m.check_gates([], series, [], "MMTCD", set())
    assert any("eia-co2-eu27" in p for p in problems_all)
