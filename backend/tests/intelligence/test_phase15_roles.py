"""Phase 15: role-labelled development set, the extra role vocabulary, and the guard against memorising held-out words."""
import glob
import json
import os
import re

import pytest

from evaluation.perception import evaluate
from intelligence.perception import perceive_text
from intelligence.perception.service import EVERYDAY_TERMS, LEXICON, ROLE_LEXICON, ROLE_LEXICON_EXTRA, SYNONYMS
from intelligence.schemas import ROLES
from knowledge_base.loader import data_dir

BENCH = os.path.join(data_dir(), "benchmark_problems")
DEV = os.path.join(BENCH, "perception_roles_dev.json")
HELDOUT = os.path.join(BENCH, "perception_heldout.json")


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _roles(text):
    return {n.label: n.role for n in perceive_text(text, "t").problem.graph.nodes}


def test_role_dev_set_is_well_formed():
    d = _load(DEV)
    probs = d["problems"]
    assert len(probs) >= 40 and len({p["id"] for p in probs}) == len(probs)
    assert d["label_status"] == "author_labelled" and d["independent_review"] == "none"
    for p in probs:
        assert p["entities"], p["id"]
        for e in p["entities"]:
            assert e["role"] in ROLES, (p["id"], e)
            assert e["phrase"].lower() in p["text"].lower(), (p["id"], e)


def test_role_dev_set_shares_no_sentence_or_phrase_with_other_sets():
    dev = _load(DEV)["problems"]
    held = _load(HELDOUT)["problems"]
    held_phrases = {e["phrase"].lower() for p in held for e in p["entities"]}
    assert not [e["phrase"] for p in dev for e in p["entities"] if e["phrase"].lower() in held_phrases]
    others = "".join(open(f, encoding="utf-8").read().lower() for f in
                     glob.glob(os.path.join(data_dir(), "demo", "*.json")) + [os.path.join(BENCH, n) for n in
                     ("perception_dev.json", "benchmarks.json", "perception_heldout.json", "heldout_labels.json")])
    for p in dev:
        for sent in re.split(r"(?<=[.!?])\s+", p["text"]):
            assert sent.lower() not in others, (p["id"], sent)


def test_role_dev_set_metrics_do_not_regress():
    m, _ = evaluate(data_path=DEV)
    assert m["problems"] >= 40
    # measured on the merged 94-problem tuning set (545 entities): accuracy 0.596, precision when assigned 0.807,
    # coverage 0.727 (phase 15 alone on its 45 problems: 0.626, 0.838, 0.670)
    assert m["role_accuracy"] >= 0.59 and m["precision_when_assigned"] >= 0.80 and m["role_coverage"] >= 0.70


def test_extra_vocabulary_never_overrides_the_original_lexicon():
    for role, terms in ROLE_LEXICON_EXTRA.items():
        for t in terms:
            original = next((r for r, ts in ROLE_LEXICON.items() if t in ts), None)
            if t in EVERYDAY_TERMS and t not in LEXICON:  # same-role term kept as a weaker "everyday" term
                assert SYNONYMS[t] in LEXICON and LEXICON[SYNONYMS[t]] == role, t
                continue
            assert LEXICON[t] == (original or role), t
            assert role in ROLES


def test_extra_vocabulary_does_not_memorise_the_frozen_held_out_set():
    held = _load(HELDOUT)["problems"]
    held_words = {w for p in held for e in p["entities"] for w in re.split(r"[\s-]+", e["phrase"].lower())}
    extra_words = {w for terms in ROLE_LEXICON_EXTRA.values() for t in terms for w in t.split()}
    assert not held_words & extra_words, sorted(held_words & extra_words)
    # whole held-out phrases found in the lexicon or the synonym table: only the one that was there before phase 15
    phrases = {e["phrase"].lower() for p in held for e in p["entities"]}
    assert (phrases & (set(LEXICON) | set(SYNONYMS))) <= {"cistern"}


@pytest.mark.parametrize("text,label,role", [
    ("The cellar keeps the cheese cool.", "cellar", "buffer"),
    ("The tram crosses the river.", "tram", "conduit"),
    ("The referee ends the game.", "referee", "controller"),
    ("The toaster heats the bread.", "toaster", "transformer"),
    ("The wellhead supplies the pipeline.", "wellhead", "source"),
    ("The sewer receives the wastewater.", "sewer", "sink"),
    ("The turnstile limits the crowd.", "turnstile", "regulator"),
])
def test_new_vocabulary_gives_roles_from_the_lexicon(text, label, role):
    assert _roles(text)[label] == role


def test_ordinary_prose_still_gets_no_roles_from_the_new_words():
    roles = _roles("We tap into the pool of talent. Work will pile up in the fast lane. The grid of ideas on the gas of hope.")
    assert not [l for l, r in roles.items() if r is not None and l in ("tap", "pool", "pile", "lane", "grid", "gas")]
