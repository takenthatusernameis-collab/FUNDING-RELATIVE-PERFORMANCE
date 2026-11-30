from __future__ import annotations

import argparse
import json
from pathlib import Path

from funding_relative_performance.trade_history import (
    build_trade_history,
    render_trade_history,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build auditable paper trade history")
    parser.add_argument("--state-dir", type=Path, default=Path("state"))
    parser.add_argument("--output", type=Path, default=Path("TRADE_HISTORY.md"))
    parser.add_argument("--json-output", type=Path, default=Path("TRADE_HISTORY.json"))
    args = parser.parse_args()

    state_file = args.state_dir / "funding_accounts.json"
    if not state_file.exists():
        raise SystemExit(f"Paper account state not found: {state_file}")
    state = json.loads(state_file.read_text(encoding="utf-8"))
    report_dir = args.state_dir / "events"
    reports = []
    if report_dir.exists():
        for path in sorted(report_dir.glob("*.json")):
            try:
                report = json.loads(path.read_text(encoding="utf-8"))
                report["_source_file"] = path.name
                reports.append(report)
            except (OSError, json.JSONDecodeError) as exc:
                raise SystemExit(f"Cannot read source cycle report {path}: {exc}") from exc

    history = build_trade_history(reports, state)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_trade_history(history), encoding="utf-8")
    args.json_output.write_text(
        json.dumps(history, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "source_report_count": history["source_report_count"],
        "trade_count": history["trade_count"],
        "closed_trade_count": history["closed_trade_count"],
        "open_trade_count": history["open_trade_count"],
        "funding_event_count": history["funding_event_count"],
        "unmatched_event_count": len(history["unmatched_events"]),
        "output": str(args.output),
        "json_output": str(args.json_output),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
