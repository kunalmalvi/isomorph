"""Domain registry: distance between domains and lexical domain detection.

Detection is a TF-IDF nearest-domain classifier. Each domain is described by one bag of words built from the
domain's name, description and vocabulary in data/domains/domains.json plus the name, summary, element labels and
constraint texts of every knowledge base system filed under that domain. A word's weight is damped by how many
domains use it (inverse domain frequency, log(N / df)): a word every domain uses ("flow", "supply", "control") carries
no weight, a word only one domain uses carries the most. The problem text is scored by cosine similarity against
every domain. The result reports the best domain, the runner-up, the margin between them and the words that drove
the score, and is flagged low confidence when the margin or the evidence is small. It is a lexical heuristic: it
reads vocabulary, not meaning, and the 12 domains are the knowledge base's filing scheme, not a full taxonomy.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from ..lexical import FUNCTION_WORDS

# Words that describe any problem statement rather than a field: goal phrasing, generic quantities and time words.
# Closed-class words are removed through FUNCTION_WORDS.
GENERIC_WORDS = frozenset(("goal aim want wants keep keeps need needs make makes get gets let lets give gives take takes "
                           "problem system systems model process level levels value values rate rates time times "
                           "number amount quantity quantities count "
                           "day days hour hours year years minute minutes second seconds week weeks "
                           "high low higher lower large small big new old good well steady stable "
                           "change changes changing increase increases decrease decreases reduce reduces "
                           "stay stays within must should cannot never").split())
VOCAB_WEIGHT = 3          # each domains.json vocabulary word counts as this many mentions
# Confidence rule, tuned on data/benchmark_problems/perception_dev.json only (see docs/benchmark-notes.md, phase 14).
MIN_MARGIN = 0.25         # (best - runner_up) / best below this: low confidence
MIN_SCORE = 0.11          # best cosine below this: low confidence (little domain-specific vocabulary)
MIN_TERMS = 2             # fewer distinct words supporting the best domain: low confidence
METHOD = ("tf-idf cosine against per-domain word profiles built from domains.json and the knowledge base systems; "
          "words used by many domains are down-weighted")


def _stem(w: str) -> str:
    """Light suffix stripping, applied identically to domain profiles and problem text."""
    if w.endswith("'s"):
        w = w[:-2]
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith(("sses", "ches", "shes", "xes")) and len(w) > 4:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        w = w[:-1]
    for suf in ("ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            if len(w) > 2 and w[-1] == w[-2] and w[-1] not in "lsz":
                w = w[:-1]
            elif w.endswith("i"):
                w = w[:-1] + "y"
            break
    return w


def domain_tokens(text: str) -> List[str]:
    out = []
    for w in re.findall(r"[a-z][a-z']+", (text or "").lower()):
        w = w.strip("'")
        if len(w) < 3 or w in FUNCTION_WORDS or w in GENERIC_WORDS:
            continue
        s = _stem(w)
        if len(s) >= 3 and s not in GENERIC_WORDS:
            out.append(s)
    return out


@dataclass
class Domain:
    id: str
    name: str
    family: str
    description: str
    vocabulary: List[str]


class DomainRegistry:
    def __init__(self, doc: Optional[dict] = None, systems: Optional[Sequence] = None):
        doc = doc or {"domains": [], "family_distance": {}}
        self.domains: Dict[str, Domain] = {d["id"]: Domain(d["id"], d["name"], d["family"], d.get("description", ""),
                                                           list(d.get("vocabulary", []))) for d in doc["domains"]}
        self.family_distance = dict(doc.get("family_distance", {}))
        self._systems = list(systems) if systems is not None else None
        self._profiles: Optional[Dict[str, Dict[str, float]]] = None
        self._idf: Dict[str, float] = {}
        self.profile_sources: Dict[str, int] = {}

    def get(self, domain_id: str) -> Optional[Domain]:
        return self.domains.get(domain_id)

    def distance(self, a: str, b: str) -> float:
        """0 for the same domain, family based distance otherwise, 1.0 if a domain is unknown."""
        if a == b:
            return 0.0
        da, db = self.domains.get(a), self.domains.get(b)
        if da is None or db is None:
            return 1.0
        key = "-".join(sorted((da.family, db.family)))
        return float(self.family_distance.get(key, 1.0))

    def is_cross_domain(self, a: str, b: str) -> bool:
        return a != b

    # ------------------------------------------------------------------ detection
    def _load_systems(self) -> List:
        if self._systems is None:
            try:
                from knowledge_base.loader import load_systems
                self._systems = load_systems()
            except (OSError, ValueError, ImportError):
                self._systems = []
        return self._systems

    def profiles(self) -> Dict[str, Dict[str, float]]:
        """Unit-length tf-idf word profile per domain (built once)."""
        if self._profiles is not None:
            return self._profiles
        counts: Dict[str, Dict[str, int]] = {d: {} for d in self.domains}

        def add(did, text, weight=1):
            c = counts[did]
            for t in domain_tokens(text):
                c[t] = c.get(t, 0) + weight

        for d in self.domains.values():
            add(d.id, d.name + " " + d.description)
            add(d.id, " ".join(d.vocabulary), VOCAB_WEIGHT)
        self.profile_sources = {d: 0 for d in self.domains}
        for s in self._load_systems() if self.domains else []:
            if s.domain in counts:
                add(s.domain, s.text())
                self.profile_sources[s.domain] += 1
        n = max(len(counts), 1)
        df: Dict[str, int] = {}
        for c in counts.values():
            for t in c:
                df[t] = df.get(t, 0) + 1
        self._idf = {t: math.log(n / k) for t, k in df.items()}
        prof = {}
        for did, c in counts.items():
            vec = {t: (1.0 + math.log(k)) * self._idf[t] for t, k in c.items() if self._idf[t] > 0}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            prof[did] = {t: v / norm for t, v in vec.items()}
        self._profiles = prof
        return prof

    def _scores(self, text: str) -> Tuple[List[Tuple[str, float]], Dict[str, List[Tuple[str, float]]]]:
        prof = self.profiles()
        tf: Dict[str, int] = {}
        for t in domain_tokens(text):
            tf[t] = tf.get(t, 0) + 1
        q = {t: (1.0 + math.log(k)) * self._idf.get(t, 0.0) for t, k in tf.items()}
        q = {t: v for t, v in q.items() if v > 0}
        norm = math.sqrt(sum(v * v for v in q.values())) or 1.0
        scored, evidence = [], {}
        for did, p in prof.items():
            contrib = [(t, (v / norm) * p[t]) for t, v in q.items() if t in p]
            s = sum(c for _, c in contrib)
            if s > 0:
                scored.append((did, s))
                evidence[did] = sorted(contrib, key=lambda x: (-x[1], x[0]))
        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored, evidence

    def classify_text(self, text: str, top: int = 3) -> List[Tuple[str, float]]:
        """Domains ranked by tf-idf cosine with the text (lexical heuristic). Empty if no domain word occurs."""
        scored, _ = self._scores(text)
        return [(d, round(s, 4)) for d, s in scored[:top]]

    def domain_detection(self, text: str, top: int = 3) -> dict:
        """Best domain with its confidence and the runner-up.

        confidence is the relative margin (best - runner_up) / best, in [0, 1]. low_confidence is set when that margin
        is below MIN_MARGIN, the best cosine is below MIN_SCORE, or fewer than MIN_TERMS words support the best domain. With no domain word at all the domain is 'unknown'.
        """
        scored, evidence = self._scores(text)
        if not scored:
            return {"domain": "unknown", "score": 0.0, "confidence": 0.0, "low_confidence": True, "runner_up": None,
                    "alternatives": [], "also_plausible": [], "evidence": [], "runner_up_evidence": [], "method": METHOD,
                    "note": "no domain-specific vocabulary found; domain not determined"}
        best, s1 = scored[0]
        runner = scored[1] if len(scored) > 1 else None
        s2 = runner[1] if runner else 0.0
        margin = (s1 - s2) / s1 if s1 > 0 else 0.0
        support = len(evidence[best])
        low = margin < MIN_MARGIN or s1 < MIN_SCORE or support < MIN_TERMS
        name = lambda d: self.domains[d].name if d in self.domains else d  # noqa: E731
        # every domain within the low-confidence margin of the best is "also plausible" (at least the runner-up)
        plausible = [d for d, s in scored[1:top] if s >= s1 * (1 - MIN_MARGIN)] or ([runner[0]] if runner else [])
        if low:
            why = ("small margin over the runner-up" if margin < MIN_MARGIN else
                   "little domain-specific vocabulary" if s1 < MIN_SCORE else "only one supporting word")
            note = (f"low confidence ({why}), also plausible: {', '.join(name(d) for d in plausible)}" if plausible
                    else f"low confidence ({why})")
        else:
            note = f"{name(best)}, ahead of {name(runner[0])}" if runner else name(best)
        return {"domain": best, "score": round(s1, 4), "confidence": round(margin, 3), "low_confidence": low,
                "runner_up": {"domain": runner[0], "score": round(s2, 4)} if runner else None,
                "alternatives": [{"domain": d, "score": round(s, 4)} for d, s in scored[1:top]],
                "also_plausible": plausible if low else [],
                "evidence": [t for t, _ in evidence[best][:6]],
                "runner_up_evidence": [t for t, _ in evidence[runner[0]][:6]] if runner else [],
                "method": METHOD, "note": note}

    def detect_domain(self, text: str) -> str:
        return self.domain_detection(text)["domain"]
