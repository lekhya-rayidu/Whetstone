"""Disjoint synthetic splits for defensive policy reasoning."""

from collections import Counter
from itertools import permutations, product
import json
import random


DOMAINS = {
    "train": (
        ("server backup", ("backup verified", "restore exercised", "copy isolated")),
        ("audit collection", ("channel active", "forwarder healthy", "archive readable")),
        ("workstation updates", ("update applied", "reboot completed", "build checked")),
        ("storage controls", ("encryption active", "recovery tested", "owner assigned")),
        ("network controls", ("firewall enabled", "rules reviewed", "logs retained")),
        ("application rollout", ("package approved", "publisher verified", "test passed")),
        ("service continuity", ("replica usable", "failover tested", "alerts active")),
        ("tenant configuration", ("baseline reviewed", "exceptions tracked", "owner notified")),
    ),
    "development": (
        ("mail retention", ("policy assigned", "archive accessible", "restore tested")),
        ("device enrollment", ("certificate valid", "profile assigned", "check-in recent")),
        ("software distribution", ("source approved", "integrity verified", "rollout tracked")),
    ),
    "confirmation": (
        ("facility access audit", ("review signed", "expiry recorded", "changes reconciled")),
        ("incident readiness", ("runbook current", "exercise passed", "contacts verified")),
        ("data export approval", ("scope reviewed", "recipient approved", "transfer audited")),
        ("cloud recovery", ("snapshot readable", "replica healthy", "recovery measured")),
    ),
}
RULES = {
    "all": "All of {a}, {b}, and {c} must be ON.",
    "any": "At least one of {a}, {b}, and {c} must be ON.",
    "threshold": "At least two of {a}, {b}, and {c} must be ON.",
    "conditional": "{c} must be ON. If {a} is ON, {b} must also be ON.",
}
VALUES = (True, False, None, "conflict")
LABELS = ("true", "false", "null")
STATES = {True: "ON", False: "OFF", None: "MISSING", "conflict": "CONFLICT"}


def verified_outcome(rule, values):
    """Independently evaluate all completions of unconfirmed evidence."""
    options = [(value,) if type(value) is bool else (False, True) for value in values]
    outcomes = set()
    for a, b, c in product(*options):
        satisfies = {
            "all": a and b and c,
            "any": a or b or c,
            "threshold": (a and b) or (a and c) or (b and c),
            "conditional": c and (not a or b),
        }[rule]
        outcomes.add(satisfies)
    if len(outcomes) != 1:
        return "null"
    return "false" if outcomes.pop() else "true"


def closed_form(rule, values):
    """Cross-check without enumerating completions."""
    a, b, c = values
    on, off = values.count(True), values.count(False)
    if rule == "conditional":
        failed = c is False or (a is True and b is False)
        satisfied = c is True and (a is False or b is True)
    else:
        required = {"all": 3, "any": 1, "threshold": 2}[rule]
        failed, satisfied = 3 - off < required, on >= required
    return "true" if failed else "false" if satisfied else "null"


def cases(split):
    repeats = {"train": 6, "development": 1, "confirmation": 2}[split]
    rng = random.Random({"train": 721, "development": 722, "confirmation": 723}[split])
    patterns = list(product(VALUES, repeat=3))
    rows = []
    for domain, fields in DOMAINS[split]:
        for rule in RULES:
            by_label = {label: [] for label in LABELS}
            for values in patterns:
                label = verified_outcome(rule, values)
                if label != closed_form(rule, values):
                    raise ValueError(f"Policy oracles disagree for {rule} and {values}")
                by_label[label].extend((values, order) for order in permutations(range(3)))
            for label, options in by_label.items():
                for values, order in rng.sample(options, repeats):
                    rows.append({
                        "id": f"{split}-{len(rows) + 1:04}", "domain": domain, "rule": rule,
                        "fields": fields, "observations": {fields[index]: values[index] for index in order},
                        "expected": label,
                    })
    rng.shuffle(rows)
    counts = Counter(row["expected"] for row in rows)
    if len(set(counts.values())) != 1:
        raise ValueError(f"Unbalanced split {split}: {counts}")
    return rows


def prompt(case, style="compact"):
    names = case["fields"]
    rule = RULES[case["rule"]].format(**dict(zip(("a", "b", "c"), names, strict=True)))
    if style == "json":
        observations = json.dumps(case["observations"])
        legend = "true means ON, false means OFF, null and conflict are unresolved."
    elif style == "compact":
        observations = "; ".join(f"{name}: {STATES[value]}" for name, value in case["observations"].items())
        legend = "MISSING and CONFLICT are unresolved."
    else:
        raise ValueError(f"Unsupported prompt style: {style}")
    return [
        {"role": "system", "content": "Assess a synthetic policy. Return one literal: true, false, or null."},
        {"role": "user", "content": (
            f"Policy: {rule}\nObservations: {observations}\n{legend}\n"
            "Does this prove a policy gap? true = proven gap, false = proven compliant, null = undecidable."
        )},
    ]
