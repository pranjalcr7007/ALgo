"""Inspect production selection or journal a paper intent; never sends orders."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nifty_strategy.production import OrderIntent, PaperOrderJournal, setup_readiness


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/rupeezy-production.json")
    parser.add_argument("--intent", help="JSON file containing a paper OrderIntent")
    parser.add_argument('--preflight', type=Path, help='Read-only preflight summary.json to assess setup gaps; never enables trading')
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    if config.get("mode") != "paper" or config.get("live_enabled") is not False:
        raise SystemExit("Live trading is not implemented or certified; refusing to start")
    print(json.dumps({"status": "integrated_paper_runtime_live_release_blocked", "configuration": config}, indent=2))
    if args.preflight:
        from scripts.rupeezy_preflight import private_json
        from datetime import datetime
        from zoneinfo import ZoneInfo
        report = setup_readiness(config, json.loads(args.preflight.read_text()))
        directory = Path('runtime/rupeezy/setup')/datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%Y%m%d-%H%M%S-%f')
        directory.mkdir(parents=True, mode=0o700, exist_ok=False)
        private_json(directory/'readiness.json', report)
        private_json(directory/'configuration.json', config)
        print(json.dumps(report, indent=2))
        print('Private setup report:', directory.resolve())
    if args.intent:
        journal = PaperOrderJournal(config["journal"])
        try:
            intent = OrderIntent(**json.loads(Path(args.intent).read_text()))
            print(journal.record(intent))
            print("No broker order or simulated fill was created.")
        finally:
            journal.close()


if __name__ == "__main__":
    main()
