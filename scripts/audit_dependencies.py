"""Run pip-audit with one narrow, temporary exception for an unpatched upstream advisory.

The exception is limited to Pillow 13.0.0 / CVE-2026-137940 while the
upstream GitHub advisory lists no patched release. Every other finding,
package version, or scanner error remains a hard failure. Revisit by 2027-01-10.
"""
import json
import subprocess
import sys
from datetime import date

ADVISORY = "CVE-2026-137940"
PILLOW_VERSION = "13.0.0"
REVIEW_BY = date(2027, 1, 10)


def main():
    result = subprocess.run(
        ["pip-audit", "--format=json", "--desc=off", *sys.argv[1:]],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        print(result.stdout or "No known vulnerabilities found.")
        return 0
    if result.returncode != 1 or not result.stdout.strip():
        sys.stderr.write(result.stderr or "pip-audit failed without a vulnerability report.\\n")
        return result.returncode or 1
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError:
        sys.stderr.write(result.stderr or "pip-audit returned invalid JSON.\\n")
        return 1

    findings = []
    tolerated = []
    for dependency in report.get("dependencies", []):
        for vulnerability in dependency.get("vulns", []):
            item = (
                dependency.get("name", "").lower(),
                dependency.get("version", ""),
                vulnerability.get("id", ""),
                vulnerability.get("fix_versions", []),
            )
            if (
                item == ("pillow", PILLOW_VERSION, ADVISORY, [])
                and date.today() < REVIEW_BY
            ):
                tolerated.append(item)
            else:
                findings.append(item)

    for package, version, advisory, fixes in tolerated:
        print(
            f"::warning::Temporary exception: {package} {version} {advisory} "
            f"has no published fix; review by {REVIEW_BY.isoformat()}."
        )
    for package, version, advisory, fixes in findings:
        print(
            f"VULNERABLE: {package} {version} {advisory} "
            f"(fix versions: {', '.join(fixes) or 'none listed'})",
            file=sys.stderr,
        )
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
