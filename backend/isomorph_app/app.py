"""Application wiring shared by the server and the CLI. Stdlib only."""
from __future__ import annotations

import os
from typing import Optional

from ai_providers import get_provider
from ai_providers.base import ProviderError
from core.config import load_settings
from core.errors import AppError, Conflict, NotFound, ValidationFailed
from core.extract import extract
from core.uploads import find_stored, interpretation, store_upload, validate_upload
from services.learning import LearningService, normalize_term
from services.knowledge import KnowledgeBase, default_knowledge
from services.orchestrator import STAGES, Orchestrator
from services.reports import build_report, report_markdown
from services.sqlite_store import SqliteAnnotationStore, SqliteDatabase, SqliteRunStore
from workers.job_runner import JobRunner
from workers.recovery import recover_interrupted_runs

from .config import AppConfig

TERMINAL = ("done", "failed", "cancelled")


class App:
    def __init__(self, config: AppConfig, knowledge: Optional[KnowledgeBase] = None, synchronous: bool = False):
        self.config = config
        config.ensure_dirs()
        self.db = SqliteDatabase(config.db_path)
        self.store = SqliteRunStore(self.db)
        self.annotations = SqliteAnnotationStore(self.db)
        self.settings = load_settings()
        self.kb = knowledge or default_knowledge()
        self.learning = LearningService(config.learning_dir)
        self.orch = Orchestrator(self.store, self.kb, provider_factory=lambda name: get_provider(self.settings, name),
                                 learned_source=self.learning.active,
                                 ai_perception_default=self.settings.ai_perception)
        # a process that died mid run leaves queued/running rows no worker will finish
        self.recovered = recover_interrupted_runs(self.store)
        self.jobs = JobRunner(self.orch, max_workers=config.worker_threads, synchronous=synchronous)

    # ------------------------------------------------------------------ runs
    def start_run(self, text=None, problem=None, title: str = "", config: Optional[dict] = None,
                  parameters: Optional[dict] = None) -> dict:
        run = self.orch.create_run(text=text, problem=problem, title=title, config=config, parameters=parameters)
        self.jobs.submit(run.id)
        return {"id": run.id, "status": run.status}

    # ------------------------------------------------------------------ uploads
    UPLOAD_SCOPE = "local"

    def _extract(self, kind: str, data: bytes, vision_provider: Optional[str] = None):
        provider = None
        if vision_provider and kind in ("png", "jpeg"):
            try:
                provider = get_provider(self.settings, vision_provider)
                return extract(kind, data, provider)
            except ProviderError as e:  # never fall back or invent: surface the failure
                raise AppError(f"image interpretation failed: {e}", code="provider_error", status=502)
        return extract(kind, data)

    def upload(self, filename: str, data: bytes, vision_provider: Optional[str] = None) -> dict:
        """Validate, store and read an uploaded file. Returns provenance, an honest `interpreted` flag and a text preview."""
        up = validate_upload(filename, data, self.config.max_body_bytes)
        ex = self._extract(up.kind, up.data, vision_provider)
        rec = store_upload(self.config.uploads_dir, self.UPLOAD_SCOPE, up, ex)
        rec.update(kind=up.kind, extraction=ex.to_dict())
        return rec

    def _load_upload(self, upload_id: str):
        found = find_stored(self.config.uploads_dir, self.UPLOAD_SCOPE, upload_id)
        if found is None:
            raise NotFound("upload not found")
        path, kind = found
        cache = self.__dict__.setdefault("_extract_cache", {})
        if upload_id in cache:  # content addressed, so the digest fully determines the result
            ex, size = cache[upload_id]
        else:
            with open(path, "rb") as f:
                data = f.read()
            ex, size = extract(kind, data), len(data)
            if len(cache) >= 16:
                cache.pop(next(iter(cache)))
            cache[upload_id] = (ex, size)
        rec = {"sha256": upload_id, "kind": kind, "size": size, **interpretation(kind, ex)}
        if not ex.interpreted:
            raise ValidationFailed(rec["note"] or f"{kind} upload was not interpreted")
        return kind, ex, rec

    def start_run_from_upload(self, upload_id: str, title: str = "", config: Optional[dict] = None) -> dict:
        from intelligence.perception.service import perceive_csv
        kind, ex, rec = self._load_upload(upload_id)
        if kind == "csv":
            per = perceive_csv(ex.text, title or "csv data")
            run = self.orch.create_run(problem=per.problem.to_dict(), title=title, config=config)
        else:
            run = self.orch.create_run(text=ex.text, title=title, config=config)
        run.input["source_upload"] = {"sha256": upload_id, "kind": kind, "method": ex.method, "chars": len(ex.text),
                                      "truncated": ex.truncated}
        self.store.save(run)
        self.jobs.submit(run.id)
        return {"id": run.id, "status": run.status}

    def analyze(self, text: str, title: str = "", config: Optional[dict] = None, parameters: Optional[dict] = None) -> dict:
        """Run a discovery to completion in the calling thread and return the run record dict."""
        run = self.orch.create_run(text=text, title=title, config=config, parameters=parameters)
        self.orch.run(run.id)
        return self.store.get(run.id).to_dict()

    def require_run(self, run_id: str):
        run = self.store.get(run_id) if _valid_id(run_id) else None
        if run is None:
            raise NotFound("discovery not found")
        return run

    def _requeue(self, run_id: str, action) -> dict:
        if self.jobs.is_active(run_id):
            raise Conflict("this discovery is already running")
        run = self.require_run(run_id)
        if run.status in ("queued", "running"):
            raise Conflict("this discovery is already running")
        run.status, run.error = "queued", None
        self.store.save(run)
        self.jobs.submit(run_id, action)
        return {"id": run_id, "status": "queued"}

    def rerun(self, run_id: str, stage: str, mode: str) -> dict:
        if stage not in STAGES:
            raise NotFound(f"unknown stage '{stage}'")
        if mode == "downstream":
            return self._requeue(run_id, lambda cancel: self.orch.rerun_downstream(run_id, stage, cancel))
        if mode == "from":
            return self._requeue(run_id, lambda cancel: self.orch.rerun_from(run_id, stage, cancel))
        raise ValidationFailed("mode must be 'downstream' or 'from'")

    def update_parameters(self, run_id: str, parameters: Optional[dict], rerun: bool = True) -> dict:
        """Store new parameter records on a run and, by default, rerun hypothesis generation and validation."""
        if self.jobs.is_active(run_id):
            raise Conflict("this discovery is already running")
        self.require_run(run_id)
        run = self.orch.update_parameters(run_id, parameters)
        if not rerun:
            return {"id": run_id, "status": run.status, "parameters": run.input.get("parameters")}
        return self._requeue(run_id, lambda cancel: self.orch.run(run_id, cancel))

    def resume(self, run_id: str) -> dict:
        return self._requeue(run_id, lambda cancel: self.orch.run(run_id, cancel))

    def cancel(self, run_id: str) -> dict:
        run = self.require_run(run_id)
        if run.status not in ("queued", "running"):
            raise Conflict(f"discovery is {run.status}, nothing to cancel")
        self.jobs.cancel(run_id)
        return {"id": run_id, "status": run.status, "cancel_requested": True}

    def delete_run(self, run_id: str) -> None:
        run = self.require_run(run_id)
        if run.status in ("queued", "running") and self.jobs.is_active(run_id):
            raise Conflict("cancel the discovery before deleting it")
        self.store.delete(run_id)

    # ------------------------------------------------------------------ reports and annotations
    def report(self, run_id: str, fmt: str = "md"):
        run = self.require_run(run_id)
        title = (run.input or {}).get("title") or "ISOMORPH discovery report"
        rep = build_report(title, run.to_dict())
        notes = self.visible_annotations(run_id)
        if fmt == "json":
            rep["annotations"] = notes
            return rep
        md = report_markdown(rep)
        if notes:
            lines = ["## Reviewer decisions (provenance: user)"]
            for h, a in sorted(notes.items()):
                lines.append(f"- {h}: {a['decision']}" + (f". {a['note']}" if a["note"] else ""))
            md = md.rstrip("\n") + "\n\n" + "\n".join(lines) + "\n"
        return md

    def hypothesis_ids(self, run_id: str) -> set:
        run = self.require_run(run_id)
        out = run.stages["hypothesis_generation"].output
        return {h.get("id") for h in (out or {}).get("hypotheses", [])}

    def visible_annotations(self, run_id: str) -> dict:
        """Notes are keyed by positional hypothesis id, so hide those whose hypothesis no longer exists."""
        current = self.hypothesis_ids(run_id)
        return {k: v for k, v in self.annotations.list(run_id).items() if k in current}

    # ------------------------------------------------------------------ learning
    def set_annotation(self, run_id: str, hypothesis_id: str, decision: str, note: str) -> dict:
        """Store a reviewer decision and, for a real decision, record it as hypothesis feedback evidence."""
        rec = self.annotations.set(run_id, hypothesis_id, decision, note)
        if decision != "none":
            run = self.require_run(run_id)
            stages = {n: s.output or {} for n, s in run.stages.items()}
            domain = stages["structural_extraction"].get("query_domain")
            concept_type = None
            for h in stages["hypothesis_generation"].get("hypotheses", []):
                if h.get("id") == hypothesis_id:
                    for cid in h.get("based_on") or []:
                        concept_type = str(cid).split(":", 1)[0]
                        break
            if concept_type:
                self.learning.record_feedback(run_id, hypothesis_id, decision, concept_type, domain)
        return rec

    def correct_role(self, run_id: Optional[str], entity_label: str, role: str, note: str = "") -> dict:
        """Record a role correction as evidence. Returns the evidence and what is still needed before it is learned."""
        if run_id:
            self.require_run(run_id)
        term = normalize_term(entity_label)
        ev = self.learning.record_correction(term, role, run_id or None)
        support = self.learning.term_support(term)
        agreeing = support.get(role, 0)
        if agreeing >= 2:
            clar = (f"'{term}' now has {agreeing} corrections to {role}. Run an improvement cycle to test it against the gate.")
        else:
            clar = (f"Recorded '{term}' as {role}. It becomes a learned term after corrections from 2 distinct runs agree, "
                    f"then an improvement cycle must pass the gate (now {agreeing}).")
        return {"evidence": ev, "term": term, "role": role, "note": note, "support": support, "clarification": clar}

    def edit_stage(self, run_id: str, stage: str, output: dict):
        """Edit a stage output. A user changed role in the perception stage counts as role correction evidence."""
        before = {}
        if stage == "perception":
            old = self.require_run(run_id).stages["perception"].output or {}
            before = {n.get("id"): n.get("role") for n in ((old.get("problem") or {}).get("graph") or {}).get("nodes", [])}
        run = self.orch.edit_stage(run_id, stage, output)
        if stage == "perception":
            from intelligence.schemas import ROLES
            for n in ((output.get("problem") or {}).get("graph") or {}).get("nodes", []):
                role = n.get("role")
                if n.get("id") in before and role in ROLES and role != before[n.get("id")]:
                    try:
                        self.learning.record_correction(normalize_term(str(n.get("label", ""))), role, run_id)
                    except ValidationFailed:
                        pass  # a label that is not a plain lowercase term cannot be learned
        return run

    # ------------------------------------------------------------------ misc
    def examples(self) -> list:
        """Worked examples from data/demo (same files scripts/run_demo.py reads), cached after the first read."""
        if "_examples" not in self.__dict__:
            from knowledge_base.loader import load_examples
            self._examples = load_examples()
        return self._examples

    def health(self) -> dict:
        from . import __version__
        return {"status": "ok", "version": __version__, "schema_version": self.db.schema_version(),
                "runs": self.store.list_runs(limit=1)["total"]}

    def close(self) -> None:
        self.jobs.shutdown()


def _valid_id(run_id: str) -> bool:
    return bool(run_id) and len(run_id) <= 64 and all(c.isalnum() or c in "-_" for c in run_id)


def knowledge_summary(kb: KnowledgeBase) -> dict:
    return {"systems": len(kb.systems), "domains": len(kb.domains_doc.get("domains", []))}


def data_files_present(home: str) -> bool:
    return os.path.isdir(home)
