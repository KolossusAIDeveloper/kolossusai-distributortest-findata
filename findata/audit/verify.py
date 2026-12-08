"""
verify_audit_log — CLI command to verify the hash-chain integrity of the audit log.

Usage:
    python -m findata.audit.verify [--log-path logs/audit.jsonl]

Returns exit code 0 if valid, 1 if tampered or corrupt.
"""

import argparse
import sys
from pathlib import Path

from ..storage.file_store import FileStore


def verify_audit_log_cli(log_path: str = "logs/audit.jsonl") -> int:
    """
    Verify the audit log hash chain.
    Returns 0 if valid, 1 if errors found.
    """
    store = FileStore(audit_log=log_path)
    result = store.verify_audit_log()

    print(f"\n{'='*50}")
    print(f"  FinData Audit Log Verification")
    print(f"{'='*50}")
    print(f"  Log path    : {log_path}")
    print(f"  Total records: {result['total_records']}")
    print(f"  Status      : {'✓ VALID' if result['valid'] else '✗ TAMPERED / CORRUPT'}")

    if result["errors"]:
        print(f"\n  Errors found ({len(result['errors'])}):")
        for err in result["errors"][:10]:
            print(f"    seq {err.get('seq','?')}: {err['error']}")

    print(f"{'='*50}\n")

    return 0 if result["valid"] else 1


def main():
    parser = argparse.ArgumentParser(description="Verify FinData audit log hash chain")
    parser.add_argument("--log-path", default="logs/audit.jsonl", help="Path to audit JSONL")
    args = parser.parse_args()
    sys.exit(verify_audit_log_cli(args.log_path))


if __name__ == "__main__":
    main()
