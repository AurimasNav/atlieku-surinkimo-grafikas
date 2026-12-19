"""Exercise the same partial-site checks as the live workflow without external requests."""

import json
import urllib.error

import pytest
from test_status import part, site_with

from schedule_pipeline import live_builds, live_report


def matrix(*folders):
    return live_builds.matrix(tuple(b for b in live_builds.BUILDS if b.folder in folders))


@pytest.fixture
def published(monkeypatch, tmp_path):
    sources = {"ukmerge": {"warnings": 1, "new": ["existing warning"]}}

    def get(url, timeout):
        assert url.endswith(("/status.json", "/warnings.json"))
        return json.dumps({"sources": sources}).encode()

    monkeypatch.setattr(live_report.http, "get", get)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    return sources


def test_partial_run_ignores_unselected_sources_and_already_live_warnings(tmp_path, published):
    site_with(tmp_path / "ukmerges-r", [part("ukmerge", ["existing warning"])])
    assert live_report.check(tmp_path, matrix("ukmerges-r")) == 0
    data = json.loads((tmp_path / "status.json").read_text())
    assert data["expected"] == ["ukmerge"]
    assert data["notBuilt"] == []
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    assert "1 already live" in summary and "Not built" not in summary


def test_missing_root_does_not_hide_new_warnings_in_successful_build(tmp_path, published):
    site_with(tmp_path / "ukmerges-r", [part("ukmerge", ["new <warning>"])])
    assert live_report.check(tmp_path, matrix("", "ukmerges-r"), builds_passed=False) == 1
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    assert "Not built (nemencine)" in summary and "new &lt;warning&gt;" in summary
    assert (tmp_path / "regions.json").is_file()
    assert (tmp_path / "warnings.html").is_file()


def test_missing_selected_folder_alone_fails(tmp_path, published):
    site_with(tmp_path / "ukmerges-r", [part("ukmerge", [])])
    assert live_report.check(tmp_path, matrix("ukmerges-r", "anyksciu-r")) == 1
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    assert "Rerun all jobs" in summary and "1 differences" in summary


def test_missing_part_of_selected_build_fails(tmp_path, published):
    site_with(tmp_path / "ecoservice", [part("trakai", [])])
    assert live_report.check(tmp_path, matrix("ecoservice")) == 1
    assert "Not built (salcininkai)" in (tmp_path / "summary").read_text(encoding="utf-8")


def test_count_drop_still_reports_warnings_and_writes_the_artifact(tmp_path, published, capsys):
    published["nemencine"] = {"places": 0, "areas": {"household": 2}, "warnings": 0, "new": []}
    site_with(tmp_path, [part("nemencine", ["unrecognised route"]), part("nemezio", [])])
    assert live_report.check(tmp_path, matrix("")) == 1
    output = capsys.readouterr().out
    assert "Much less data than published: nemencine household rows" in output
    assert "New warnings in nemencine" in output
    assert (tmp_path / "warnings.json").is_file()


def test_only_more_than_ten_percent_drop_fails(published):
    def counts(n):
        return {"nemencine": {"places": n, "areas": {"household": n}}}

    assert live_report.compare_counts(counts(9), counts(10)) == 0
    assert live_report.compare_counts(counts(8), counts(10)) == 1


def test_missing_published_warnings_cannot_silence_new_warnings(tmp_path, published, monkeypatch):
    def get(url, timeout):
        if url.endswith("/warnings.json"):
            raise urllib.error.HTTPError(url, 404, "missing", None, None)
        return b'{"sources":{}}'

    monkeypatch.setattr(live_report.http, "get", get)
    site_with(tmp_path / "ukmerges-r", [part("ukmerge", ["new warning"])])
    assert live_report.check(tmp_path, matrix("ukmerges-r")) == 1
