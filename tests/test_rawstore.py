import json
from datetime import date

import ii.rawstore as rawstore
from ii.config import Settings


def test_write_raw_is_idempotent(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path)
    monkeypatch.setattr(rawstore, "get_settings", lambda: settings)

    kwargs = {
        "source": "sec",
        "dataset": "submissions",
        "as_of": date(2026, 12, 5),
        "content": b'{"cik": "0000320193"}',
        "url": "https://data.sec.gov/submissions/CIK0000320193.json",
        "http_status": 200,
    }
    first = rawstore.write_raw(**kwargs)
    second = rawstore.write_raw(**kwargs)

    assert first.existed is False
    assert second.existed is True
    assert first.sha256 == second.sha256
    assert first.relative_path == second.relative_path
    assert first.local_path.read_bytes() == kwargs["content"]

    meta_path = first.local_path.with_name(first.local_path.name + rawstore.META_SUFFIX)
    meta = json.loads(meta_path.read_text())
    assert meta["sha256"] == first.sha256
    assert meta["bytes"] == len(kwargs["content"])


def test_raw_path_mirrors_s3_layout(tmp_path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path)
    monkeypatch.setattr(rawstore, "get_settings", lambda: settings)
    ref = rawstore.write_raw(
        source="fred",
        dataset="DGS10",
        as_of=date(2026, 12, 5),
        content=b"observation_date,DGS10\n",
        url="https://fred.stlouisfed.org/graph/fredgraph.csv",
        ext="csv",
    )
    assert ref.relative_path.startswith("raw/fred/DGS10/as_of=2026-12-05/")
    assert ref.relative_path.endswith(".csv")
