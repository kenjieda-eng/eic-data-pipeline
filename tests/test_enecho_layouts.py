"""資源エネルギー庁 電力調査統計（fetch_enecho_power）の表の様式の違いへの守り（2026-11-29）。

表の列の位置は年度で違う（実ファイルで確認）:
- 需要 3-1: FY2016〜2021 は「配電事業者」「特定卸供給事業者」の 2 列が無く、数値の列が FY2022 以降より 2 列左。
- 発電 2-1: FY2016〜2021 は水力発電所 c6・計 c25、FY2022 は c8・c27、FY2023〜 は c8・c28（蓄電池の列）。
- FY2016・FY2017 は月次シートの名前が和暦（H28.4 など）。FY2016 の発電の合計行は '合　計'、4・5 月は A 列が空
  （ラベルの無い合計行。値は事業者の行の合計と一致）。
これまでは FY2022 以降の固定の列で読んでいたため、FY2018〜2021 の電灯・電力・発電に別の列の値が入り、
需要合計（〜2022-03）・総発電（〜2023-03）・FY2016〜2017 は読まれていなかった。

fixtures は data/raw/enecho-power/ の XLSX から、見出し（上 8 行）と合計行だけを抜き出した写し（値は元のまま。
gen_fy2016 の H28.4 だけは、事業者の行とラベルの無い合計行まで 711 行をそのまま）。
ネットに出ない・data/ に触らない。"""
from __future__ import annotations

from pathlib import Path

import pytest

import scripts.fetch_enecho_power as m


@pytest.fixture
def fx(fixtures_dir: Path) -> Path:
    return fixtures_dir / "enecho"


def _by_month(rows: list[dict]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        out.setdefault(r["date"], {})[r["indicator_id"]] = r["value"]
    return out


def test_sheet_year_month():
    assert m._sheet_year_month("2024.4") == (2024, 4)
    assert m._sheet_year_month("2025.12") == (2025, 12)
    assert m._sheet_year_month("H28.4") == (2016, 4)
    assert m._sheet_year_month("H30.3") == (2018, 3)
    assert m._sheet_year_month("Sheet1") is None
    assert m._sheet_year_month("2021年度") is None
    assert m._sheet_year_month("2024.13") is None


# ---- 需要 ------------------------------------------------------------------

def test_demand_fy2021_reads_columns_two_to_the_left(fx: Path):
    # 直す前は 電灯 9,094.582（特定需要計＋最終保障供給）・電力 8,049.62（経過措置の電灯＋離島供給）・合計なし
    got = _by_month(m.parse_demand_sheet((fx / "demand_fy2021.xlsx").read_bytes(), {}, 2021))
    assert got == {"2021-04-01": {
        "meti-demand-lights": 17104.988,   # 低圧 電灯 9,222.173 + 経過措置 電灯 7,882.815
        "meti-demand-power": 2182.905,     # 低圧 電力 985.111 + 経過措置 電力 1,197.794
        "meti-demand-total": 68539.495,    # 需要合計（c11）
    }}


def test_demand_fy2022_unchanged(fx: Path):
    # FY2022 以降は直す前と同じ値（processed の 2022-04 と一致）
    got = _by_month(m.parse_demand_sheet((fx / "demand_fy2022.xlsx").read_bytes(), {}, 2022))
    assert got == {"2022-04-01": {
        "meti-demand-lights": 17077.087,
        "meti-demand-power": 2167.044,
        "meti-demand-total": 69465.461,
    }}


def test_demand_fy2016_heisei_sheet_names(fx: Path):
    got = _by_month(m.parse_demand_sheet((fx / "demand_fy2016.xlsx").read_bytes(), {}, 2016))
    assert got == {"2016-04-01": {
        "meti-demand-lights": 22413.397,
        "meti-demand-power": 2848.316,
        "meti-demand-total": 70939.659,
    }}


def test_demand_columns_reject_unknown_layout(fx: Path):
    from openpyxl import load_workbook

    wb = load_workbook(fx / "demand_fy2022.xlsx")
    ws = wb["2022.4"]
    # 経過措置の見出しを 1 列ずらす → 見出しの検査で None（月ごと書かない）
    ws.insert_cols(16)
    assert m._demand_columns(ws) is None


# ---- 発電 ------------------------------------------------------------------

GEN_2021_04 = {
    "meti-gen-hydro": 8380.853,
    "meti-gen-thermal": 45575.473,     # 直す前は 683.709（風力の列）
    "meti-gen-nuclear": 4732.132,
    "meti-gen-wind": 683.709,
    "meti-gen-solar": 1941.859,
    "meti-gen-geothermal": 173.737,
    "meti-gen-biomass": 1700.208,
    "meti-gen-total": 61506.052,       # 直す前は書かれず
}


def test_generation_fy2021(fx: Path):
    got = _by_month(m.parse_generation_sheet((fx / "gen_fy2021.xlsx").read_bytes(), {}, 2021))
    assert got == {"2021-04-01": GEN_2021_04}


def test_generation_fy2022_total_column_27(fx: Path):
    got = _by_month(m.parse_generation_sheet((fx / "gen_fy2022.xlsx").read_bytes(), {}, 2022))
    assert got == {"2022-04-01": {
        "meti-gen-hydro": 8669.73,
        "meti-gen-thermal": 45576.845,
        "meti-gen-nuclear": 3560.402,
        "meti-gen-wind": 541.241,
        "meti-gen-solar": 2163.446,
        "meti-gen-geothermal": 164.503,
        "meti-gen-biomass": 1882.031,
        "meti-gen-total": 60694.456,   # 直す前は c28（空）を読んで総計なし
    }}


def test_generation_fy2023_unchanged(fx: Path):
    # FY2023 以降は直す前と同じ値（processed の 2023-04 と一致）
    got = _by_month(m.parse_generation_sheet((fx / "gen_fy2023.xlsx").read_bytes(), {}, 2023))
    assert got == {"2023-04-01": {
        "meti-gen-hydro": 8659.419,
        "meti-gen-thermal": 39335.685,
        "meti-gen-nuclear": 5999.686,
        "meti-gen-wind": 808.279,
        "meti-gen-solar": 2130.853,
        "meti-gen-geothermal": 183.156,
        "meti-gen-biomass": 2126.301,
        "meti-gen-total": 57142.1,
    }}


def test_generation_fy2016_fullwidth_space_and_unlabeled_total(fx: Path):
    # H28.6 の合計行は '合　計'。H28.4 の合計行（711 行目）は A 列が空で、事業者の行の合計と一致する
    got = _by_month(m.parse_generation_sheet((fx / "gen_fy2016.xlsx").read_bytes(), {}, 2016))
    assert list(got) == ["2016-04-01", "2016-06-01"]
    assert got["2016-04-01"] == {
        "meti-gen-hydro": 8151.151,
        "meti-gen-thermal": 55371.668,
        "meti-gen-nuclear": 1301.795,
        "meti-gen-wind": 454.291,
        "meti-gen-solar": 560.879,
        "meti-gen-geothermal": 174.505,
        "meti-gen-biomass": 787.249,
        "meti-gen-total": 66040.53,
    }
    assert got["2016-06-01"]["meti-gen-total"] == 69800.04
    assert got["2016-06-01"]["meti-gen-thermal"] == 60252.978


def test_unlabeled_total_must_match_company_sum(fx: Path):
    # ラベルの無い行の「計」が事業者の行の合計と合わなければ、合計行とみなさない（その月は書かない）
    from io import BytesIO

    from openpyxl import load_workbook

    wb = load_workbook(fx / "gen_fy2016.xlsx")
    ws = wb["H28.4"]
    ws.cell(row=711, column=26).value = ws.cell(row=711, column=26).value + 5000
    buf = BytesIO()
    wb.save(buf)
    got = _by_month(m.parse_generation_sheet(buf.getvalue(), {}, 2016))
    assert list(got) == ["2016-06-01"]


def test_generation_total_row_shift_still_absorbed(fx: Path):
    # 2026-09-06 の型（合計行だけが 1 列右にずれる）は今までどおり吸収する
    from io import BytesIO

    from openpyxl import load_workbook

    wb = load_workbook(fx / "gen_fy2021.xlsx")
    ws = wb["2021.4"]
    r = ws.max_row
    vals = [c.value for c in ws[r]]
    for j in range(len(vals)):
        ws.cell(row=r, column=j + 1).value = None   # cell(..., value=None) は値を消さない
    ws.cell(row=r, column=1).value = "合計"
    for j, v in enumerate(vals[1:], start=1):
        ws.cell(row=r, column=j + 2).value = v
    buf = BytesIO()
    wb.save(buf)
    got = _by_month(m.parse_generation_sheet(buf.getvalue(), {}, 2021))
    assert got == {"2021-04-01": GEN_2021_04}


# ---- 通常モードも全年度を読む --------------------------------------------------

def test_normal_mode_reparses_all_fiscal_years(monkeypatch, tmp_path: Path):
    links = [
        {"fiscal_year": fy, "table": t, "filename": f"{n}-1-{fy}.xlsx", "url": f"https://example.invalid/{n}-1-{fy}.xlsx",
         "is_machine_readable": False}
        for fy in (2016, 2021, 2025, 2026) for t, n in (("generation", 2), ("demand", 3))
    ]
    calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(m, "fetch_index_pages", lambda urls: links)
    monkeypatch.setattr(m, "download_xlsx", lambda url, dest, use_cache=True: calls.append((dest.name, use_cache)) or b"")
    monkeypatch.setattr(m, "parse_generation_sheet", lambda b, cfg, fy: [])
    monkeypatch.setattr(m, "parse_demand_sheet", lambda b, cfg, fy: [])
    monkeypatch.setattr(m, "PROCESSED_DIR", tmp_path / "processed")
    monkeypatch.setattr(m, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(m, "SLEEP_BETWEEN_REQUESTS", 0)
    m.fetch_all_months({"index_urls": ["https://example.invalid/"], "min_fiscal_year": 2016},
                       backfill=False, since_ym=None, dry_run=False)
    got = dict(calls)
    assert len(got) == 8                                   # 4 年度 × 2 表をすべて読む
    assert got["2-1-2016.xlsx"] is True and got["3-1-2021.xlsx"] is True   # 過去の年度は raw を読み直すだけ
    assert got["2-1-2025.xlsx"] is False and got["3-1-2026.xlsx"] is False  # 最新 2 年度はダウンロード
