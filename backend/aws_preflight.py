"""Preflight check before pointing AWSense at a real AWS account.

Why this exists: every collector in Boto3TelemetryProvider catches AWS errors,
logs a warning and returns an empty list. A missing permission or bad
credentials therefore produces an empty dashboard, not an error. This script
runs each collector, captures those swallowed warnings, and reports them.

Usage (from the backend/ directory, with your AWS credentials configured):

    set AWS_REGION=us-east-1
    set AWS_PROFILE=awsense-readonly        (or use env-var credentials)
    python aws_preflight.py

    python aws_preflight.py --source mock   # dry-run the checks without AWS

Exit code: 0 = no failures, 1 = at least one collector failed, 2 = could not
authenticate to AWS at all.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections import Counter
from pathlib import Path

try:  # backend loads .env the same way; harmless if python-dotenv is absent
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

from app.services.telemetry_provider import get_telemetry_provider

LOGGER_NAME = "app.services.telemetry_provider"

# Hints shown when a collector returns nothing *without* an error.
EMPTY_HINTS = {
    "resources": "No EC2/EBS/RDS/S3 found in this region. Check AWS_REGION and that the account has resources.",
    "metrics": "No CloudWatch datapoints. Needs running EC2 instances with recent metrics.",
    "cloudtrail": "No management events returned. Check the account has recent activity.",
    "cost": "No cost data. Cost Explorer must be enabled on the account (can take up to 24h) and the account needs spend.",
    "traffic": "No ALB/WAF metrics. Expected if the account has no load balancer or web ACL.",
}
# Empty is a normal outcome for these, so it is a WARN, never a FAIL.
OPTIONAL = {"traffic"}


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def _sqlite_file() -> Path | None:
    url = os.getenv("DATABASE_URL") or ""
    if not url:
        return Path(__file__).resolve().parent / "awsense.db"
    if url.startswith("sqlite:///"):
        return Path(url.removeprefix("sqlite:///"))
    return None  # non-SQLite database: cannot check from here


def check_identity(provider) -> tuple[bool, str]:
    """Confirm credentials work and say WHICH account they point at."""
    from botocore.config import Config

    try:
        sts = provider.get_session().client(
            "sts", config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 1})
        )
        ident = sts.get_caller_identity()
        return True, f"account {ident['Account']}  |  {ident['Arn']}"
    except Exception as exc:  # noqa: BLE001 - any failure here means "cannot authenticate"
        return False, f"{type(exc).__name__}: {exc}"


def run_collectors(provider) -> list[dict]:
    """Run every collector once, capturing warnings the provider swallows."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.WARNING)
    capture = _Capture()
    logger.addHandler(capture)

    steps = [
        ("resources", provider.get_resources),
        ("metrics", provider.get_metrics),
        ("cloudtrail", provider.get_cloudtrail_events),
        ("cost", provider.get_cost_usage),
        ("traffic", provider.get_traffic_logs),
    ]
    results: list[dict] = []
    try:
        for name, fn in steps:
            capture.messages.clear()
            try:
                data = fn()
                error = None
            except Exception as exc:  # noqa: BLE001
                data, error = [], f"{type(exc).__name__}: {exc}"
            warnings = list(capture.messages)
            if error or warnings:
                status = "FAIL"
            elif not data:
                status = "WARN"
            else:
                status = "OK"
            results.append(
                {"name": name, "count": len(data), "status": status,
                 "problems": ([error] if error else []) + warnings, "data": data}
            )
    finally:
        logger.removeHandler(capture)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default="aws", choices=["aws", "mock"],
                        help="'mock' dry-runs the checks without touching AWS")
    args = parser.parse_args(argv)

    provider = get_telemetry_provider(args.source)
    print(f"Source: {args.source}   Region: {os.getenv('AWS_REGION', 'us-east-1')}   "
          f"Profile: {os.getenv('AWS_PROFILE') or '(default credential chain)'}")

    if args.source == "aws":
        ok, detail = check_identity(provider)
        print(f"\n[identity] {'OK  ' if ok else 'FAIL'} {detail}")
        if not ok:
            print("\nCannot authenticate. Check AWS_PROFILE / AWS_ACCESS_KEY_ID / SSO login, then re-run.")
            return 2
        print("           Confirm this is the account you intend to monitor.")

    print("\nCollectors:")
    results = run_collectors(provider)
    for r in results:
        print(f"  [{r['status']:<4}] {r['name']:<11} {r['count']:>5} records")
        for problem in r["problems"]:
            print(f"           - {problem}")
        if r["status"] == "WARN":
            print(f"           ? {EMPTY_HINTS[r['name']]}")

    resources = next(r for r in results if r["name"] == "resources")["data"]
    if resources:
        by_type = Counter(str(x.get("resource_type", "unknown")) for x in resources)
        print("\nResources by type: " + ", ".join(f"{k}={v}" for k, v in sorted(by_type.items())))

    db = _sqlite_file()
    if db is not None and db.exists() and db.stat().st_size > 0:
        print(f"\n[database] WARN {db} already exists.\n"
              "           Startup seeding is skipped when the database already has resources,\n"
              "           so the app would keep showing OLD (mock) data. Stop the backend and\n"
              "           delete this file before the first live start.")

    failures = [r for r in results if r["status"] == "FAIL"]
    hard_empty = [r for r in results if r["status"] == "WARN" and r["name"] not in OPTIONAL]
    print()
    if failures:
        print(f"RESULT: FAIL - {len(failures)} collector(s) errored. The dashboard would be missing that data.")
        print("        Most likely a missing IAM permission: compare with awsense-readonly-policy.json.")
        return 1
    if hard_empty:
        print("RESULT: PASS WITH WARNINGS - no errors, but some collectors returned nothing (see hints above).")
        return 0
    print("RESULT: PASS - all collectors returned data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
