"""Fail only on a critical advisory in a `uv audit` or `npm audit` JSON report.

    python3 audit_gate.py REPORT.json

Exit 0 when no finding is critical; every finding is still printed. Exit 1 when a finding is
critical, when its severity cannot be found (fail closed), or when the report cannot be read.

npm's report has a severity for each package. uv's report has none, so each advisory's GHSA id is
looked up in OSV, the database `uv audit` checks against. Standard library only, so CI runs it with
the runner's python3, outside any service.
"""

import json
import sys
import urllib.request

OSV_URL = "https://api.osv.dev/v1/vulns/{}"
TIMEOUT_SECONDS = 10
BLOCKING = {"critical", "unknown"}


def osv_severity(ghsa_id: str) -> str:
    """The GHSA severity label of one advisory, lowercase: critical, high, moderate or low."""
    with urllib.request.urlopen(OSV_URL.format(ghsa_id), timeout=TIMEOUT_SECONDS) as response:
        advisory = json.load(response)
    return advisory["database_specific"]["severity"].lower()


def uv_findings(report: dict) -> list[tuple[str, str, str]]:
    """(package, advisory id, severity) for each advisory in a uv audit report."""
    findings = []
    severities: dict[str, str] = {}  # one lookup per GHSA id: a PYSEC id and its GHSA alias are the same advisory
    for vulnerability in report["vulnerabilities"]:
        package = f"{vulnerability['dependency']['name']} {vulnerability['dependency']['version']}"
        ids = [vulnerability["id"], *vulnerability.get("aliases", [])]
        ghsa_id = next((i for i in ids if i.startswith("GHSA-")), None)
        if ghsa_id is None:
            severity = "unknown"  # no GHSA id to look up
        elif ghsa_id in severities:
            severity = severities[ghsa_id]
        else:
            try:
                severity = osv_severity(ghsa_id)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                # OSV unreachable, or an answer without a severity: not proven safe, so it blocks.
                print(f"Cannot look up {ghsa_id}: {exc!r}")
                severity = "unknown"
            severities[ghsa_id] = severity
        findings.append((package, vulnerability["id"], severity))
    return findings


def npm_findings(report: dict) -> list[tuple[str, str, str]]:
    """(package, "-", severity) for each vulnerable package in an npm audit report."""
    return [(name, "-", entry["severity"]) for name, entry in report["vulnerabilities"].items()]


def main(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as file:
            report = json.load(file)
    except (OSError, ValueError) as exc:
        print(f"Cannot read the audit report {path}: {exc}")
        return 1

    if isinstance(report, dict) and "auditReportVersion" in report:
        findings = npm_findings(report)
    elif isinstance(report, dict) and isinstance(report.get("vulnerabilities"), list):
        findings = uv_findings(report)
    else:
        print(f"{path} is not a uv audit or npm audit JSON report")
        return 1

    for package, advisory_id, severity in findings:
        print(f"{severity:>9}  {package}  {advisory_id}")

    blocking = [finding for finding in findings if finding[2] in BLOCKING]
    if blocking:
        print(f"FAIL: {len(blocking)} critical or unknown-severity finding(s) in {path}")
        return 1
    print(f"OK: {len(findings)} finding(s) in {path}, none critical")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 audit_gate.py REPORT.json")
        sys.exit(1)
    sys.exit(main(sys.argv[1]))
