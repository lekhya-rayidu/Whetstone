"""Release-scoped applicability for a small, sourced Microsoft catalogue."""

import re


RELEASES = {
    19045: ("Windows 10", "22H2"),
    22631: ("Windows 11", "23H2"),
    26300: ("Windows 11", "26H2"),
}
FIXES = {
    "CVE-2024-30051": {19045: (4412, "KB5037768"), 22631: (3593, "KB5037771")},
    "CVE-2024-30078": {19045: (4529, "KB5039211"), 22631: (3737, "KB5039212")},
    "CVE-2026-97805": {19045: (7807, "KB5126657"), 22631: (7652, "KB5126653"),
                       26300: (9711, "KB5127648")},
    "CVE-2026-145705": {19045: (7940, "KB5134642"), 26300: (10248, "KB5135566")},
    "CVE-2026-105519": {19045: (7943, "KB5143583"), 26300: (10251, "KB5143579")},
}
# Only reviewed same-release cumulative KBs are accepted as KB evidence.
CUMULATIVE = {
    19045: {7846: "KB5131096", 7850: "KB5136493"},
    26300: {9974: "KB5132061", 10075: "KB5132057", 10251: "KB5143579"},
}
HOTPATCH = {
    ("CVE-2026-145705", 26300): ((10185, "KB5135659"), (10187, "KB5143587")),
    ("CVE-2026-105519", 26300): ((10187, "KB5143587"),),
}
RELEASE_FLOOR = {26300: 9457}
EDITIONS = {"Core", "CoreN", "CoreSingleLanguage", "Professional", "ProfessionalN",
            "Enterprise", "EnterpriseN", "Education", "EducationN"}
EDITION_NAMES = {"Core": "Home", "CoreN": "Home N", "CoreSingleLanguage": "Home Single Language",
                 "Professional": "Pro", "ProfessionalN": "Pro N"}
UPDATE_LINKS = {
    "KB5143583": "https://support.microsoft.com/en-us/servicing/os/windows-10/2026/12/"
                 "kb5143583-windows-10-21h2-22h2-security-update",
    "KB5143579": "https://support.microsoft.com/en-us/servicing/os/windows-11/2026/12/"
                 "kb5143579-windows-11-24h2-25h2-26h2-security-update",
    "KB5143587": "https://support.microsoft.com/en-us/servicing/os/hotpatch/windows-11/2026/"
                 "kb5143587-windows-11-24h2-25h2-26h2-security-update",
}


def update_link(kb):
    return UPDATE_LINKS.get(kb, f"https://support.microsoft.com/help/{kb[2:]}")


def local_os_servicing():
    """Read only the edition, release and servicing build from the native registry view."""
    import winreg

    names = {"EditionID": "edition", "InstallationType": "installation", "DisplayVersion": "release",
             "CurrentBuildNumber": "build", "UBR": "revision"}
    result = {}
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", 0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            for name, field in names.items():
                try:
                    result[field] = winreg.QueryValueEx(key, name)[0]
                except OSError:
                    continue
    except OSError:
        pass
    return result


def number(value):
    value = str(value)
    return int(value) if re.fullmatch(r"[0-9]{1,8}", value) else None


def assess_os(evidence, hotfix_ids):
    build = number(evidence.get("build"))
    revision = number(evidence.get("revision"))
    identity = RELEASES.get(build)
    kbs = {kb.strip().upper() for kb in hotfix_ids if isinstance(kb, str)}
    edition, release, installation = (evidence.get(key) for key in ("edition", "release", "installation"))
    complete = build is not None and all(isinstance(item, str) and item.strip()
                                         for item in (edition, release, installation))
    coherent = evidence.get("build_consistent", True) and (identity is None or release == identity[1])
    covered = complete and coherent and installation == "Client" and edition in EDITIONS and identity
    updates = dict(fix for fixes in FIXES.values() if (fix := fixes.get(build)) is not None)
    updates.update(CUMULATIVE.get(build, {}))
    rows = []
    for cve, fixes in FIXES.items():
        state, reason = "unknown", "Edition, release or build evidence is missing or inconsistent."
        row = {
            "id": cve, "severity": "Critical" if cve == "CVE-2026-105519" else "Important",
            "source": f"https://msrc.microsoft.com/update-guide/vulnerability/{cve}",
            "recommendation": "Confirm the edition, servicing build and cumulative updates in Windows Update history.",
        }
        fix = fixes.get(build)
        if complete and coherent and (not covered or fix is None):
            state, reason = "unsupported", "This edition or release has no reviewed rule for this CVE."
            row["recommendation"] = "Check Microsoft’s advisory for this product and servicing channel."
        if covered and fix:
            family = identity[0]
            fixed, kb = fix
            hotpatches = HOTPATCH.get((cve, build), ())
            hotpatch = hotpatches[0] if hotpatches else None
            known = sorted((rev, update) for rev, update in updates.items() if update in kbs)
            observed_hotpatches = [(rev, update) for rev, update in hotpatches if update in kbs]
            known.extend(observed_hotpatches)
            revision_hotpatch = dict(hotpatches).get(revision)
            release_kb = updates.get(revision) or revision_hotpatch
            row.update(product=f"{family} {EDITION_NAMES.get(edition, edition)} {release}",
                       fixed_build=f"{build}.{fixed}", fixed_kb=kb,
                       update_source=update_link(kb),
                       observed_catalogue_kbs=[update for _, update in known])
            if release_kb:
                row["published_kb_for_observed_build"] = release_kb
                row["observed_build_source"] = update_link(release_kb)
            if hotpatch:
                row["hotpatch_fix"] = {"build": f"{build}.{hotpatch[0]}", "kb": hotpatch[1],
                                       "source": update_link(hotpatch[1])}
            if revision is not None and any(rev > revision for rev, _ in known):
                reason = "The installed KB evidence conflicts with the reported servicing revision."
            elif revision is not None and revision >= fixed:
                state, reason = "not_affected", "The same-release servicing revision is at or above the fixed build."
            elif revision_hotpatch or observed_hotpatches:
                if edition.startswith("Core"):
                    reason = "Hotpatch evidence is inconsistent with the Home edition."
                else:
                    state, reason = "not_affected", "Evidence matches the Microsoft-listed hotpatch fix."
            elif hotpatch and revision is not None and hotpatch[0] < revision < fixed and revision not in updates:
                reason = "The revision falls between the reviewed hotpatch and cumulative fix builds."
            elif revision is not None and revision < RELEASE_FLOOR.get(build, 0):
                reason = "The revision is earlier than the reviewed public release history."
            elif revision is not None:
                state, reason = "affected", "The same-release servicing revision is below the fixed build."
            elif any(rev >= fixed for rev, _ in known):
                state, reason = "not_affected", "The installed KB list contains this fix or a verified later cumulative update."
            else:
                reason = "The servicing revision is missing and the installed KB list does not establish a fix."
            if cve == "CVE-2026-105519" and state != "not_affected":
                configured = evidence.get("iis_affected_configuration")
                if configured is False:
                    state, reason = "not_affected", "Independent evidence rules out the affected IIS configuration."
                elif state == "affected" and configured is not True:
                    state, reason = "unknown", "Build is below the fix; affected IIS configuration is unverified."
                    row["recommendation"] = (
                        "Have the service owner verify IIS applicability and install the applicable "
                        "out-of-band or later cumulative security update through approved servicing."
                    )
            if state == "affected":
                row["recommendation"] = (
                    "Install the latest applicable security cumulative update through approved servicing. "
                    "If the release is out of support, move to a supported release or use applicable ESU coverage."
                )
            elif state == "not_affected":
                row["recommendation"] = "Continue routine servicing for this release."
        row.update(state=state, reason=reason)
        rows.append(row)
    return rows
