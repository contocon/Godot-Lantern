import json
import pytest

from lantern import reports


@pytest.mark.parametrize("prefix", ["\0\x1b", "\u200d", "\u2066 ", "\r\t", "\ufeff\u202e"])
def test_spreadsheet_controls(prefix):
    for symbol in ("=", "+", "-", "@", "＝"):
        text = prefix + symbol + "demo"
        assert reports.cell(text) == "'" + text
    assert reports.cell(-17) == -17
    assert reports.cell(0.125) == 0.125


def test_share_synthetic_auth():
    for raw in ["Cookie: hidden", "test?signature=hidden", "Bearer hidden",
                "https://user:hidden" + "@example.invalid", "CLIENT_SECRET=hidden"]:
        assert "hidden" not in reports.clean(raw)


def test_export_no_silent_replace(tmp_path, monkeypatch):
    folder = tmp_path / "中文 报告"
    folder.mkdir()
    dst = folder / "shared.json"
    reports.export({"a": 1}, dst)
    with pytest.raises(FileExistsError):
        reports.export({"a": 2}, dst)
    assert json.loads(dst.read_text("utf8")) == {"a": 1}
    dump = json.dump

    def replace_target(*args, **kwargs):
        dst.write_text("user-file", encoding="utf8")
        return dump(*args, **kwargs)

    monkeypatch.setattr(json, "dump", replace_target)
    with pytest.raises(ValueError):
        reports.export({}, dst, overwrite=True)
    assert dst.read_text("utf8") == "user-file" and list(folder.iterdir()) == [dst]


def test_report_rejects_hard_link(tmp_path):
    outside = tmp_path / "other.txt"
    outside.write_text("user-file", encoding="utf8")
    dst = tmp_path / "shared.json"
    dst.hardlink_to(outside)
    with pytest.raises(ValueError):
        reports.export({}, dst, overwrite=True)
    assert outside.read_text("utf8") == "user-file"


def test_html_plain_text(tmp_path):
    payload = '<img src="https://example.invalid/image"><script>demo</script>'
    data = dict(name=payload, version=payload, format="pck", pack_version=payload,
                package_size=0, files={}, missing={}, warnings=[payload], runs=[],
                stats=dict(count=0, size=0, observed=0, attempted=0, failed=0, review=0, saved=0, kinds={}, top=[]))
    dst = tmp_path / "test.html"
    reports.export(data, dst)
    body = dst.read_text("utf8")
    assert "<img " not in body and "<script>" not in body and "&lt;img" in body
    assert "default-src 'none'" in body and "base-uri 'none'" in body
