"""CLI: python -m lab <setup|reset|check|access|handouts|rag-run|revoke-keys>."""
import argparse
import os
import sys
from pathlib import Path

import httpx

from .access import terminal_qr, write_png
from .accounts import ACCOUNT_NAMES, ALL_ACCOUNTS, AccountStore
from .checks import format_results, run_checks, run_load, run_rag_check, run_share_check, run_stress_check
from .config import Settings
from .handouts import render_handouts
from .litellm import LiteLLMClient
from .n8n import N8nClient, N8nError
from . import rag
from .provision import ProvisionError, Provisioner
from .vectordb import VectorDB
from .templates import load_code, load_golden_set, load_templates


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lab")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="create/repair owner, accounts, keys, credentials, workflows")
    reset = sub.add_parser("reset", help="restore accounts to their starting state")
    reset.add_argument("names", nargs="*", help=f"accounts, e.g. student03 (known: {', '.join(ACCOUNT_NAMES)})")
    reset.add_argument("--all", action="store_true", help="reset every account")
    check = sub.add_parser("check", help="check services and every account")
    check.add_argument("--load", action="store_true", help="also run 10 parallel embed+chat requests")
    check.add_argument("--rag", action="store_true",
                       help="only the RAG regression on the hidden ragcheck account (slow, resets ragcheck)")
    check.add_argument("--share", action="store_true",
                       help="only workflow 06 end to end (as ragcheck) and 8 parallel local-chat questions")
    check.add_argument("--stress", action="store_true",
                       help="8 students at once: index, evaluate, ask 06 (slow; RESETS student01-08 afterwards)")
    access = sub.add_parser("access", help="print QR code for the lab URL")
    access.add_argument("--url", required=True)
    access.add_argument("--png", help="also write a PNG to this path")
    sub.add_parser("handouts", help="write printable access cards to the state dir")
    rag_run = sub.add_parser("rag-run", help="run one workflow of an account and wait for it (development)")
    rag_run.add_argument("account", help="e.g. student03 or ragcheck")
    rag_run.add_argument("workflow", help='workflow name, e.g. "01 Index documents"')
    rag_run.add_argument("--trigger", default="Start", help="trigger node to start from (default: Start)")
    sub.add_parser("revoke-keys", help="delete all student LiteLLM keys")
    return parser


def _http_get(url: str) -> tuple[int, str]:
    response = httpx.get(url, timeout=30)
    return response.status_code, response.text


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "access":  # needs no services and no secrets
        print(terminal_qr(args.url))
        print(f"  {args.url}\n")
        if args.png:
            write_png(args.url, Path(args.png))
        return 0

    if args.command == "reset":  # validate before touching settings or services
        if args.all and args.names:
            print("Use either --all or account names, not both.", file=sys.stderr)
            return 2
        if not args.all and not args.names:
            print("Name the accounts to reset (e.g. student03) or pass --all.", file=sys.stderr)
            return 2
        unknown = [name for name in args.names if name not in ALL_ACCOUNTS]
        if unknown:
            print(f"Unknown account(s): {', '.join(unknown)}. Known: {', '.join(ALL_ACCOUNTS)}",
                  file=sys.stderr)
            return 2

    settings = Settings.from_env()
    store = AccountStore.load(Path(settings.state_dir) / "accounts.json", settings.email_domain)
    n8n_factory = lambda: N8nClient(settings.n8n_url)
    litellm = LiteLLMClient(settings.litellm_url, settings.litellm_master_key)
    vectordb = VectorDB(settings.vector_dsn, settings.admin_dsn, database=settings.vector_database,
                        protect=(settings.pg_database, "litellm", "postgres"))

    if args.command == "handouts":
        path = Path(settings.state_dir) / "handouts.html"
        path.write_text(render_handouts(settings.public_url, store.accounts()), encoding="utf-8")
        os.chmod(path, 0o600)
        print(f"Wrote {path} - open it in a browser and print.")
        return 0

    workflows_dir = Path(settings.workflows_dir)
    make_provisioner = lambda: Provisioner(settings, store, n8n_factory, litellm, vectordb,
                                           load_templates(workflows_dir), code=load_code(workflows_dir),
                                           golden_set=load_golden_set(Path(settings.golden_set)))

    if args.command == "check" and args.rag:
        log = lambda message: print(message, flush=True)
        results, summary = run_rag_check(settings, store, n8n_factory, make_provisioner(), vectordb, _http_get, log=log)
        print(f"\n{summary}\n")
        print(format_results(results))
        return 0 if all(r.ok for r in results) else 1

    if args.command == "check" and args.stress:
        log = lambda message: print(message, flush=True)
        results = run_stress_check(settings, store, n8n_factory, make_provisioner(), log=log)
        print(format_results(results))
        return 0 if all(r.ok for r in results) else 1

    if args.command == "check" and args.share:
        results = run_share_check(settings, store, n8n_factory, litellm)
        print(format_results(results))
        return 0 if all(r.ok for r in results) else 1

    if args.command == "check":
        results = run_checks(settings, store, n8n_factory, litellm, vectordb, _http_get)
        if args.load:
            results += run_load(settings, store, litellm)
        print(format_results(results))
        return 0 if all(r.ok for r in results) else 1

    if args.command == "rag-run":
        if args.account not in ALL_ACCOUNTS:
            print(f"Unknown account {args.account}", file=sys.stderr)
            return 2
        acc = store.get(args.account)
        session = n8n_factory()
        try:
            session.login(acc.email, acc.password)
            print(f"ok {rag.run(session, args.workflow, args.trigger)}")
        except (rag.RagError, N8nError) as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0

    provisioner = make_provisioner()
    if args.command == "setup":
        try:
            provisioner.setup()
        except ProvisionError as exc:
            print(exc, file=sys.stderr)
            return 1
    elif args.command == "reset":
        names = ACCOUNT_NAMES if args.all else args.names
        provisioner.reset(names)
    elif args.command == "revoke-keys":
        provisioner.revoke_keys()
    return 0


if __name__ == "__main__":
    sys.exit(main())
