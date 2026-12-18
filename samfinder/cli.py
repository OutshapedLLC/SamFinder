"""Command line: python -m samfinder <command>"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from . import db, paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="samfinder", description="Outshaped SAM.gov Opportunity Finder")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the local web interface")
    s.add_argument("--port", type=int)
    s.add_argument("--no-browser", action="store_true")
    sub.add_parser("daily", help="run the daily automation (what the scheduled task runs)")
    sub.add_parser("bulk", help="download and import the SAM.gov bulk extract now")
    i = sub.add_parser("index", help="index attachments of thin-description notices (no AI)")
    i.add_argument("--limit", type=int)
    q = sub.add_parser("search", help="run a one-off search from the command line")
    q.add_argument("description")
    q.add_argument("--synthetic", action="store_true")
    sub.add_parser("backup", help="back up the database")
    sub.add_parser("synthetic", help="load the synthetic test opportunities")
    sub.add_parser("install-task", help="install the daily Windows scheduled task")
    sub.add_parser("remove-task", help="remove the daily Windows scheduled task")
    k = sub.add_parser("set-secret", help="store a secret in Windows Credential Manager (prompted, not echoed)")
    k.add_argument("name", choices=["sam_api_key", "anthropic_api_key", "openai_api_key", "smtp_password"])
    args = ap.parse_args(argv)

    paths.ensure_dirs()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(paths.LOG_DIR / "samfinder.log", encoding="utf-8")])
    conn = db.get_conn()

    if args.cmd == "serve":
        from .web.app import serve
        serve(port=args.port, open_browser=not args.no_browser)
    elif args.cmd == "daily":
        from . import scheduler
        print(json.dumps(scheduler.daily(conn), indent=2, default=str))
    elif args.cmd == "bulk":
        from .sam import bulk
        r = bulk.refresh_if_stale(conn, force=True)
        print(json.dumps(r, indent=2))
    elif args.cmd == "index":
        from . import indexer
        print(json.dumps(indexer.run(conn, limit=args.limit), indent=2))
    elif args.cmd == "search":
        from . import pipeline, services
        rid = pipeline.execute(conn, description=args.description, filters={"synthetic": args.synthetic})
        d = services.run_detail(conn, rid)
        print(json.dumps({"run": rid, "status": d["status"], "metrics": d["metrics"], "limitations": d["limitations"],
                          "errors": d["errors"]}, indent=2))
        rs, n = services.query_results(conn, {"run_id": rid, "synthetic": args.synthetic}, limit=25)
        for r in rs:
            print(f"{(r['score'] or 0):5.1f} [{r['score_kind']}] {r['title'][:90]}  https://sam.gov/opp/{r['notice_id']}/view")
    elif args.cmd == "backup":
        from . import scheduler
        print(scheduler.backup(conn))
    elif args.cmd == "synthetic":
        from . import synthetic
        print(f"Loaded {synthetic.load(conn)} synthetic opportunities.")
    elif args.cmd == "install-task":
        from . import scheduler
        print(scheduler.install_task())
    elif args.cmd == "remove-task":
        from . import scheduler
        print(scheduler.remove_task())
    elif args.cmd == "set-secret":
        import getpass
        from . import settings
        settings.set_secret(args.name, getpass.getpass(f"{args.name}: "))
        print("Saved to Windows Credential Manager.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
