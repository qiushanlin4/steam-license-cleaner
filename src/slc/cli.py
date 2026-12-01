"""Command line interface."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import __version__, cookies as cookies_mod, licenses as lic, monitor, paths, profile, resolve, ui
from .channels import ClientChannel, WebChannel, pick
from .state import EventLog, Store

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_ENV = 3


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _state() -> Store:
    return Store(paths.data_file("state.json"), default={"done": {}, "rounds": 0, "ok": 0})


def _log() -> EventLog:
    return EventLog(paths.data_file("removed.jsonl"))


def _print_header(title: str) -> None:
    print()
    print(ui.c(f" steam-license-cleaner {__version__} ", "bold", "cyan"))
    ui.rule("=")
    ui.info(title)
    print()


def cmd_doctor(args) -> int:
    """Check every prerequisite and print a report."""
    _print_header("environment check")

    py_ok = sys.version_info >= (3, 9)
    ui.table(
        [
            ("python", ui.c(f"{sys.version.split()[0]}", "green" if py_ok else "red")),
            ("data dir", paths.data_dir()),
        ]
    )

    try:
        import websocket  # noqa: F401

        ui.table([("websocket-client", ui.c("installed", "green"))])
    except ImportError:
        ui.table([("websocket-client", ui.c("missing — pip install websocket-client", "red"))])

    steam = paths.find_steam_dir()
    ui.table([("steam dir", steam or ui.c("not found (set STEAM_DIR)", "yellow"))])

    if steam:
        users = paths.find_userdata_dirs()
        ui.table([("userdata dirs", ", ".join(p.name for p in users) or "none")])

    print()
    ch = ClientChannel(port=args.port)
    ready, why = ch.available()
    ui.table([("client channel", ui.c("ready", "green") if ready else ui.c(why, "yellow"))])
    if ready:
        table = ch.license_table()
        if table:
            ui.table([("licenses_print", ", ".join(f"{k} {v}" for k, v in lic.summarize(table).items()))])
    ch.close()

    web = WebChannel(cookies=args.cookies)
    ready, why = web.available()
    ui.table([("web channel", ui.c("ready", "green") if ready else ui.c(why, "yellow"))])
    print()
    return EXIT_OK


def cmd_scan(args) -> int:
    """Scan the store license page and classify everything."""
    _print_header("scan")
    web = WebChannel(cookies=args.cookies)
    ok, why = web.available()
    if not ok:
        ui.err(f"web channel unavailable: {why}")
        return EXIT_ENV

    data = web.scan()
    ui.info(f"pages={data['pages']} total={data['total']} removable={len(data['removable'])}")

    steam = paths.find_steam_dir()
    played = profile.load_playtime(steam) if steam else {}
    keep_names: set[str] = set()
    if played:
        ui.info(f"playtime entries: {len(played)}")
        if not args.no_resolve:
            keep_names = resolve.played_names(played)
            ui.info(f"played titles resolved: {len(keep_names)}")

    table = {}
    ch = ClientChannel(port=args.port)
    ready, _ = ch.available()
    if ready:
        table = ch.license_table(str(paths.data_file("licenses_print.txt")))
        ui.info("license states: " + ", ".join(f"{k}={v}" for k, v in lic.summarize(table).items()))
    else:
        ui.warn("client channel off — classifying by title only (run Steam with "
                "-cef-enable-debugging for exact app-level matching)")
    ch.close()

    cands = profile.build_candidates(data, set(played), table, keep_names=keep_names)
    counts = profile.counts(cands)
    ui.info("verdict: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))

    json_path = args.out or str(paths.data_file("scan.json"))
    csv_path = str(Path(json_path).with_suffix(".csv"))
    profile.dump(cands, json_path)
    profile.to_csv(cands, csv_path)
    print()
    ui.ok(f"wrote {json_path}")
    ui.ok(f"wrote {csv_path}")
    print()
    return EXIT_OK


def cmd_delete(args) -> int:
    """Remove licenses: client channel first (fast), then web channel (slow)."""
    _print_header("delete")

    scan_path = Path(args.scan) if args.scan else paths.data_file("scan.json")
    if not scan_path.is_file():
        ui.err(f"no scan at {scan_path} — run `slc scan` first")
        return EXIT_USAGE
    import json

    raw = json.loads(scan_path.read_text(encoding="utf-8"))
    cands = [profile.Candidate(**r) for r in raw]
    todo = [c for c in cands if c.verdict == "delete"]
    if not todo:
        ui.ok("nothing to delete")
        return EXIT_OK

    st = _state()
    log = _log()
    done = set(int(k) for k in st.get("done", {}))
    todo = [c for c in todo if c.package_id not in done]
    ui.info(f"candidates={len(todo)} (already handled: {len(done)})")
    if args.dry_run:
        for c in todo[:15]:
            ui.info(f"would delete {c.package_id}  {c.name}")
        if len(todo) > 15:
            ui.info(f"... and {len(todo) - 15} more")
        print()
        return EXIT_OK

    client = ClientChannel(port=args.port)
    ready, why = client.available()
    if not ready:
        ui.warn(f"client channel off: {why}")

    ok_count = 0
    if ready:
        table = client.license_table(str(paths.data_file("licenses_print.txt")))
        active = [c for c in todo if (table.get(c.package_id) and table[c.package_id].is_active)]
        if active:
            ui.info(f"client channel: {len(active)} active licenses")
            for i in range(0, len(active), 200):
                batch = active[i : i + 200]
                res = client.remove_many([(c.package_id, c.app_ids) for c in batch])
                by_pkg = {c.package_id: c for c in batch}
                for pkg, eresult in res.items():
                    cand = by_pkg.get(pkg)
                    name = getattr(cand, "name", "")
                    if eresult == 1:
                        ok_count += 1
                        st.data["done"][str(pkg)] = "client"
                        log.add(package_id=pkg, name=name, how="client")
                        ui.ok(f"{pkg}  {name}")
                    elif eresult in (8, 29):
                        # Steam will not cancel this one; do not retry it tonight.
                        st.data["done"][str(pkg)] = f"skip:{eresult}"
                        ui.warn(f"{pkg}  {name}  cannot be cancelled (eresult {eresult})")
                    else:
                        ui.warn(f"{pkg}  {name}  eresult={eresult}")
                st.data["ok"] = int(st.data.get("ok", 0)) + 1
                st.save()
        else:
            ui.info("client channel: no active licenses to remove")
    client.close()

    # Anything left has to go through the rate-limited web endpoint.
    remaining = [c for c in todo if str(c.package_id) not in st.data.get("done", {})]
    if remaining and args.max_rounds != 0:
        web = WebChannel(cookies=args.cookies)
        ready, why = web.available()
        if not ready:
            ui.warn(f"web channel unavailable: {why}")
        else:
            ui.info(f"web channel: {len(remaining)} left, ~{web.wait / 60:.1f} min per slot")
            misses: dict[int, int] = {}
            rounds = 0
            while remaining and (args.max_rounds < 0 or rounds < args.max_rounds):
                cand = pick(remaining, set())
                if not cand:
                    break
                rounds += 1
                ok, msg = web.remove(cand.package_id)
                st.data["rounds"] = int(st.data.get("rounds", 0)) + 1
                if ok:
                    ok_count += 1
                    st.data["done"][str(cand.package_id)] = msg
                    log.add(package_id=cand.package_id, name=cand.name, how="web", result=msg)
                    st.data["ok"] = int(st.data.get("ok", 0)) + 1
                    ui.ok(f"{cand.package_id}  {cand.name}  ({msg})")
                    remaining = [c for c in remaining if c.package_id != cand.package_id]
                else:
                    misses[cand.package_id] = misses.get(cand.package_id, 0) + 1
                    ui.warn(f"{cand.package_id}  {cand.name}  ({msg}) — {web.wait:.0f}s")
                    if misses[cand.package_id] >= args.max_misses:
                        st.data["done"][str(cand.package_id)] = f"giveup:{msg}"
                        remaining = [c for c in remaining if c.package_id != cand.package_id]
                        ui.info(f"giving up on {cand.package_id} after {misses and args.max_misses} tries")
                st.save()
                if remaining:
                    time.sleep(web.wait)
            if remaining:
                ui.info(f"{len(remaining)} left for the next run")

    print()
    ui.ok(f"session removed: {ok_count}")
    print()
    return EXIT_OK


def cmd_status(args) -> int:
    _print_header("status")
    st = _state()
    log = _log()
    entries = log.entries()
    page_file = paths.data_file("scan.json")
    total = removable = None
    if page_file.is_file():
        import json

        data = json.loads(page_file.read_text(encoding="utf-8"))
        total = len(data)
        removable = sum(1 for r in data if r.get("verdict") == "delete")

    ui.table(
        [
            ("scan candidates", total if total is not None else "no scan yet"),
            ("to delete", removable if removable is not None else "-"),
            ("handled", len(st.get("done", {}))),
            ("removed (log)", len([e for e in entries if e.get("how")])),
            ("rounds", st.get("rounds", 0)),
        ]
    )
    print()
    return EXIT_OK


def cmd_cookies(args) -> int:
    """Copy the store session out of the running client into a cookie file."""
    _print_header("cookies")
    out = args.out or str(paths.data_file("cookies.json"))
    try:
        jar = cookies_mod.fetch(port=args.port)
    except Exception as exc:
        ui.err(f"could not read cookies from the client: {exc}")
        ui.info("start Steam with -cef-enable-debugging and log in first")
        return EXIT_ENV
    cookies_mod.save(jar, out)
    for domain, n in sorted(cookies_mod.counts(jar).items()):
        ui.info(f"{domain}  {n}")
    print()
    ui.ok(f"wrote {out}")
    print()
    return EXIT_OK


def cmd_monitor(args) -> int:
    return monitor.run(port=args.port, interval=args.interval)


def cmd_serve_readme(args) -> int:
    ui.info("see README.md")
    return EXIT_OK


# --------------------------------------------------------------------------
def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--port", type=int, default=argparse.SUPPRESS, help="CEF debug port (default 8080)")
    p.add_argument("--cookies", default=argparse.SUPPRESS, help="JSON cookie export for store.steampowered.com")


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    _add_common(common)

    p = argparse.ArgumentParser(
        prog="slc",
        description="Bulk-remove free Steam licenses you never played.",
    )
    p.add_argument("--version", action="version", version=f"steam-license-cleaner {__version__}")
    _add_common(p)

    sub = p.add_subparsers(dest="command", metavar="<command>")

    d = sub.add_parser("doctor", help="check prerequisites", parents=[common])
    d.set_defaults(func=cmd_doctor)

    s = sub.add_parser("scan", help="scan and classify licenses", parents=[common])
    s.add_argument("--out", help="write scan JSON here")
    s.add_argument("--no-resolve", action="store_true", help="skip app-id -> name lookups")
    s.set_defaults(func=cmd_scan)

    r = sub.add_parser("delete", help="remove licenses", parents=[common])
    r.add_argument("--scan", help="scan JSON from `slc scan`")
    r.add_argument("--dry-run", action="store_true", help="only print what would happen")
    r.add_argument(
        "--max-rounds",
        type=int,
        default=0,
        help="web-channel rounds to run (0 = client channel only, -1 = until done)",
    )
    r.add_argument("--max-misses", type=int, default=3, help="give up on a package after N web refusals")
    r.set_defaults(func=cmd_delete)

    t = sub.add_parser("status", help="show progress", parents=[common])
    t.set_defaults(func=cmd_status)

    c = sub.add_parser("cookies", help="export store cookies from the running client", parents=[common])
    c.add_argument("--out", help="write cookie JSON here")
    c.set_defaults(func=cmd_cookies)

    m = sub.add_parser("monitor", help="live dashboard", parents=[common])
    m.add_argument("--interval", type=float, default=3.0, help="refresh seconds")
    m.set_defaults(func=cmd_monitor)

    return p


def main(argv: list[str] | None = None) -> int:
    ui.setup_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    # Fill in defaults for flags that were only declared with SUPPRESS.
    if not hasattr(args, "port"):
        args.port = 8080
    if not hasattr(args, "cookies"):
        args.cookies = None
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print()
        ui.warn("interrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
