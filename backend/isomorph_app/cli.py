"""`isomorph` command line: run, check and manage the app. Stdlib only.

Subcommands: serve, doctor, analyze, fit-csv, examples, eval-perception, seed, validate, backup, restore, export, reset, list, learn, version.
Every command takes --home (or ISOMORPH_HOME) so one data directory holds the database, uploads and backups.
"""
from __future__ import annotations

import argparse
import errno
import json
import os
import shutil
import signal
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from typing import List, Optional

from . import __version__
from .config import AppConfig, DEFAULT_PORT, is_loopback, load_config

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from knowledge_base.loader import DEFAULT_DATA_DIR  # noqa: E402
DEMO_PROBLEM = os.path.join(DEFAULT_DATA_DIR, "demo", "roller_problem.json")


def _out(msg: str = "") -> None:
    print(msg, flush=True)


def _err(msg: str) -> None:
    print(msg, file=sys.stderr)


def port_free(host: str, port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((host, port))
        return True
    except OSError:
        return False


def pick_port(host: str, start: int, strict: bool, tries: int = 20) -> int:
    if port_free(host, start):
        return start
    if strict or start == 0:
        raise OSError(f"port {start} on {host} is already in use")
    for p in range(start + 1, start + tries + 1):
        if port_free(host, p):
            return p
    raise OSError(f"no free port found in {start}..{start + tries} on {host}")


LOCK_NAME = "server.lock"


def _lock_path(cfg: AppConfig) -> str:
    return os.path.join(cfg.home, LOCK_NAME)


def server_running(cfg: AppConfig) -> Optional[dict]:
    """Returns the lock info of a live server using this data directory, else None (stale locks are ignored)."""
    try:
        with open(_lock_path(cfg), encoding="utf-8") as f:
            info = json.load(f)
        pid, port = int(info["pid"]), int(info["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if pid == os.getpid():
        return info
    if sys.platform == "win32":
        alive = not port_free(info.get("host") or "127.0.0.1", port)
    else:
        try:
            os.kill(pid, 0)
            alive = True
        except ProcessLookupError:
            alive = False
        except PermissionError:
            alive = True
        except OSError:
            alive = False
    return info if alive else None


def _write_lock(cfg: AppConfig, port: int) -> None:
    cfg.ensure_dirs()
    with open(_lock_path(cfg), "w", encoding="utf-8") as f:
        json.dump({"pid": os.getpid(), "host": cfg.host, "port": port}, f)


def _remove_lock(cfg: AppConfig) -> None:
    try:
        with open(_lock_path(cfg), encoding="utf-8") as f:
            if json.load(f).get("pid") != os.getpid():
                return
        os.remove(_lock_path(cfg))
    except (OSError, ValueError):
        pass


def _refuse_if_serving(cfg: AppConfig, action: str, force: bool) -> bool:
    info = server_running(cfg)
    if info and not force:
        _err(f"error: an ISOMORPH server (pid {info['pid']}, port {info['port']}) is using {cfg.home}. "
             f"Stop it before you {action}, or pass --force if you are sure it is not running.")
        return True
    return False


def _config(args) -> AppConfig:
    return load_config(home=getattr(args, "home", None), host=getattr(args, "host", None), port=getattr(args, "port", None))


def _open_app(args, synchronous: bool = False):
    from .app import App
    return App(_config(args), synchronous=synchronous)


def _confirm(prompt: str, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        _err("refusing to continue without confirmation; pass --yes to confirm non-interactively")
        return False
    return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")


# ------------------------------------------------------------------ serve
def cmd_serve(args) -> int:
    from .server import InsecureBind, create_server, serve_in_thread
    cfg = _config(args)
    from knowledge_base.loader import data_dir
    kb_dir = os.path.join(data_dir(), "seed_knowledge")
    if not os.path.isdir(kb_dir):
        _err(f"error: knowledge data not found at {kb_dir}. The data ships inside the wheel, so this install looks broken. "
             "Reinstall, run from a checkout, or set ISOMORPH_DATA_DIR.")
        return 2
    if server_running(cfg):
        _err(f"error: another ISOMORPH server is already using {cfg.home}; use a different --home or stop it")
        return 1
    try:
        cfg = AppConfig(**{**cfg.__dict__, "port": pick_port(cfg.host, cfg.port, args.strict_port)})
        from .app import App
        app = App(cfg)
        server = create_server(app, quiet=not args.verbose)
    except InsecureBind as e:
        _err(f"error: {e}")
        return 2
    except OSError as e:
        _err(f"error: {e}")
        return 1
    shown = "localhost" if is_loopback(cfg.host) else cfg.host
    url = f"http://{shown}:{server.port}/"
    _out(f"ISOMORPH {__version__} running at {url}")
    _out(f"data directory: {cfg.home}")
    _out("first time? click a worked example on the home page, or run `isomorph examples` to list them for the CLI")
    if app.recovered:
        _out(f"marked {len(app.recovered)} interrupted run(s) as failed; open them and use rerun to resume")
    if cfg.token:
        _out("API token required (Authorization: Bearer <ISOMORPH_TOKEN>)")
    if not is_loopback(cfg.host):
        _err("warning: this server speaks plain HTTP, so the token travels unencrypted. Put a TLS proxy in front of it.")
    _out("press Ctrl+C to stop")
    _write_lock(cfg, server.port)
    stop = threading.Event()
    sigs = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        sigs.append(signal.SIGBREAK)
    for sig in sigs:
        signal.signal(sig, lambda *_: stop.set())
    serve_in_thread(server)
    if not args.no_browser and not cfg.token:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        while not stop.wait(0.5):
            pass
    finally:
        _out("shutting down")
        _remove_lock(cfg)
        server.shutdown()
        server.server_close()
        app.close()
    return 0


# ------------------------------------------------------------------ doctor
def run_doctor(cfg: AppConfig) -> List[tuple]:
    """Returns (name, level, detail). level is ok, warn or fail. Never raises."""
    checks: List[tuple] = []

    def add(name, level, detail):
        checks.append((name, level, detail))

    v = sys.version_info
    add("python", "ok" if v >= (3, 9) else "fail", f"{v.major}.{v.minor}.{v.micro}" + ("" if v >= (3, 9) else " (need 3.9 or newer)"))
    # data directory
    try:
        os.makedirs(cfg.home, exist_ok=True)
        probe = tempfile.NamedTemporaryFile(dir=cfg.home, delete=True)
        probe.close()
        add("data directory", "ok", f"{cfg.home} is writable")
        writable = True
    except OSError as e:
        add("data directory", "fail", f"{cfg.home} is not usable: {e.strerror or e}. "
            "Set ISOMORPH_HOME (or pass --home) to a writable directory, for example ISOMORPH_HOME=/tmp/isomorph")
        writable = False
    if writable:
        try:
            from services.sqlite_store import SqliteDatabase
            db = SqliteDatabase(cfg.db_path)
            ok = db.integrity_ok()
            add("database", "ok" if ok else "fail", f"{cfg.db_path}, schema {db.schema_version()}, integrity " + ("ok" if ok else "FAILED"))
        except Exception as e:
            add("database", "fail", f"cannot open {cfg.db_path}: {type(e).__name__}: {e}")
    else:
        add("database", "fail", "skipped because the data directory is not usable")
    # knowledge
    try:
        problems, n = validate_knowledge()
        add("knowledge base", "ok" if not problems else "fail",
            f"{n} systems valid" if not problems else f"{len(problems)} problem(s), first: {problems[0]}")
    except Exception as e:
        from knowledge_base.loader import data_dir
        add("knowledge base", "fail", f"cannot load seed data from {data_dir()}: {type(e).__name__}: {e}. "
            "reinstall, run from a checkout, or set ISOMORPH_DATA_DIR")
    # UI and port
    from .server import STATIC_DEFAULT
    static = cfg.static_dir or STATIC_DEFAULT
    add("web UI", "ok" if os.path.isfile(os.path.join(static, "index.html")) else "warn",
        "bundled" if os.path.isfile(os.path.join(static, "index.html")) else "not bundled, the API still works")
    free = port_free(cfg.host, cfg.port)
    add("port", "ok" if free else "warn", f"{cfg.host}:{cfg.port} is free" if free else f"{cfg.host}:{cfg.port} is busy, serve will pick the next free port")
    if not is_loopback(cfg.host) and not cfg.token:
        add("network", "fail", f"host {cfg.host} is not local and ISOMORPH_TOKEN is not set")
    # optional extras
    import importlib.util
    present = [m for m in ("fastapi", "sqlalchemy", "uvicorn") if importlib.util.find_spec(m)]
    add("optional packages", "ok", ("installed: " + ", ".join(present)) if present else "none installed (not needed)")
    return checks


def cmd_doctor(args) -> int:
    checks = run_doctor(_config(args))
    mark = {"ok": " OK ", "warn": "WARN", "fail": "FAIL"}
    for name, level, detail in checks:
        _out(f"[{mark[level]}] {name}: {detail}")
    failed = [c for c in checks if c[1] == "fail"]
    if failed:
        _err(f"\n{len(failed)} check(s) failed. Fix the items marked FAIL and run `isomorph doctor` again.")
        return 1
    _out("\nAll required checks passed.")
    _out("Next step: run `isomorph serve` and open the app, or try `isomorph analyze --example roller_strip_demo`.")
    return 0


def validate_knowledge():
    from knowledge_base import load_domains, load_systems
    systems = load_systems()
    domains = {d["id"] for d in load_domains()["domains"]}
    problems: List[str] = []
    ids = [s.id for s in systems]
    if len(ids) != len(set(ids)):
        problems.append("duplicate system ids")
    for s in systems:
        problems += s.validate()
        if s.domain not in domains:
            problems.append(f"{s.id}: unknown domain {s.domain}")
    return problems, len(systems)


def cmd_validate(args) -> int:
    problems, n = validate_knowledge()
    if problems:
        for p in problems[:50]:
            _err(f"  {p}")
        _err(f"knowledge validation failed: {len(problems)} problem(s) in {n} systems")
        return 1
    _out(f"knowledge OK: {n} systems validated")
    return 0


# ------------------------------------------------------------------ analyze, seed, list
def summary_block(rep: dict) -> str:
    """Short head for the analyze report: domain with confidence, top 3 matches with strength labels, hypothesis notice."""
    det = rep.get("domain_detection") or {}
    conf = f", confidence {det['confidence']:.2f}" if isinstance(det.get("confidence"), (int, float)) else ""
    low = " (low confidence)" if det.get("low_confidence") else ""
    lines = ["## Summary", f"Detected domain: {rep.get('query_domain') or 'unknown'}{conf}{low}", "Top matches:"]
    top = rep.get("matches", [])[:3]
    lines += [f"{i}. {m['system_name']} ({m['domain']}): score {m['score']}, match strength {m['strength']}"
              for i, m in enumerate(top, 1)] or ["none"]
    lines += ["Match strength labels are computation heuristics with thresholds that have not been validated.",
              "These results are hypotheses from structural analogy, not findings. Nothing here is proven.", "", "---", ""]
    return "\n".join(lines)


def cmd_examples(args) -> int:
    from knowledge_base.loader import load_examples
    for e in load_examples():
        _out(f"{e['id']}: {e['title']}")
    _out("\nRun one with: isomorph analyze --example <id>")
    return 0


def cmd_analyze(args) -> int:
    if args.example and (args.text or args.file):
        _err("error: --example cannot be combined with problem text or --file")
        return 2
    if not args.example and bool(args.text) == bool(args.file):
        _err("error: provide the problem text as an argument, with --file, or use --example <id> (see `isomorph examples`)")
        return 2
    text = args.text
    title = args.title
    parameters = None
    if args.example:
        from knowledge_base.loader import load_examples
        spec = next((e for e in load_examples() if e["id"] == args.example), None)
        if spec is None:
            _err(f"error: unknown example '{args.example}'. Run `isomorph examples` to list them.")
            return 2
        text, parameters = spec["statement"], spec["parameters"]
        title = title or spec["title"]
    if args.file:
        try:
            with open(args.file, encoding="utf-8") as f:
                text = f.read(60000)
        except (OSError, UnicodeDecodeError) as e:
            _err(f"error: cannot read {args.file}: {e}")
            return 2
    from core.errors import AppError
    app = _open_app(args, synchronous=True)
    fmt = "json" if args.format == "json" else "md"
    try:
        config = None
        if args.ai_perception:
            config = {"ai_perception": True}
            if args.provider:
                config["provider"] = args.provider
        run = app.analyze(text, title or "", config, parameters)
        if run["status"] != "done":
            _err(f"analysis {run['status']}: {run.get('error')}")
            return 1
        rep = app.report(run["id"], fmt)
        app_rep = rep if fmt == "json" else app.report(run["id"], "json")
    except AppError as e:
        _err(f"error: {e.message}")
        return 2
    finally:
        app.close()
    body = json.dumps(rep, indent=2, sort_keys=True) if fmt == "json" else summary_block(app_rep) + rep
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(body)
        _err(f"report written to {args.out} (run {run['id']})")
    else:
        _out(body)
        _err(f"run {run['id']} saved")
    return 0


def cmd_eval_perception(args) -> int:
    """Measure AI-assisted perception on the held-out perception set. Needs a real provider and network access."""
    from ai_providers import ProviderConfigError, get_provider
    from core.config import load_settings
    from evaluation.ai_perception import (MeasurementRefused, default_results_path, format_report, run_measurement,
                                          write_results)
    try:
        settings = load_settings()
        if args.plumbing_test:
            from ai_providers.fake import FakeProvider
            provider = FakeProvider()
        else:
            provider = get_provider(settings, args.provider)
        result = run_measurement(provider, plumbing_test=args.plumbing_test, limit=args.limit)
    except (ProviderConfigError, MeasurementRefused) as e:
        _err(f"refused: {e}")
        _err("No numbers were produced and no results file was written.")
        return 2
    _out(format_report(result))
    if result["metrics"] is None:
        _err("no valid AI output; no results file written")
        return 1
    path = write_results(result, args.out or default_results_path(result, ROOT))
    _err(f"results written to {path}")
    return 0


def cmd_upload(args) -> int:
    from core.errors import AppError
    try:
        with open(args.file, "rb") as f:
            data = f.read(64 * 1024 * 1024)
    except OSError as e:
        _err(f"error: cannot read {args.file}: {e}")
        return 2
    app = _open_app(args, synchronous=True)
    try:
        rec = app.upload(os.path.basename(args.file), data, args.interpret)
        _out(json.dumps(rec, indent=2, sort_keys=True))
        if args.analyze:
            if not rec["interpreted"]:
                _err(f"not analyzing: {rec['note']}")
                return 1
            run = app.start_run_from_upload(rec["sha256"], title=args.title or "", config=None)
            _err(f"run {run['id']} {app.require_run(run['id']).status}; see `isomorph export` or the report endpoint")
    except AppError as e:
        _err(f"error: {e.message}")
        return 2
    finally:
        app.close()
    return 0


def cmd_seed(args) -> int:
    """Store the bundled demo discovery so a fresh install has something to look at. Idempotent."""
    from core.errors import AppError
    app = _open_app(args, synchronous=True)
    try:
        demo_id = "demo-roller-strip"
        if app.store.get(demo_id) is not None:
            _out(f"demo discovery already present ({demo_id})")
            return 0
        from knowledge_base.loader import load_examples
        spec = next(e for e in load_examples() if e["id"] == "roller_strip_demo")
        run = app.orch.create_run(text=spec["statement"], title=spec["title"], run_id=demo_id, parameters=spec["parameters"])
        app.orch.run(run.id)
        status = app.store.get(demo_id).status
        _out(f"demo discovery stored as {demo_id} ({status})")
        return 0 if status == "done" else 1
    except (OSError, KeyError, StopIteration, AppError) as e:
        _err(f"error: {e}")
        return 1
    finally:
        app.close()


def cmd_list(args) -> int:
    app = _open_app(args, synchronous=True)
    try:
        res = app.store.list_runs(limit=100)
    finally:
        app.close()
    if not res["items"]:
        _out("no discoveries yet. Run `isomorph seed` or `isomorph analyze \"...\"`.")
    for r in res["items"]:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created_at"]))
        _out(f"{r['id']}  {r['status']:<9} {when}  {r['title'] or '(untitled)'}")
    return 0


# ------------------------------------------------------------------ backup, restore, export, reset
def _timestamp() -> str:
    now = time.time()
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}"


def cmd_backup(args) -> int:
    from services.sqlite_store import SqliteDatabase
    cfg = _config(args)
    cfg.ensure_dirs()
    dest = args.dest or os.path.join(cfg.backups_dir, f"isomorph-{_timestamp()}.db")
    try:
        SqliteDatabase(cfg.db_path).backup_to(dest)
    except FileExistsError:
        _err(f"error: {dest} already exists")
        return 1
    except OSError as e:
        _err(f"error: backup failed: {e}")
        return 1
    _out(f"backup written to {dest}")
    return 0


def cmd_restore(args) -> int:
    from services.sqlite_store import SchemaTooNew, SqliteDatabase
    cfg = _config(args)
    cfg.ensure_dirs()
    if _refuse_if_serving(cfg, "restore", args.force):
        return 1
    db = SqliteDatabase(cfg.db_path)
    if not _confirm(f"Replace the current database in {cfg.home} with {args.source}? A safety backup is made first.", args.yes):
        return 1
    try:
        safety = db.backup_to(os.path.join(cfg.backups_dir, f"before-restore-{_timestamp()}.db"))
        db.restore_from(args.source)
    except (OSError, ValueError, SchemaTooNew) as e:
        _err(f"error: restore failed, current data is unchanged: {e if not isinstance(e, FileNotFoundError) else 'backup file not found: ' + str(e)}")
        return 1
    _out(f"restored from {args.source} (previous data saved as {safety})")
    return 0


def cmd_export(args) -> int:
    app = _open_app(args, synchronous=True)
    try:
        runs = []
        for rid in app.store.all_ids():
            r = app.store.get(rid)
            runs.append({"run": r.to_dict(), "annotations": app.annotations.list(rid)})
    finally:
        app.close()
    doc = {"isomorph_export": 1, "version": __version__, "exported_at": time.time(), "runs": runs}
    body = json.dumps(doc, indent=2, sort_keys=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(body)
        _err(f"exported {len(runs)} discovery(ies) to {args.out}")
    else:
        _out(body)
    return 0


def cmd_reset(args) -> int:
    from services.sqlite_store import SqliteDatabase
    cfg = _config(args)
    if not os.path.exists(cfg.db_path):
        _out("nothing to reset")
        return 0
    if _refuse_if_serving(cfg, "reset", args.force):
        return 1
    if not _confirm(f"Delete ALL discoveries and notes in {cfg.home}?", args.yes):
        return 1
    db = SqliteDatabase(cfg.db_path)
    if not args.no_backup:
        cfg.ensure_dirs()
        _out(f"backup saved as {db.backup_to(os.path.join(cfg.backups_dir, f'before-reset-{_timestamp()}.db'))}")
    with db.connection() as c:
        c.execute("DELETE FROM annotations")
        c.execute("DELETE FROM runs")
    _out("all discoveries and notes deleted")
    return 0


# ------------------------------------------------------------------ learning loop
def _metric_table(metrics: Optional[dict]) -> List[str]:
    if not metrics:
        return []
    rows = [f"  {'metric':<38}{'before':>9}{'after':>9}{'delta':>9}"]
    for name, r in metrics.items():
        rows.append(f"  {name:<38}{r['before']:>9.4f}{r['after']:>9.4f}{r['delta']:>+9.4f}")
    return rows


def _learning_limits() -> str:
    from services.learning import LIMITS
    return LIMITS


def cmd_learn(args) -> int:
    from core.errors import AppError
    app = _open_app(args, synchronous=True)
    try:
        lr = app.learning
        if args.learn_cmd == "status":
            st = lr.status()
            a = st["active"]
            _out(f"active learned version: {a['id']} ({a['lexicon_terms']} lexicon terms, {a['priors']} priors)")
            ev = st["evidence"]
            _out("evidence: " + ", ".join(f"{k} {v}" for k, v in ev.items()))
            if a["config"]["lexicon_overlay"]:
                _out("learned terms: " + ", ".join(f"{t} -> {r}" for t, r in a["config"]["lexicon_overlay"].items()))
            pend = st["pending"]
            _out("a cycle would change the config" if pend["would_change"] else "a cycle would change nothing with the current evidence")
            for sk in pend["report"]["lexicon"]["skipped"]:
                _out(f"  not learned: {sk['term']} ({sk['reason']})")
            if st["last_gate"]:
                g = st["last_gate"]
                _out(f"last gate report ({g['id']}, {g['status']}): {g['gate']['note']}")
                for row in _metric_table(g["gate"]["metrics"]):
                    _out(row)
            _out("")
            _out(_learning_limits())
        elif args.learn_cmd == "correct":
            res = app.correct_role(args.run, args.term, args.role, "")
            _out(res["clarification"])
        elif args.learn_cmd == "cycle":
            res = lr.cycle()
            _out(res["message"])
            for row in _metric_table(res["metrics"]):
                _out(row)
            if res["metrics"] and not res["sensitive"]:
                _out("note: no metric changed, so the gate gives no evidence that this change helps.")
            _out(f"active version: {res['after']}")
        elif args.learn_cmd == "history":
            vs = lr.versions()
            for v in vs["items"]:
                note = v["gate"]["note"] if v["gate"] else v["reason"]
                _out(f"{v['id']:<5}{v['status']:<12}parent {v['parent'] or '-':<4}{v['lexicon_terms']} terms, {v['priors']} priors  {note}")
            for e in vs["audit"]:
                _out(f"  audit #{e['seq']} {e['action']} {e['version']}: {e['reason']}")
            _out(f"active: {vs['active']}")
        elif args.learn_cmd == "rollback":
            _out(lr.rollback(args.to)["message"])
    except AppError as e:
        _err(f"error: {e.message}")
        return 2
    finally:
        app.close()
    return 0


def cmd_fit_csv(args) -> int:
    """Fit measured ParameterRecords from a CSV file (newton_cooling, buffer_store, queue_service, resource_allocation)."""
    from experiments.fitting import fit_csv
    try:
        with open(args.file, encoding="utf-8-sig") as f:
            csv_text = f.read(5 * 1024 * 1024)
    except (OSError, UnicodeDecodeError) as e:
        _err(f"error: cannot read {args.file}: {e}")
        return 2
    source = args.source or os.path.basename(args.file)
    try:
        res = fit_csv(csv_text, model=args.model, ambient_temp=args.ambient, source=source)
    except ValueError as e:
        _err(f"error: {e}")
        return 2
    if args.format == "json":
        body = json.dumps(res, indent=2, sort_keys=True)
    else:
        lines = [f"status: {res['status']}", f"model: {res['model'] or '(none matched)'}"]
        if res.get("diagnostics"):
            diag = ", ".join(f"{k}={v}" for k, v in res["diagnostics"].items() if v is not None and not isinstance(v, (list, dict)))
            if diag:
                lines.append(f"diagnostics: {diag}")
        if res["records"]:
            lines.append("parameters:")
            for r in res["records"]:
                lines.append(f"  {r['name']}: {r['nominal']} {r['unit']} [{r['low']}, {r['high']}] ({r['kind']}, {r['confidence']})")
        if res.get("still_needed"):
            lines.append("still_needed: " + ", ".join(res["still_needed"]))
        for n in res.get("notes") or ():
            lines.append(f"note: {n}")
        body = "\n".join(lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(body)
        _err(f"written to {args.out}")
    else:
        _out(body)
    return 0 if res["status"] == "fitted" else 1


def cmd_version(args) -> int:
    _out(f"isomorph {__version__} (python {sys.version.split()[0]})")
    return 0


# ------------------------------------------------------------------ parser
def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", help="data directory (default: $ISOMORPH_HOME or ~/.isomorph)")
    p = argparse.ArgumentParser(prog="isomorph", description="ISOMORPH cross-domain structural discovery. Runs with the Python standard library only.")
    sub = p.add_subparsers(dest="cmd", metavar="command")

    s = sub.add_parser("serve", parents=[common], help="start the web app and API")
    s.add_argument("--host", help="bind address (default 127.0.0.1; non-local needs ISOMORPH_TOKEN)")
    s.add_argument("--port", type=int, help=f"port (default {DEFAULT_PORT}, next free port is used if busy)")
    s.add_argument("--strict-port", action="store_true", help="fail instead of picking another port")
    s.add_argument("--no-browser", action="store_true", help="do not open a browser")
    s.add_argument("--verbose", action="store_true", help="log every request")
    s.set_defaults(fn=cmd_serve)

    d = sub.add_parser("doctor", parents=[common], help="check that this install works")
    d.add_argument("--host")
    d.add_argument("--port", type=int)
    d.set_defaults(fn=cmd_doctor)

    a = sub.add_parser("analyze", parents=[common], help="analyze a problem and print a report")
    a.add_argument("text", nargs="?", help="problem description")
    a.add_argument("--file", "-f", help="read the problem description from a file")
    a.add_argument("--example", help="analyze a worked example by id (list them with `isomorph examples`)")
    a.add_argument("--title", help="report title")
    a.add_argument("--format", choices=("md", "json"), default="md")
    a.add_argument("--out", "-o", help="write the report to this file")
    a.add_argument("--ai-perception", action="store_true",
                   help="OPT IN: let an AI provider propose entities, roles, relations and constraints (marked ai_hypothesis). "
                        "Needs AI_PROVIDER and its API key; fails instead of falling back")
    a.add_argument("--provider", choices=("openai", "gemini", "anthropic", "ollama"), help="provider for --ai-perception (default: $AI_PROVIDER)")
    a.set_defaults(fn=cmd_analyze)

    ev = sub.add_parser("eval-perception", help="measure AI-assisted perception on the held-out set (needs a provider key and network)")
    ev.add_argument("--provider", choices=("openai", "gemini", "anthropic", "ollama"), help="default: $AI_PROVIDER")
    ev.add_argument("--out", "-o", help="results file (default: data/benchmark_problems/ai_perception_results/)")
    ev.add_argument("--limit", type=int, help="only the first N problems (cheap smoke run; do not quote as the result)")
    ev.add_argument("--plumbing-test", action="store_true",
                    help="use the built-in fake provider to test the harness. Output is NOT AI performance")
    ev.set_defaults(fn=cmd_eval_perception)

    fc = sub.add_parser("fit-csv", help="fit measured simulation ParameterRecords from a CSV file")
    fc.add_argument("file", help="path to CSV file with header row")
    fc.add_argument("--model", choices=("newton_cooling", "buffer_store", "queue_service", "resource_allocation"),
                    help="model to fit (default: auto-detect from column headers)")
    fc.add_argument("--ambient", type=float, help="known ambient temperature for newton_cooling")
    fc.add_argument("--source", help="source label stored on ParameterRecords (default: file basename)")
    fc.add_argument("--format", choices=("text", "json"), default="text")
    fc.add_argument("--out", "-o", help="write output to this file")
    fc.set_defaults(fn=cmd_fit_csv)

    u = sub.add_parser("upload", parents=[common], help="validate, store and read a file (txt, md, csv, pdf, png, jpeg)")
    u.add_argument("file")
    u.add_argument("--analyze", action="store_true", help="start a discovery from the extracted text when it was read")
    u.add_argument("--title", help="discovery title with --analyze")
    u.add_argument("--interpret", metavar="PROVIDER", help="vision capable provider for images (raises if unsupported)")
    u.set_defaults(fn=cmd_upload)

    sub.add_parser("examples", parents=[common], help="list the worked examples").set_defaults(fn=cmd_examples)
    sub.add_parser("seed", parents=[common], help="store the bundled demo discovery").set_defaults(fn=cmd_seed)
    sub.add_parser("validate", parents=[common], help="validate the seed knowledge base").set_defaults(fn=cmd_validate)
    sub.add_parser("list", parents=[common], help="list stored discoveries").set_defaults(fn=cmd_list)

    b = sub.add_parser("backup", parents=[common], help="write a consistent backup of the database")
    b.add_argument("dest", nargs="?", help="backup file (default: <home>/backups/isomorph-<time>.db)")
    b.set_defaults(fn=cmd_backup)

    r = sub.add_parser("restore", parents=[common], help="replace the database with a backup")
    r.add_argument("source", help="backup file")
    r.add_argument("--yes", "-y", action="store_true", help="do not ask for confirmation")
    r.add_argument("--force", action="store_true", help="skip the check for a running server")
    r.set_defaults(fn=cmd_restore)

    e = sub.add_parser("export", parents=[common], help="export every discovery and note as JSON")
    e.add_argument("--out", "-o", help="output file (default: stdout)")
    e.set_defaults(fn=cmd_export)

    x = sub.add_parser("reset", parents=[common], help="delete all discoveries and notes (backs up first)")
    x.add_argument("--yes", "-y", action="store_true")
    x.add_argument("--no-backup", action="store_true")
    x.add_argument("--force", action="store_true", help="skip the check for a running server")
    x.set_defaults(fn=cmd_reset)

    ln = sub.add_parser("learn", help="self-improving loop: evidence, gated improvement cycles, versions, rollback")
    lsub = ln.add_subparsers(dest="learn_cmd", metavar="action", required=True)
    lsub.add_parser("status", parents=[common], help="active version, evidence counts, pending proposal, last gate report")
    lc = lsub.add_parser("correct", parents=[common], help="record that a word has a given role")
    lc.add_argument("--term", required=True, help="1 to 4 lowercase words, for example 'zorblat'")
    lc.add_argument("--role", required=True, help="a role from the fixed role set")
    lc.add_argument("--run", help="discovery id the correction comes from (corrections from distinct runs count separately)")
    lsub.add_parser("cycle", parents=[common], help="build a candidate from evidence, run the gate, activate or reject")
    lsub.add_parser("history", parents=[common], help="list versions and the audit log")
    lr = lsub.add_parser("rollback", parents=[common], help="make the previous (or --to) version active again")
    lr.add_argument("--to", help="version id (default: the parent of the active version)")
    ln.set_defaults(fn=cmd_learn)

    def _cmd_mcp(_args) -> int:
        from .mcp_server import run_stdio_server
        return run_stdio_server()

    sub.add_parser("mcp", help="run the stdio Model Context Protocol (MCP) server").set_defaults(fn=_cmd_mcp)
    sub.add_parser("version", help="print the version").set_defaults(fn=cmd_version)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        parser.print_help()
        return 0
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0
    except OSError as e:
        if e.errno in (errno.EROFS, errno.EACCES, errno.EPERM):
            _err(f"error: cannot write to the data directory ({e.strerror}: {e.filename}). Set ISOMORPH_HOME to a writable directory, for example ISOMORPH_HOME=/tmp/isomorph.")
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
