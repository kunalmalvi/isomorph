"""Structural model: a graph plus derived functional, dynamic and constraint descriptors."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Union

from ..schemas import (Graph, Problem, System, CONSTRAINT_TAGS, DYNAMICS_TAGS, BEHAVIOUR_TAGS)
from ..graph_engine import metrics as graph_metrics

# Keyword cues (stem match) used to tag text with dynamics / constraint / behaviour tags.
DYNAMICS_CUES = {
    "negative_feedback": ["feedback", "regulat", "setpoint", "set point", "homeosta", "self-correct", "stabili"],
    "positive_feedback": ["runaway", "reinforc", "autocatal", "snowball", "avalanche", "amplif"],
    "oscillation": ["oscillat", "cycl", "periodic", "vibrat", "chatter", "wave"],
    "saturation": ["saturat", "plateau", "limit", "capacity", "clip"],
    "threshold": ["threshold", "trigger", "onset", "yield", "buckl", "breakdown"],
    "delay": ["delay", "lag", "latency", "dead time", "transport time"],
    "accumulation": ["accumulat", "buildup", "build-up", "inventory", "stock", "queue", "backlog"],
    "decay": ["decay", "attenuat", "dissipat", "wear", "fade", "relax"],
    "equilibrium": ["equilibri", "steady state", "steady-state", "balance"],
    "queueing": ["queue", "waiting", "congest", "backlog"],
    "load_sharing": ["load shar", "distribut", "parallel", "redundan", "spread"],
    "cascade": ["cascad", "propagat", "domino", "chain reaction"],
    "damping": ["damp", "absorb", "cushion", "dissipat"],
    "adaptation": ["adapt", "learn", "evolv", "tuning", "adjust"],
}
CONSTRAINT_CUES = {
    "capacity_limit": ["capacity", "maximum", "max ", "at most", "no more than", "upper limit"],
    "conservation": ["conserv", "mass balance", "balance of", "volume constancy", "constant volume"],
    "hard_limit": ["must not", "never exceed", "cannot exceed", "hard limit", "must stay"],
    "stability_margin": ["stability", "stable", "margin"],
    "resource_scarcity": ["scarce", "limited supply", "budget", "limited resource", "finite"],
    "safety_bound": ["safety", "safe ", "fracture", "failure", "rupture", "damage", "overload", "tolerance"],
    "rate_limit": ["rate limit", "per second", "per hour", "throughput", "speed limit", "slew"],
    "non_negativity": ["non-negative", "cannot be negative", "nonnegative"],
    "delay_bound": ["deadline", "latency", "response time", "time limit"],
    "equilibrium_condition": ["equilibrium", "steady state"],
}
BEHAVIOUR_CUES = {
    "regulate": ["regulat", "control", "maintain", "keep", "stabili"],
    "distribute": ["distribut", "spread", "share", "allocat"],
    "buffer": ["buffer", "reservoir", "cushion", "inventory"],
    "amplify": ["amplif", "gain", "multiply"],
    "dissipate": ["dissipat", "damp", "absorb"],
    "convert": ["convert", "transform", "reduce thickness", "roll", "shape"],
    "transport": ["transport", "carry", "move", "deliver", "convey"],
    "sense": ["sense", "measure", "monitor", "detect"],
    "oscillate": ["oscillat", "cycle", "vibrat"],
    "allocate": ["allocat", "schedule", "assign"],
    "filter": ["filter", "select"],
    "compete": ["compet", "contend"],
    "store": ["store", "storage", "hold"],
    "protect": ["protect", "prevent", "safe", "overload"],
    "reduce_variation": ["variation", "variance", "uniform", "consisten", "smooth", "tolerance"],
}


# Everyday phrasing of the same dynamics and behaviours ('stays near', 'the more ... the more', 'levels off'). These are
# general English idioms for feedback, growth and saturation, added to the cue lists above for problem text only;
# declared tags of seed systems are not affected.
EVERYDAY_DYNAMICS_CUES = {
    "negative_feedback": ["stay near", "stays near", "stay close to", "stays close to", "hold steady", "holds steady",
                          "kept steady", "keeps steady", "back toward", "back towards", "evens out", "even out",
                          "corrects itself", "self-limit", "pulls back"],
    "positive_feedback": ["the more it", "faster the larger", "faster the bigger", "the bigger it gets",
                          "the larger it gets", "feeds on itself", "vicious circle", "vicious cycle", "spiral",
                          "which causes more", "which adds more", "more and more", "compounds", "compounding"],
    "saturation": ["levels off", "level off", "levelling off", "leveling off", "tops out", "fills up", "runs low",
                   "runs out", "is full", "are full", "nearly full", "too full"],
    "threshold": ["spill over", "spills over", "overflow", "tips over", "once it reaches", "when it reaches"],
    "equilibrium": ["inflow equals outflow", "in equals out", "settles where", "settles at", "settles to"],
    "queueing": [" wait ", " waits ", "waiting", "in line", "line up", "lines up"],
    "accumulation": ["piles up", "pile up", "builds up", "build up", "savings", "fills from", "fills with"],
    "oscillation": ["back and forth", "swings", "overshoot", "fall into step", "falls into step", "in step"],
    "decay": ["drains", "leaks", "dies out", "die out", "lose interest", "loses interest", "wears off"],
    "cascade": ["passes it on", "pass it on", "word of mouth", "one after another"],
}
EVERYDAY_BEHAVIOUR_CUES = {
    "regulate": ["stay near", "stays near", "hold steady", "holds steady", "keeps steady", "settles", "evens out"],
    "amplify": ["the more it", "faster the larger", "faster the bigger", "feeds on itself", "doubles",
                "more and more", "compounds"],
    "store": ["savings", "saves", "fills", "stockpile"],
    "distribute": ["passes it on", "pass it on", "word of mouth", "hands out"],
    "reduce_variation": ["stay near", "stays near", "steady", "evens out"],
}


# Opposite conditions in two 'when' clauses ('when savings are low ... when they are high', 'open it when the soil is
# dry and close it when it is wet') describe a correction toward a middle: negative feedback that regulates.
OPPOSITE_STATES = (("low", "high"), ("dry", "wet"), ("cold", "hot"), ("empty", "full"), ("slow", "fast"),
                   ("too little", "too much"), ("below", "above"), ("short", "long"))


def opposite_conditions(text: str) -> bool:
    """True when the text has two 'when' / 'if' clauses that name opposite states of a pair."""
    t = text.lower()
    clauses = re.findall(r"\b(?:when|whenever|if)\b([^.;]*?)(?=\b(?:when|whenever|if)\b|[.;]|$)", t)
    if len(clauses) < 2:
        return False
    for a, b in OPPOSITE_STATES:
        has_a = [bool(re.search(r"\b" + a + r"\b", c)) for c in clauses]
        has_b = [bool(re.search(r"\b" + b + r"\b", c)) for c in clauses]
        if any(x and not y for x, y in zip(has_a, has_b)) and any(y and not x for x, y in zip(has_a, has_b)):
            return True
    return False


# General structural rules for everyday prose. Each rule is a regular expression over the lowercased text and the tags it
# implies. They describe sentence shapes (a rate compared with what something can handle, a waiting line that grows,
# a condition that switches an action, an effect that feeds its own cause, something passed on to others) and not the
# vocabulary of any one domain. They only apply to problem models with a sparse graph (see sparse_graph), never to seed
# systems. Every rule was kept only if removing it lowered the match probe dev MRR; see docs/benchmark-notes.md.
_GROW = r"grow|grows|growing|rise|rises|rising|build|builds|swell|swells|climb|climbs|mount|mounts|lengthen|lengthens|fill|fills"
_WAIT = r"line|queue|backlog|crowd|wait|waits|waiting|pile|pipeline|tickets|orders"
# (pattern, dynamics, behaviours, constraint tags)
STRUCTURAL_RULES = [
    # a rate compared with what a server or channel can handle: arrivals outrun service
    (r"\b(faster|quicker|more quickly|more often|more)\b[^.;]{0,50}\bthan\b[^.;]{0,40}\b(can|could|are able to|is able to)\b",
     ["accumulation", "saturation"], [], ["capacity_limit"]),
    # a waiting line or backlog that grows
    (r"\b(" + _WAIT + r")\b[^.;]{0,40}\b(" + _GROW + r"|pile|piles|stack|stacks|back up|backs up|wait|waits)\b",
     ["queueing", "accumulation"], [], []),
    # a condition switches something on or off, opens or closes it
    (r"\b(switch|switches|turn|turns|kick|kicks|cut|cuts|trip|trips)\s+(on|off|in|out)\b|"
     r"\b(opens?|closes?|lifts?|releases?|lets? \w+ out)\b[^.;]{0,60}\b(when|once|if|past|above|below|passes|exceeds|reaches)\b",
     ["threshold"], ["sense"], []),
    # comparison with a set value, or measuring and then acting: a regulating loop
    (r"\b(compares?|compared|compare)\b[^.;]{0,25}\b(set|target|desired|wanted|goal|reference)\b|"
     r"\bset (speed|point|temperature|level|value)\b|\bthe set\b", ["negative_feedback"], ["sense", "regulate"], []),
    (r"\b(measures?|monitors?|watch(es)?|reads?|counts?|checks?)\b[^.;]{0,50}\b(and|then|to|so)\b[^.;]{0,40}"
     r"\b(adds?|cuts?|opens?|closes?|raises?|lowers?|admits?|orders?|restricts?|lifts?)\b",
     ["negative_feedback"], ["sense", "regulate"], []),
    # an action taken when a level crosses a mark
    (r"\b(restrict|restricts|limits?|rations?|caps?)\b[^.;]{0,40}\b(when|once|until|below|above)\b|"
     r"\b(below|above)\b[^.;]{0,20}\b(mark|level|line)\b", ["threshold", "negative_feedback"], ["regulate"], []),
    # an effect that raises its own cause ('..., which adds more X, which causes more Y')
    (r"\bwhich\b[^.;]{0,50}\b(more|larger|bigger|higher|greater)\b[^.;]{0,50}\bwhich\b",
     ["positive_feedback"], ["amplify"], []),
    # outflow that grows with the stock settles at a level
    (r"\bthe (deeper|higher|fuller|bigger|larger|more)\b[^,;.]{0,40},\s*the (faster|more)\b[^.;]{0,40}"
     r"\b(drain|drains|leave|leaves|leak|leaks|seep|seeps|flow out|flows out|escape|escapes|empty|empties)\b",
     ["negative_feedback", "equilibrium"], ["regulate"], []),
    # one carrier passes something to others who do not have it yet: spread through contact
    (r"\b(tells?|passes?|spreads?|infects?|shares?|hands?|catch(es)?)\b[^.;]{0,40}"
     r"\b(others|neighbou?rs|friends|people|everyone|those|who (have|has) not|who are not|more)\b",
     ["cascade", "positive_feedback"], ["distribute"], []),
    # leakage through a barrier and reserves kept back
    (r"\b(leaks?|seeps?|flows?|drains?|escapes?)\b[^.;]{0,30}\b(through|across|out|away)\b", [], ["transport"], []),
    (r"\bin case\b|\bextra\b[^.;]{0,25}\b(kept|held|stored)\b|\bspare\b", [], ["buffer", "protect"], []),
    # protection language implies a safety bound
    (r"\b(protects?|guards?|saves?|shields?)\b", [], ["protect"], ["safety_bound"]),
    # an effect that grows as it moves through successive stages
    (r"\b(larger|bigger|greater|much larger|swings?)\b[^.;]{0,60}\b(larger|bigger|greater|much larger|swings?)\b",
     ["cascade"], ["amplify"], []),
    # self-multiplying growth
    (r"\b(doubles?|triples?|multiplies|grows? (fast|quickly|exponentially))\b", ["positive_feedback"], ["amplify"], []),
    # hysteresis / bistable switching with asymmetric return threshold
    (r"\bflips? between\b[^.;]{0,30}\bstates?\b|\bdoes not [^.;]{0,40}\buntil\b[^.;]{0,40}\b(below|above|past)\b",
     ["threshold"], [], []),
]
_COMPILED_RULES = [(re.compile(p), d, b, c) for p, d, b, c in STRUCTURAL_RULES]
# Two opposite actions under a condition ('switches on when ... and off once ...') close a loop around a set value.
_OPPOSITE_ACTIONS = (("on", "off"), ("open", "close"), ("opens", "closes"), ("add", "cut"), ("adds", "cuts"),
                     ("raise", "lower"), ("raises", "lowers"), ("lifts", "restricts"), ("lifts", "closes"))


def sparse_graph(graph: Graph) -> bool:
    """True when the graph carries little structure of its own: some node has no role or there are fewer edges than
    nodes. That is what perception builds from plain prose. An authored graph with roles and relations is the evidence
    for that problem, so the prose rules below only fill in for sparse graphs and do not override an authored one."""
    if not graph.nodes:
        return True
    return any(n.role is None for n in graph.nodes) or len(graph.edges) < len(graph.nodes)


def structural_rule_tags(text: str) -> Dict[str, List[str]]:
    """Dynamics, behaviour and constraint tags implied by general sentence shapes in everyday text."""
    t = " " + text.lower() + " "
    dyn, beh, con = set(), set(), set()
    for rx, d, b, c in _COMPILED_RULES:
        if rx.search(t):
            dyn.update(d)
            beh.update(b)
            con.update(c)
    if "threshold" in dyn and any(re.search(r"\b" + a + r"\b", t) and re.search(r"\b" + b + r"\b", t)
                                 for a, b in _OPPOSITE_ACTIONS):
        dyn.add("negative_feedback")
        beh.add("regulate")
    return {"dynamics": sorted(dyn), "behaviours": sorted(beh), "constraints": sorted(con)}


_FIN_BALANCE_RE = re.compile(r"\b(?:card|account|bank|cash|loan|credit|debt)\s+balance\b")


def tags_from_text(text: str, cues: Dict[str, List[str]]) -> List[str]:
    t = " " + text.lower() + " "
    t_no_fin = _FIN_BALANCE_RE.sub(" ", t)
    return sorted(k for k, words in cues.items()
                  if any(w in (t_no_fin if k == "equilibrium" and w == "balance" else t) for w in words))


def _problem_tags(text: str, cues: Dict[str, List[str]], everyday: Dict[str, List[str]]) -> List[str]:
    """Tags for problem text: the technical cue stems plus the everyday phrasing of the same tag."""
    return sorted(set(tags_from_text(text, cues)) | set(tags_from_text(text, everyday)))


@dataclass
class StructuralModel:
    id: str
    name: str
    domain: str
    graph: Graph
    text: str
    behaviours: List[str] = field(default_factory=list)
    dynamics: List[str] = field(default_factory=list)
    constraint_tags: List[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    role_counts: Dict[str, int] = field(default_factory=dict)
    flags: List[str] = field(default_factory=list)
    dynamics_declared: bool = False
    declared_dynamics: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "domain": self.domain, "graph": self.graph.to_dict(),
                "behaviours": self.behaviours, "dynamics": self.dynamics,
                "constraint_tags": self.constraint_tags, "metrics": self.metrics,
                "role_counts": self.role_counts, "flags": self.flags}


def derive_dynamics(graph: Graph, metrics: dict) -> List[str]:
    out = set()
    if metrics.get("negative_loops", 0):
        out.add("negative_feedback")
    if metrics.get("positive_loops", 0):
        out.add("positive_feedback")
    roles = {n.role for n in graph.nodes}
    if "buffer" in roles:
        out.add("accumulation")
    if metrics["motifs"].get("fan_out", 0) and metrics["motifs"].get("fan_in", 0) and "junction" in roles \
            and split_and_recombine(graph):
        out.add("load_sharing")
    return sorted(out)


LOAD_PATH_RELATIONS = ("flows_to", "transmits", "supports")


def split_and_recombine(graph: Graph) -> bool:
    """True when flow along load-carrying relations splits at a node and the branches meet again downstream, i.e.
    there are parallel paths. A plain fan-out (a junction feeding separate branches) is distribution, not load
    sharing: if one upstream element carries everything, losing it cuts off every branch."""
    succ: Dict[str, List[str]] = {}
    for e in graph.edges:
        if e.relation in LOAD_PATH_RELATIONS and e.source != e.target:
            succ.setdefault(e.source, []).append(e.target)

    def reach(start: str, avoid: str) -> set:
        seen, stack = {start}, [start]
        while stack:
            for nxt in succ.get(stack.pop(), []):
                if nxt != avoid and nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    for u, outs in succ.items():
        branches = [reach(v, u) for v in dict.fromkeys(outs)]
        for i in range(len(branches)):
            for j in range(i + 1, len(branches)):
                if branches[i] & branches[j]:
                    return True
    return False


def build_model(obj: Union[System, Problem], domain: str = "unknown") -> StructuralModel:
    """Build a structural model from a System (declared tags) or Problem (derived and cue tags)."""
    g = obj.graph
    m = graph_metrics(g)
    flags: List[str] = []
    roles: Dict[str, int] = {}
    for n in g.nodes:
        if n.role is None:
            flags.append(f"node {n.id} has no role")
        else:
            roles[n.role] = roles.get(n.role, 0) + 1
    if isinstance(obj, System):
        text = obj.text()
        declared = set(obj.dynamics)
        # Feedback tags are checkable on the graph: a claimed loop with no loop of that polarity is dropped and flagged.
        for tag, key in (("negative_feedback", "negative_loops"), ("positive_feedback", "positive_loops")):
            if tag in declared and m.get(key, 0) == 0:
                declared.discard(tag)
                flags.append(f"declared {tag} but graph has no such loop; tag ignored")
        dyn = sorted(declared | set(derive_dynamics(g, m)))
        cons = sorted({t for c in obj.constraints for t in c.tags})
        beh = sorted(obj.behaviours)
        return StructuralModel(obj.id, obj.name, obj.domain, g, text, beh, dyn, cons, m, roles, flags, True, sorted(declared))
    text = " ".join([obj.title, obj.statement, obj.goal] + [c.description for c in obj.constraints])
    dyn = set(derive_dynamics(g, m)) | set(_problem_tags(text, DYNAMICS_CUES, EVERYDAY_DYNAMICS_CUES))
    opposite = opposite_conditions(obj.statement)
    if opposite:
        dyn.add("negative_feedback")
    rules = structural_rule_tags(obj.title + ". " + obj.statement + " " + obj.goal) if sparse_graph(g) else \
        {"dynamics": [], "behaviours": [], "constraints": []}
    dyn = sorted(dyn | set(rules["dynamics"]))
    cons = sorted({t for c in obj.constraints for t in c.tags} | set(rules["constraints"]) |
                  set(tags_from_text(" ".join(c.description for c in obj.constraints), CONSTRAINT_CUES)))
    beh = sorted(set(_problem_tags(obj.statement + " " + obj.goal, BEHAVIOUR_CUES, EVERYDAY_BEHAVIOUR_CUES)) |
                 set(rules["behaviours"]))
    if opposite:
        beh = sorted(set(beh) | {"regulate"})
    return StructuralModel(obj.id, obj.title, domain, g, text, beh, dyn, cons, m, roles, flags, False)
