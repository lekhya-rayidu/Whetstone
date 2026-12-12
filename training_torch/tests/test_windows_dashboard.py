import json
from contextlib import contextmanager
from hashlib import sha256
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from training_torch import windows_dashboard as dashboard


@pytest.fixture
def local_dashboard():
    with dashboard.create_server(0) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_recorded_view_never_runs_inference(local_dashboard, monkeypatch):
    monkeypatch.setattr(dashboard, "dashboard_data", lambda: {"tests_passed": 206})

    def unexpected_inference():
        pytest.fail("Loading recorded evidence started inference")

    monkeypatch.setattr(dashboard, "live_check", unexpected_inference)
    with urlopen(local_dashboard) as response:
        assert b"Recorded Results" in response.read()
    with urlopen(local_dashboard + "/api/recorded") as response:
        assert json.load(response)["tests_passed"] == 206
    with pytest.raises(HTTPError, match="404"):
        urlopen(local_dashboard + "/data/raw-report.json")


def test_one_live_request_requires_dashboard_origin(local_dashboard, monkeypatch):
    calls = []

    def predict(_):
        calls.append(1)
        return {"raw_model": "false", "driver": True, "validation": "mismatch"}

    @contextmanager
    def model():
        calls.append("load")
        yield object()

    monkeypatch.setattr(dashboard, "open_live_predictor", model)
    monkeypatch.setattr(dashboard, "live_check", predict)
    endpoint = local_dashboard + "/api/live"
    with pytest.raises(HTTPError, match="403"):
        urlopen(Request(endpoint, method="POST", headers={"Origin": "https://example.org"}))
    with urlopen(Request(endpoint, method="POST", headers={"Origin": local_dashboard})) as response:
        assert json.load(response)["validation"] == "mismatch"
    with urlopen(Request(endpoint, method="POST", headers={"Origin": local_dashboard})) as response:
        assert json.load(response)["warm_runtime"] is True
    assert calls == ["load", 1, 1]


def test_policy_report_requires_matching_selection_and_exposes_only_presentation_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard, "ROOT", tmp_path)
    monkeypatch.setattr(dashboard, "DATA", tmp_path)
    selection = {"model": "improved", "configuration": "compact/raw"}
    report = {"status": "complete", "selected": selection, "model_sha256": {"improved": "test-digest"}}
    development = tmp_path / "generalization-development-001" / "results.json"
    confirmation = tmp_path / "generalization-confirmation-001" / "results.json"
    for path in (development, confirmation):
        path.parent.mkdir()
    development.write_text(json.dumps({**report, "split": "development"}), encoding="utf-8")
    report.update(split="confirmation", selection_sha256="stale", runs={"improved:compact/raw": {
        "metrics": {"total": 1}, "performance": {}, "cases": [{
            "domain": "fixture", "rule": "all", "expected": "true", "raw": "false", "answer": "false",
            "observations": {"private": "not part of presentation"},
        }],
    }})
    confirmation.write_text(json.dumps(report), encoding="utf-8")
    assert dashboard.generalization_data() is None
    report["selection_sha256"] = sha256(development.read_bytes()).hexdigest()
    confirmation.write_text(json.dumps(report), encoding="utf-8")
    observed = dashboard.generalization_data()
    assert observed["cases"][0]["raw"] == "false"
    assert observed["cases"][0]["expected"] == "true"
    assert "observations" not in observed["cases"][0]
