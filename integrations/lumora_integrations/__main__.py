import argparse
import json
import os
from pathlib import Path
import sys
from .automation import send
from .bridge import Store, create_server, sources_from_env
from .scraping import collect
from .transport import IntegrationError
from .uipath import job_status


def main():
    parser = argparse.ArgumentParser(description="Lumora external integrations")
    commands = parser.add_subparsers(dest="command", required=True)
    bridge = commands.add_parser("bridge", help="Signed webhook receiver and BI feed")
    bridge.add_argument("--host", default="127.0.0.1")
    bridge.add_argument("--port", type=int, default=8787)
    bridge.add_argument("--database", type=Path, required=True)
    bridge.add_argument("--retention-days", type=int, default=180)
    callback = commands.add_parser("send", help="Call an existing Lumora INBOUND flow")
    scrape = commands.add_parser("scrape", help="Collect explicit public HTML pages")
    callback.add_argument("--input", type=Path, required=True)
    scrape.add_argument("--config", type=Path, required=True)
    scrape.add_argument("--output", type=Path, required=True)
    for command in (callback, scrape):
        command.add_argument("--key")
        command.add_argument("--execution-key")
        command.add_argument("--profile", default="LUMORA")
        command.add_argument("--receipts", type=Path)
        command.add_argument("--send", action="store_true", help="Explicitly enable the POST; otherwise local only")
    job = commands.add_parser("uipath-job")
    job.add_argument("job_id")
    args = parser.parse_args()
    try:
        if args.command == "bridge":
            sources = sources_from_env(os.environ.get("LUMORA_BRIDGE_SOURCES", ""))
            args.database.parent.mkdir(parents=True, exist_ok=True)
            server = create_server((args.host, args.port), Store(str(args.database), args.retention_days), sources)
            print("Lumora BI bridge ready; credentials are not printed.", flush=True)
            try:
                server.serve_forever()
            finally:
                server.server_close()
            return
        if args.command == "uipath-job":
            result = job_status(args.job_id)
        else:
            if args.send and (not args.key or not args.execution_key):
                raise IntegrationError("INBOUND_KEY_AND_EXECUTION_KEY_REQUIRED")
            if args.command == "scrape":
                payload = collect(json.loads(args.config.read_text(encoding="utf-8")))
                args.output.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
            else:
                payload = json.loads(args.input.read_text(encoding="utf-8"))
            result = send(payload, args.key, args.execution_key, run=args.send, profile_name=args.profile, receipts=args.receipts)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except (IntegrationError, ValueError, OSError) as error:
        print(json.dumps({"error": str(error) if isinstance(error, IntegrationError) else "LOCAL_INPUT_OR_STORAGE_ERROR"}), file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
