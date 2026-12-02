"""metadata の observation_cutoff は CSV 全体から取る（2026-12-02）。

#79 から通常モードも全年度を raw から読む。最新 2 年度のダウンロードが失敗した日（METI の Akamai など）は、
今回読めた行が古い年度だけになる。12/2 の nightly では、今回の行から cutoff を取ったため需要 3 系列の
observation_cutoff が 2026-08-01 → 2025-03-01 に戻り、Staleness hard check が赤になった（CSV の値は残っていた）。
ネットに出ない・data/ に触らない（tmp に書く）。"""
from __future__ import annotations

import json
from pathlib import Path

import scripts.fetch_enecho_power as m


def test_cutoff_comes_from_whole_csv_when_latest_download_fails(monkeypatch, tmp_path: Path):
    processed = tmp_path / "processed"
    processed.mkdir()
    # 既存の CSV: 2016-04 と 2026-08（前の nightly までに書かれた分）
    (processed / "meti-demand-total.csv").write_text(
        "date,indicator_id,region,value,source_url\n"
        "2016-04-01,meti-demand-total,jp,70939.659,x\n"
        "2026-08-01,meti-demand-total,jp,80000.0,x\n",
        encoding="utf-8",
    )
    links = [
        {"fiscal_year": fy, "table": "demand", "filename": f"3-1-{fy}.xlsx",
         "url": f"https://example.invalid/3-1-{fy}.xlsx", "is_machine_readable": False}
        for fy in (2016, 2025, 2026)
    ]

    def fake_download(url, dest, use_cache=True):
        if not use_cache:  # 最新 2 年度（2025・2026）のダウンロードが失敗した日
            raise TimeoutError("akamai timeout")
        return b"cached"

    monkeypatch.setattr(m, "fetch_index_pages", lambda urls: links)
    monkeypatch.setattr(m, "download_xlsx", fake_download)
    monkeypatch.setattr(m, "parse_demand_sheet", lambda b, cfg, fy: [
        {"date": "2016-04-01", "indicator_id": "meti-demand-total", "region": "jp", "value": 70939.659},
    ])
    monkeypatch.setattr(m, "PROCESSED_DIR", processed)
    monkeypatch.setattr(m, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(m, "SLEEP_BETWEEN_REQUESTS", 0)

    m.fetch_all_months(m.load_source_cfg(), backfill=False, since_ym=None, dry_run=False)

    meta = json.loads((processed / "meti-demand-total.metadata.json").read_text(encoding="utf-8"))
    assert meta["observation_cutoff"] == "2026-08-01"   # 直す前は 2016-04-01（今回読めた行の最大）
    csv = (processed / "meti-demand-total.csv").read_text(encoding="utf-8")
    assert "2026-08-01" in csv                          # 値はマージなので残る
