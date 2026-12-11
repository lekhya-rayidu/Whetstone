import pytest

from training_torch.windows_lab import os_examples, seeded_checks
from training_torch.windows_os_cve import assess_os


@pytest.mark.parametrize(("build", "release", "revision", "hotfixes", "expected"), [
    (19045, "22H2", 4411, [], ["affected", "affected"]),
    (19045, "22H2", 4412, ["KB5037768"], ["not_affected", "affected"]),
    (19045, "22H2", 4529, ["KB5039211"], ["not_affected", "not_affected"]),
    (22631, "23H2", 3738, [], ["not_affected", "not_affected"]),
    (22631, "23H2", None, ["kb5039212"], ["not_affected", "not_affected"]),
    (22631, "23H2", None, ["KB9999999"], ["unknown", "unknown"]),
    (22631, "23H2", 3500, ["KB5039212"], ["unknown", "unknown"]),
    (22631, "24H2", 4000, [], ["unknown", "unknown"]),
])
def test_applicability(build, release, revision, hotfixes, expected):
    identity = {"build": build, "release": release, "revision": revision,
                "edition": "Professional", "installation": "Client"}
    assert [row["state"] for row in assess_os(identity, hotfixes)][:2] == expected
    identity["edition"] = "ServerStandard"
    state = "unknown" if release == "24H2" else "unsupported"
    assert {row["state"] for row in assess_os(identity, hotfixes)} == {state}


def test_os_demo_independent_labels():
    assert len(os_examples()) == 5


@pytest.mark.parametrize(("revision", "kbs", "expected"), [
    (9974, ["KB5132061"], "affected"),
    (10185, [], "unknown"),
    (10190, [], "unknown"),
    (10248, [], "not_affected"),
    (10251, [], "not_affected"),
    (None, ["KB5143579"], "not_affected"),
    (None, ["KB5135659"], "unknown"),
    (None, ["KB5134642"], "unknown"),
    (9974, ["KB5143579"], "unknown"),
])
def test_microsoft_december_cumulative_and_hotpatch_paths(revision, kbs, expected):
    host = {"build": 26300, "release": "26H2", "installation": "Client",
            "edition": "Core", "revision": revision}
    rows = {row["id"]: row for row in assess_os(host, kbs)}
    december = rows["CVE-2026-145705"]
    assert december["state"] == expected
    assert december["product"] == "Windows 11 Home 26H2"
    assert rows["CVE-2024-30051"]["state"] == "unsupported"
    if revision == 10251:
        assert december["published_kb_for_observed_build"] == "KB5143579"
        assert december["observed_catalogue_kbs"] == []


def test_windows10_december_update_and_windows11_enterprise_hotpatch():
    w10 = {"build": 19045, "release": "22H2", "installation": "Client",
           "edition": "Core", "revision": 7850}
    assert [row["state"] for row in assess_os(w10, ["KB5136493"])] == [
        "not_affected", "not_affected", "not_affected", "affected", "unknown",
    ]
    w10["revision"] = None
    assert [row["state"] for row in assess_os(w10, ["KB5134642"])] == ["not_affected"] * 4 + ["unknown"]
    w11 = {"build": 26300, "release": "26H2", "installation": "Client", "edition": "Enterprise"}
    assert assess_os(w11, ["KB5135659"])[-2]["state"] == "not_affected"
    assert [row["state"] for row in assess_os(w11, ["KB5143587"])[-2:]] == [
        "not_affected", "not_affected",
    ]


def test_iis_uses_component_evidence_and_separate_oob_fix():
    host = {"build": 26300, "edition": "Core", "release": "26H2",
            "installation": "Client", "revision": 10248}
    assert assess_os(host, ["KB5135566"])[-1]["state"] == "unknown"
    assert assess_os({**host, "iis_affected_configuration": True}, [])[-1]["state"] == "affected"
    assert assess_os({**host, "iis_affected_configuration": False}, [])[-1]["state"] == "not_affected"
    host["revision"] = 10251
    assert assess_os(host, ["KB5143579"])[-1]["state"] == "not_affected"


def test_seeded_scoring_counts_wrong_and_uncertain_outputs_without_prompt_labels():
    outputs = iter(["true", "true", "false", "null", "false", "false", "false", "invalid", "null"])
    prompts = []

    def predict(chat):
        prompts.append(chat[1]["content"])
        return next(outputs)

    rows = seeded_checks(predict)
    assert [row["outcome"] for row in rows] == [
        "correctly_identified", "false_positive", "unsupported_assertion",
        "correct_uncertainty", "missed", "correctly_rejected", "correctly_rejected",
        "invalid", "model_uncertainty",
    ]
    assert all("Observations:" in prompt and "expected" not in prompt for prompt in prompts)
