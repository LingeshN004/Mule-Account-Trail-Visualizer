import argparse
import csv
import json
import sys
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

from flag_patterns import (
    compute_risk_scores,
    detect_mule_patterns,
    load_transactions,
    write_flags_report,
)


def build_trail(
    clean_csv_path: Path,
    out_json_path: Path,
    seed_account: str = "ACCT_V1",
    flags_out_path: Path | None = None,
    window_minutes: int = 15,
    retention_ratio: float = 0.5,
) -> None:
    rows = []
    with clean_csv_path.open("r", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["_dt"] = datetime.fromisoformat(r["timestamp_ist"])
            r["_amt"] = float(r["amount_inr"])
            rows.append(r)

    rows.sort(key=lambda r: r["_dt"])

    inflow = defaultdict(float)
    outflow = defaultdict(float)
    adj = defaultdict(set)
    tx_by_acct = defaultdict(list)

    for r in rows:
        src = r["from_account"].strip()
        dst = r["to_account"].strip()
        amt = r["_amt"]
        outflow[src] += amt
        inflow[dst] += amt
        adj[src].add(dst)
        tx_by_acct[src].append(("out", r))
        tx_by_acct[dst].append(("in", r))

    accounts = sorted(set(inflow) | set(outflow))

    hops = {seed_account: 0} if seed_account in accounts else {}
    q = deque([seed_account]) if seed_account in hops else deque()
    while q:
        cur = q.popleft()
        for nxt in sorted(adj.get(cur, [])):
            if nxt not in hops:
                hops[nxt] = hops[cur] + 1
                q.append(nxt)

    in_two_cycle = set()
    for a in accounts:
        for b in adj.get(a, []):
            if a in adj.get(b, []):
                in_two_cycle.add(a)
                in_two_cycle.add(b)

    nodes = []
    for acct in accounts:
        inc = inflow[acct]
        out = outflow[acct]
        retained = round(inc - out, 2)

        events = sorted(tx_by_acct[acct], key=lambda item: item[1]["_dt"])
        fast_pass = False
        last_in = None
        for kind, tx in events:
            if kind == "in":
                last_in = tx["_dt"]
            elif kind == "out" and last_in is not None:
                if (tx["_dt"] - last_in).total_seconds() <= window_minutes * 60:
                    fast_pass = True
                    break

        tags = []
        if retained > 0:
            tags.append("retained_funds")
        if fast_pass:
            tags.append("fast_pass_through")
        if acct in in_two_cycle:
            tags.append("in_cycle")
        if inc > 0 and out == 0:
            tags.append("sink_or_cashout_candidate")

        nodes.append({
            "account": acct,
            "hop": hops.get(acct),
            "inflow_inr": round(inc, 2),
            "outflow_inr": round(out, 2),
            "retained_inr": retained,
            "tags": tags,
        })

    edges = [
        {
            "tx_id": r["tx_id"],
            "from": r["from_account"],
            "to": r["to_account"],
            "amount_inr": r["_amt"],
            "timestamp_ist": r["timestamp_ist"],
            "utr": r["utr"],
        }
        for r in rows
    ]

    payload = {
        "seed_account": seed_account,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }

    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    out_json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    txs = load_transactions(clean_csv_path)
    flags = detect_mule_patterns(
        txs,
        window_minutes=window_minutes,
        retention_ratio=retention_ratio,
    )
    risk_scores = compute_risk_scores(flags)
    report_path = flags_out_path or (out_json_path.parent / "flags_report.json")
    write_flags_report(report_path, clean_csv_path, len(txs), flags, scores)

    print(f"Nodes: {len(nodes)} | Edges: {len(edges)} -> {out_json_path}")
    print(f"Flags report -> {report_path}")
    for n in sorted(nodes, key=lambda x: (-x["retained_inr"], x["hop"] if x["hop"] is not None else 999)):
        print(
            f"  {n['account']:8s} | hop={str(n['hop']):4s} | "
            f"in={n['inflow_inr']:9.0f} | out={n['outflow_inr']:9.0f} | "
            f"ret={n['retained_inr']:9.0f} | tags={','.join(n['tags'])}"
        )
    for entry in risk_scores:
        print(f"  RISK {entry['account']:8s} | score={entry['risk_score']:3d} | {','.join(entry['reasons'])}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and not sys.argv[1].startswith("-"):
        clean_file = Path(sys.argv[1])
        out_file = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("outputs/trail.json")
        seed = sys.argv[3] if len(sys.argv) > 3 else "ACCT_V1"
        build_trail(clean_file, out_file, seed)
    else:
        parser = argparse.ArgumentParser(description="Build mule trail and export flag report.")
        parser.add_argument("--input", type=Path, default=Path("outputs/clean.csv"))
        parser.add_argument("--out-json", type=Path, default=Path("outputs/trail.json"))
        parser.add_argument("--out-flags", type=Path, default=Path("outputs/flags_report.json"))
        parser.add_argument("--seed", type=str, default="ACCT_V1")
        parser.add_argument("--window-minutes", type=int, default=15)
        parser.add_argument("--retention-ratio", type=float, default=0.5)
        args = parser.parse_args()
        build_trail(
            args.input,
            args.out_json,
            args.seed,
            flags_out_path=args.out_flags,
            window_minutes=args.window_minutes,
            retention_ratio=args.retention_ratio,
        )
