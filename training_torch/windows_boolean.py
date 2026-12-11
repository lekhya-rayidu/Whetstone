"""Synthetic, offline decisions over the Whetstone Windows telemetry schema."""

from itertools import product
import json
from pathlib import Path

SYSTEM = "You assess Windows defensive telemetry using the supplied facts and rule."
FIELDS = {
    "A": ("security_log_enabled", "Security log enabled"),
    "B": ("command_line_logging", "Process command-line logging enabled"),
    "C": ("scriptblock_logging", "PowerShell script block logging enabled"),
    "D": ("module_logging", "PowerShell module logging enabled"),
    "E": ("transcription", "PowerShell transcription enabled"),
    "F": ("sysmon_installed", "Sysmon installed"),
}

# Each rule is a disjunction of conjunctions. Lowercase denotes a false fact.
RULES = {
    "both": ("Are both the Security log and command-line logging enabled?", ("AB",)),
    "either": ("Is at least one of script block logging or module logging enabled?", ("C", "D")),
    "gap": ("Is Sysmon installed while PowerShell transcription is disabled?", ("Fe",)),
    "either_gap": ("Is at least one of the Security log or command-line logging disabled?", ("a", "b")),
    "exactly_one": ("Is exactly one of module logging and transcription enabled?", ("De", "dE")),
    "fallback": (
        "Is the Security log enabled, with script block logging enabled or Sysmon installed (or both)?",
        ("AC", "AF"),
    ),
    "threshold": (
        "Are at least two of command-line logging, module logging, and transcription enabled?",
        ("BD", "BE", "DE"),
    ),
}
TRAIN_RULES = ("both", "either", "gap", "either_gap")

# Hand-labeled cases, checked against the executable rule table by evaluate().
# Each fact vector is reserved across every training rule. Each family has two
# true and two false cases. The last three families test unseen compositions.
HOLDOUT = {
    "both": [("110001", True), ("111010", True), ("100111", False), ("010110", False)],
    "either": [("001001", True), ("100101", True), ("110011", False), ("000010", False)],
    "gap": [("101001", True), ("010001", True), ("011011", False), ("101100", False)],
    "either_gap": [("011100", True), ("101011", True), ("110100", False), ("111111", False)],
    "exactly_one": [("000100", True), ("001010", True), ("010000", False), ("001111", False)],
    "fallback": [("111000", True), ("100001", True), ("110010", False), ("011101", False)],
    "threshold": [("010100", True), ("100110", True), ("001000", False), ("000101", False)],
}


def oracle(rule, evidence):
    values = [evidence.get(field) for field, _ in FIELDS.values()]
    if any(type(value) is not bool for value in values):
        raise ValueError("A complete Boolean telemetry fixture is required.")
    return any(
        all(evidence[FIELDS[key.upper()][0]] is key.isupper() for key in clause)
        for clause in RULES[rule][1]
    )


def fixture_evidence(bits):
    """Generate the same report shape as the adapter, without running probes."""
    from whetstone.adapters.windows import assess_telemetry

    security, cmdline, scriptblock, module, transcription, sysmon = map(
        lambda bit: bit == "1", bits
    )
    report = assess_telemetry(
        sysmon={"installed": sysmon},
        logs=[{"log": "Security", "enabled": security}],
        audit={},
        ps_logging={
            "cmdline_audit": cmdline,
            "scriptblock": scriptblock,
            "module_logging": module,
            "transcription": transcription,
        },
    )
    return observation_evidence(report)


def observation_evidence(payload):
    """Select only explicit Boolean values from a detect.telemetry payload."""
    evidence = {
        field: payload.get(field)
        for field, _ in FIELDS.values()
        if field != "sysmon_installed"
    }
    sysmon = payload.get("sysmon")
    evidence["sysmon_installed"] = sysmon.get("installed") if isinstance(sysmon, dict) else None
    if any(type(value) is not bool for value in evidence.values()):
        raise ValueError("A complete Boolean telemetry fixture is required.")
    return evidence


def messages(case):
    facts = "\n".join(
        f"{description} = {json.dumps(case['evidence'][field])}"
        for field, description in FIELDS.values()
    )
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": (
                f"Reported telemetry:\n{facts}\n"
                f"{RULES[case['rule']][0]}\n"
                "Return exactly one JSON Boolean: true or false."
            ),
        },
    ]


def case_for(rule, bits, gold):
    return {"id": f"{rule}-{bits}", "rule": rule, "evidence": fixture_evidence(bits), "gold": gold}


def build_dataset(directory: Path):
    reserved = {bits for cases in HOLDOUT.values() for bits, _ in cases}
    train = []
    for vector in product("01", repeat=len(FIELDS)):
        bits = "".join(vector)
        if bits not in reserved:
            evidence = fixture_evidence(bits)
            for rule in TRAIN_RULES:
                train.append(case_for(rule, bits, oracle(rule, evidence)))
    holdout = [
        case_for(rule, bits, gold)
        for rule, items in HOLDOUT.items()
        for bits, gold in items
    ]
    check_outcomes(holdout)
    directory.mkdir(parents=True, exist_ok=False)
    for path, cases in (
        (directory / "train" / "defensive.jsonl", train),
        (directory / "eval" / "defensive.jsonl", holdout),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as output:
            for case in cases:
                output.write(json.dumps(case) + "\n")
    return train, holdout


def read_cases(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def evaluated_cases(path):
    cases = read_cases(path)
    check_outcomes(cases)
    return cases


def check_outcomes(cases):
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Evaluation requires nonempty cases with unique IDs.")
    for case in cases:
        expected = oracle(case["rule"], case["evidence"])
        if case["gold"] is not expected:
            raise ValueError(f"Gold/oracle disagreement for {case['id']}")


def score(cases, predict):
    rows = []
    counts = {}
    for case in cases:
        raw = predict(messages(case))
        answer = {"true": True, "false": False}.get(raw.strip())
        correct = answer is case["gold"]
        group = counts.setdefault(case["rule"], {"total": 0, "correct": 0, "invalid": 0})
        group["total"] += 1
        group["correct"] += correct
        group["invalid"] += answer is None
        rows.append({
            "id": case["id"], "gold": case["gold"], "output": raw,
            "answer": answer, "correct": correct,
        })
    return {
        "total": len(rows),
        "correct": sum(row["correct"] for row in rows),
        "invalid": sum(row["answer"] is None for row in rows),
        "by_rule": counts,
        "cases": rows,
    }
