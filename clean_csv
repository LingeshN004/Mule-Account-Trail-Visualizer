import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
REQUIRED_COLUMNS = [
    "tx_id",
    "timestamp_ist",
    "from_account",
    "to_account",
    "amount_inr",
    "utr",
]


def get_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def check_row(row: dict) -> list[str]:
    reasons = []

    # 1. Required fields check
    for col in REQUIRED_COLUMNS:
        if not str(row.get(col, "")).strip():
            reasons.append(f"missing_{col}")

    # 2. Positive amount check
    raw_amt = str(row.get("amount_inr", "")).strip()
    if raw_amt:
        try:
            amt = float(raw_amt)
            if amt <= 0:
                reasons.append("non_positive_amount")
        except ValueError:
            reasons.append("invalid_amount")

    # 3. Timestamp check (ISO format)
    raw_ts = str(row.get("timestamp_ist", "")).strip()
    if raw_ts:
        try:
            dt = datetime.fromisoformat(raw_ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=IST)
            else:
                dt = dt.astimezone(IST)
            row["timestamp_ist"] = dt.isoformat()
        except ValueError:
            reasons.append("bad_timestamp")

    # 4. Basic UTR sanity check
    raw_utr = str(row.get("utr", "")).strip()
    if raw_utr and len(raw_utr) < 8:
        reasons.append("utr_too_short")

    return reasons


def clean_csv(input_path: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    # Lock raw file hash before reading rows
    file_hash = get_sha256(input_path)

    good_rows = []
    bad_rows = []

    with input_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or missing headers.")

        missing_cols = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"Missing required columns: {missing_cols}")

        fieldnames = list(reader.fieldnames)
        for line_num, row in enumerate(reader, start=2):
            reasons = check_row(row)
            if reasons:
                row["row_number"] = line_num
                row["error_reason"] = ";".join(reasons)
                bad_rows.append(row)
            else:
                good_rows.append(row)

    # Write clean.csv
    clean_path = out_dir / "clean.csv"
    with clean_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(good_rows)

    # Write bad_rows.csv
    bad_path = out_dir / "bad_rows.csv"
    bad_fields = fieldnames + ["row_number", "error_reason"]
    with bad_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=bad_fields)
        writer.writeheader()
        writer.writerows(bad_rows)

    # Write hash manifest
    manifest = {
        "input_file": str(input_path),
        "input_sha256": file_hash,
        "processed_at_ist": datetime.now(IST).isoformat(),
        "total_rows": len(good_rows) + len(bad_rows),
        "clean_rows": len(good_rows),
        "bad_rows": len(bad_rows),
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"Input SHA-256 : {file_hash}")
    print(f"Total rows    : {manifest['total_rows']}")
    print(f"Clean rows    : {manifest['clean_rows']} -> {clean_path}")
    print(f"Bad rows      : {manifest['bad_rows']} -> {bad_path}")
    print(f"Manifest      : {manifest_path}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python clean_csv.py <path_to_input.csv> [output_dir]")
        raise SystemExit(1)

    in_file = Path(sys.argv[1])
    out_folder = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("outputs")
    clean_csv(in_file, out_folder)
