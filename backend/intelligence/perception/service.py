"""Deterministic rule and keyword perception of problem text and CSV.

This is NOT language understanding. It is a lexicon lookup plus verb-cue patterns. It separates
facts (stated), inferences (derived by rule, e.g. a role from a keyword), assumptions (defaults the
extractor had to make), unknowns and clarification questions, and records source spans.
Passive voice, coreference and implicit entities are not handled; see `limitations`.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import math
import contextvars
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..schemas import Problem, Graph, Node, Edge, Constraint, Variable, Provenance, ROLES
from .. import lexical

ROLE_LEXICON: Dict[str, List[str]] = {
    "source": ["supply", "source", "feed", "inflow", "inlet", "input", "supplier", "mains", "raw material", "sun", "fuel"],
    "producer": ["producer", "generator", "factory", "engine", "manufacturer", "farm", "plant growth"],
    "sink": ["sink", "outlet", "drain", "exit", "outflow", "discharge", "destination", "environment", "ground"],
    "consumer": ["consumer", "customer", "user", "demand", "client", "household", "patient"],
    "load": ["load", "roll force", "force", "weight", "stress", "payload"],
    "dissipater": ["friction", "damper", "drag", "wear", "heat loss", "resistor", "loss"],
    "buffer": ["buffer", "tank", "reservoir", "inventory", "stock", "queue", "battery", "storage", "cache",
               "capacitor", "backlog", "warehouse", "accumulator", "spring", "stockpile"],
    "conduit": ["pipe", "road", "channel", "line", "wire", "belt", "conveyor", "link", "corridor", "cable", "route",
                "track", "duct", "network"],
    "junction": ["junction", "node", "hub", "intersection", "manifold", "interchange"],
    "medium": ["strip", "sheet", "metal", "fluid", "water", "air", "temperature", "traffic", "material", "pressure",
               "product", "workpiece", "packet", "price", "energy", "heat", "wafer"],
    "regulator": ["valve", "regulator", "throttle", "limiter", "gate", "gap", "roll gap", "quota", "tariff"],
    "controller": ["controller", "thermostat", "governor", "scheduler", "algorithm", "manager", "planner", "operator",
                   "policy", "autopilot", "computer", "dispatcher"],
    "switch": ["switch", "relay", "breaker", "trigger"],
    "sensor": ["sensor", "gauge", "detector", "thermometer", "monitor", "meter", "camera", "probe", "scale"],
    "actuator": ["actuator", "motor", "heater", "pump", "cylinder", "screwdown", "fan", "compressor",
                 "cooler", "servo", "valve actuator"],
    "transformer": ["roller", "rolls", "roll", "mill", "rolling mill", "press", "converter", "reactor", "furnace",
                    "machine", "enzyme", "inverter", "turbine", "lathe", "oven"],
}
# Phase 15: general everyday and technical vocabulary, grouped by role. These are common nouns for machines, places,
# people who run a process, and things that flow, not phrases taken from any example set. A term already in
# ROLE_LEXICON keeps its original role.
ROLE_LEXICON_EXTRA: Dict[str, List[str]] = {
    "source": ["wellhead", "hydrant", "charger", "donor", "depositor", "saver", "investor"],
    "producer": ["solar panel", "dairy", "bakery", "orchard", "plantation", "brewery", "power plant"],
    "sink": ["sewer", "landfill", "wastebasket", "trash can", "skimmer"],
    "consumer": ["student", "commuter", "passenger", "rider", "viewer", "visitor", "diner", "resident", "citizen",
                 "borrower", "employee", "guest", "tenant", "camper", "caller", "runner", "toddler", "villager",
                 "spectator", "tourist", "appliance", "goat", "livestock"],
        "buffer": ["barrel", "vat", "bucket", "bowl", "rack", "freezer", "cellar", "vault",
               "trough", "inbox", "mailbox", "waiting room", "waiting area", "lobby", "concourse", "wallet",
               "woodpile", "bunker", "granary", "cart", "pantry", "fridge", "bin", "jar", "crate", "playlist"],
    "conduit": ["gutter", "downspout", "spout", "hose", "hallway", "aisle", "tunnel", "ramp", "stairs", "staircase",
                "escalator", "elevator", "lorry", "tram", "ferry", "courier", "aqueduct", "culvert", "spillway",
                "flume", "creek", "trench", "pathway", "sidewalk", "runway", "freeway", "alley", "walkway"],
    "junction": ["crossing", "crossroads", "gateway", "switchyard", "terminus"],
    "medium": ["nectar", "juice", "milk", "flour", "grain", "sugar", "oil", "vapor", "vapour",
               "oxygen", "email", "coolant", "sap", "rainwater", "sewage", "wastewater", "smoke",
               "dough", "clay", "honey", "wheat", "crop"],
    "regulator": ["levee", "lid", "gasket", "turnstile", "flap", "orifice", "nozzle", "spigot", "windbreak", "shutter",
                  "louver", "baffle", "traffic light", "stoplight", "speed bump", "tollgate"],
    "controller": ["administrator", "officer", "pilot", "captain", "director", "referee", "librarian", "barista",
                   "cashier", "ranger", "council", "control panel", "timer", "clock", "dial",
                   "knob", "processor", "cpu", "foreman", "caretaker", "mechanic", "teacher"],
    "switch": ["button", "lever", "fuse", "toggle", "latch", "ignition", "clutch"],
    "sensor": [ "float", "vane", "microphone", "indicator", "stethoscope", "speedometer", "tensiometer",
               "radar", "lookout", "inspector", "auditor"],
    "actuator": ["burner", "rotor", "blade", "injector", "piston", "harvester", "feeder",
                 "stirrer", "horn", "siren", "alarm", "crane", "hoist", "winch", "thruster", "volunteer", "pedal"],
    "transformer": ["blender", "toaster", "kettle", "cooker", "campfire", "fireplace", "compactor",
                    "sorter", "incinerator", "refinery", "smelter", "sieve", "separator", "shredder", "mixer", "dryer",
                    "dishwasher", "microwave", "distillery", "tannery", "sawmill"],
}

LEXICON: Dict[str, str] = {}
for _role, _terms in ROLE_LEXICON.items():
    for _t in _terms:
        LEXICON[_t] = _role
# Unfamiliar wording -> a lexicon term. Lookup is on the lowercased, singularised phrase. A synonym hit gives the
# entity the role of the lexicon term but keeps the user's own words as its label.
SYNONYMS: Dict[str, str] = {
    "boiler": "furnace", "kiln": "furnace", "heating element": "heater", "radiator": "cooler", "refrigerator": "cooler",
    "air conditioner": "cooler", "thermocouple": "thermometer", "thermistor": "thermometer", "radar": "detector",
    "lidar": "detector", "accelerometer": "sensor", "pipeline": "pipe", "hose": "pipe", "artery": "pipe",
    "vein": "pipe", "highway": "road", "street": "road", "motorway": "road", "power line": "wire",
    "river": "channel", "canal": "channel", "internet": "network", "vendor": "supplier",
    "shopper": "customer", "buyer": "customer", "subscriber": "customer", "patron": "customer", "cistern": "tank",
    "silo": "tank", "lake": "reservoir", "faucet": "valve",
    "microcontroller": "controller", "supervisor": "manager", "coordinator": "manager", "switchboard": "switch",
    "dynamo": "generator", "grinder": "mill", "crusher": "mill", "blower": "fan", "propeller": "turbine",
    "crossroad": "intersection", "roundabout": "intersection", "stockroom": "warehouse",
    "depot": "warehouse", "pantry": "warehouse", "sunlight": "sun", "gasoline": "fuel", "petrol": "fuel", "diesel": "fuel",
    "electricity": "energy", "liquid": "fluid", "goods": "product", "cargo": "product",
    "parcel": "product", "viscosity": "drag",
    "connection pool": "cache", "thread pool": "cache", "database": "cache",
    "load balancer": "regulator", "rate limiter": "regulator", "circuit breaker": "switch", "gateway": "junction",
}

# General everyday and organisational nouns grouped by the role such a thing usually plays in a flow, stock or control
# system. Each term resolves to the role of its anchor lexicon term and keeps the user's own words as the label. These are
# plain vocabulary lists chosen from general usage and the development sets, not strings taken from any evaluation text. Nouns that are also common verbs are left out, and
# an entry never overrides LEXICON, SYNONYMS or a relation verb cue.
_EVERYDAY_ROLES: Dict[str, Tuple[str, str]] = {
    "source": ("supplier", "income, salary, wage, earnings, donor, lender, depositor, saver, investor, rainfall, "
                           "snowfall, employer"),
    "consumer": ("consumer", "family, student, passenger, traveller, traveler, visitor, guest, citizen, resident, "
                             "borrower, shopper, reader, diner, commuter, tenant, pupil"),
    "producer": ("producer", "crop, hen, orchard, vineyard"),
    "controller": ("manager", "mayor, boss, teacher, referee, treasurer, beekeeper, barista, surgeon"),
    "sink": ("sink", "landfill, trash, spending, expense, expenses, outgoings"),
    "buffer": ("tank", "savings, debt, wallet, purse, jar, bucket, pond, bathtub, barn, hive, glacier, cupboard, fridge, "
                       "freezer, shelf, waiting room, archive"),
    "sensor": ("sensor", "dashboard, catalogue, catalog, logbook, odometer, speedometer, barometer, tracker, inspector, "
                         "auditor"),
    "transformer": ("machine", "bacteria, microbe, yeast, fungus, bakery, workshop, brewery, harvester"),
    "medium": ("material", "money, cash, food, milk, grain, fruit, pollen, message, ticket, invoice, transaction, "
                           "rumour, rumor, nutrient, runoff, meltwater, book, car, vehicle, container, medicine, dough, "
                           "flour, sugar, wheat, rice"),
    "switch": ("switch", "derailleur, alarm, toggle"),
    "load": ("load", "scraps, garbage, rubbish, pollutant, workload"),
    "dissipater": ("friction", "reinsurance"),
}
# Phase 15 vocabulary joins LEXICON, except a term that _EVERYDAY_ROLES already lists with the same role: that term stays
# an everyday term (weaker role_source "everyday"), as it was before the two vocabularies were merged.
_EVERYDAY_SAME_ROLE = {(_t.strip(), LEXICON.get(_anchor, _anchor)) for _anchor, _terms in _EVERYDAY_ROLES.values()
                       for _t in _terms.split(",")}
for _role, _terms in ROLE_LEXICON_EXTRA.items():
    for _t in _terms:
        if (_t, _role) not in _EVERYDAY_SAME_ROLE:
            LEXICON.setdefault(_t, _role)
# whole-word only: these short everyday words are not used as compound tails ('train' in 'strain')
EVERYDAY_TERMS: set = set()
for _role, (_anchor, _terms) in _EVERYDAY_ROLES.items():
    for _t in _terms.split(","):
        _t = _t.strip()
        if _t and _t not in LEXICON and _t not in SYNONYMS:
            SYNONYMS[_t] = _anchor
            EVERYDAY_TERMS.add(_t)

# cue stem -> (relation, reverse). reverse=True means object -> subject.
VERB_CUES: Dict[str, Tuple[str, bool]] = {
    "drive": ("transmits", False), "power": ("transmits", False), "transmit": ("transmits", False),
    "control": ("controls", False), "adjust": ("controls", False), "regulate": ("controls", False),
    "manage": ("controls", False), "set": ("controls", False), "command": ("controls", False),
    "measure": ("observed_by", True), "monitor": ("observed_by", True), "detect": ("observed_by", True),
    "sense": ("observed_by", True), "read": ("observed_by", True),
    "signal": ("signals", False), "report": ("signals", False), "inform": ("signals", False),
    "limit": ("constrains", False), "restrict": ("constrains", False), "constrain": ("constrains", False),
    "bound": ("constrains", False), "cap": ("constrains", False), "prevent": ("constrains", False),
    "reduce": ("inhibits", False), "lower": ("inhibits", False), "decrease": ("inhibits", False),
    "inhibit": ("inhibits", False), "suppress": ("inhibits", False), "block": ("inhibits", False), "slow": ("inhibits", False),
    "increase": ("activates", False), "raise": ("activates", False), "amplify": ("activates", False),
    "activate": ("activates", False), "trigger": ("activates", False), "boost": ("activates", False),
    "produce": ("produces", False), "generate": ("produces", False), "create": ("produces", False), "yield": ("produces", False),
    "consume": ("consumes", False), "use": ("consumes", False), "deplete": ("consumes", False),
    "feed": ("flows_to", False), "supply": ("flows_to", False), "deliver": ("flows_to", False), "carry": ("flows_to", False),
    "send": ("flows_to", False), "move": ("flows_to", False), "transport": ("flows_to", False), "flow": ("flows_to", False),
    "pass": ("flows_to", False), "push": ("flows_to", False), "route": ("flows_to", False),
    "store": ("stores_in", True), "hold": ("stores_in", True), "accumulate": ("stores_in", True),
    "dissipate": ("dissipates_to", False), "waste": ("dissipates_to", False),
    "compete": ("competes_with", False), "convert": ("converts", False), "transform": ("converts", False),
    "deform": ("converts", False), "squeeze": ("converts", False), "compress": ("converts", False),
    "support": ("supports", False), "couple": ("couples_to", False),
    "decide": ("controls", False), "assign": ("controls", False), "return": ("flows_to", False),
    "dispatch": ("flows_to", False), "take": ("flows_to", False), "go": ("flows_to", False),
    # everyday cause, spread and money verbs
    "cause": ("activates", False), "worsen": ("activates", False),
    "spread": ("flows_to", False), "tell": ("signals", False),
    "serve": ("flows_to", False), "earn": ("produces", False), "accrue": ("produces", False),
    "spend": ("consumes", False), "eat": ("consumes", False),
    "admit": ("controls", False), "refill": ("flows_to", False),
    "lengthen": ("activates", False), "escalate": ("activates", False),
    "overload": ("inhibits", False), "exhaust": ("inhibits", False), "starve": ("inhibits", False),
    "clog": ("inhibits", False),
    "throttle": ("constrains", False), "isolate": ("constrains", False),
    "assess": ("observed_by", True), "queue": ("flows_to", False),
}
# Additional general verbs used ONLY for relation extraction (passive, infinitive, active clause cues when outside
# noun phrases), never for noun-phrase boundary splitting, so adjectives/nouns like 'warm air', 'cooling jacket',
# 'openings' and 'the leak' stay intact.
CLAUSE_VERB_CUES: Dict[str, Tuple[str, bool]] = {
    "open": ("controls", False), "close": ("controls", False), "shut": ("controls", False),
    "release": ("flows_to", False), "vent": ("flows_to", False), "bleed": ("flows_to", False),
    "drain": ("flows_to", False), "leak": ("flows_to", False), "seep": ("flows_to", False),
    "cool": ("inhibits", False), "chill": ("inhibits", False), "warm": ("activates", False),
    "brake": ("inhibits", False), "damp": ("inhibits", False), "dampen": ("inhibits", False),
    "absorb": ("inhibits", False), "protect": ("supports", False), "guard": ("supports", False),
    "shield": ("supports", False), "retry": ("activates", False), "repeat": ("activates", False),
    "replenish": ("flows_to", False), "recharge": ("flows_to", False),
    "withdraw": ("flows_to", False), "deposit": ("flows_to", False),
    "split": ("flows_to", False), "divide": ("flows_to", False), "graze": ("consumes", False),
    "watch": ("observed_by", True),
}
ALL_VERB_CUES: Dict[str, Tuple[str, bool]] = {**VERB_CUES, **CLAUSE_VERB_CUES}
PHRASAL_VERB_CUES: Dict[Tuple[str, str], Tuple[str, bool]] = {
    ("lead", "to"): ("activates", False), ("leads", "to"): ("activates", False), ("led", "to"): ("activates", False),
    ("result", "in"): ("activates", False), ("results", "in"): ("activates", False), ("resulted", "in"): ("activates", False),
    ("slow", "down"): ("inhibits", False), ("slows", "down"): ("inhibits", False), ("slowed", "down"): ("inhibits", False),
    ("speed", "up"): ("activates", False), ("speeds", "up"): ("activates", False), ("sped", "up"): ("activates", False),
    ("turn", "on"): ("activates", False), ("turns", "on"): ("activates", False), ("turned", "on"): ("activates", False),
    ("switch", "on"): ("activates", False), ("switches", "on"): ("activates", False), ("switched", "on"): ("activates", False),
    ("turn", "off"): ("inhibits", False), ("turns", "off"): ("inhibits", False), ("turned", "off"): ("inhibits", False),
    ("switch", "off"): ("inhibits", False), ("switches", "off"): ("inhibits", False), ("switched", "off"): ("inhibits", False),
    ("shut", "down"): ("inhibits", False), ("shuts", "down"): ("inhibits", False),
    ("cut", "off"): ("inhibits", False), ("cuts", "off"): ("inhibits", False),
    ("let", "out"): ("flows_to", False), ("lets", "out"): ("flows_to", False),
    ("spill", "over"): ("flows_to", False), ("spills", "over"): ("flows_to", False),
    ("pass", "on"): ("flows_to", False), ("passes", "on"): ("flows_to", False),
    ("add", "to"): ("activates", False), ("adds", "to"): ("activates", False), ("added", "to"): ("activates", False),
    ("build", "up"): ("activates", False), ("builds", "up"): ("activates", False),
}
_PASSIVE_AUX = frozenset("is are was were be been being get gets got".split())
_PASSIVE_IRREGULAR: Dict[str, str] = {
    "fed": "feed", "led": "lead", "driven": "drive", "held": "hold", "kept": "keep",
    "built": "build", "sent": "send", "spent": "spend", "bound": "bound", "set": "set",
    "cut": "cut", "shut": "shut", "read": "read", "drawn": "draw", "broken": "break",
    "worn": "wear", "lost": "lose", "made": "make", "sold": "sell",
}
_OUTFLOW_PASSIVE_STEMS = frozenset("drain empty draw withdraw leak bleed vent".split())
_INF_TRIGGER_VERBS = frozenset("tell ask command signal cause force allow enable prompt trigger direct instruct lead".split())
_SING_PRONOUNS = frozenset("it itself this that".split())
_PLUR_PRONOUNS = frozenset("they them themselves".split())
_COREF_PRONOUNS = _SING_PRONOUNS | _PLUR_PRONOUNS
DETERMINERS = {"the", "a", "an", "each", "every", "this", "that", "its", "their", "our", "my"}
NP_STOP = {"is", "are", "was", "were", "be", "been", "must", "should", "can", "may", "will", "would", "not", "no", "to",
           "of", "in", "on", "at", "by", "for", "with", "from", "and", "or", "but", "so", "as", "than", "then", "that",
           "which", "when", "while", "where", "if", "goal", "number", "thing", "way", "hour", "time", "day", "problem",
           "amount", "rest", "one", "other", "all", "some", "many", "most", "more", "less", "each", "every", "same",
           "company", "people", "case", "part", "kind", "type", "lot", "end", "start", "aim", "objective",
           # time and unit nouns: a measure, never an element
           "second", "seconds", "minute", "minutes", "hours", "days", "week", "weeks", "month", "months", "year",
           "years", "decade", "morning", "evening", "today", "tomorrow", "percent", "degree", "degrees", "monday",
           "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
# Closed-class words (prepositions, pronouns, conjunctions, auxiliaries, quantifiers, number words, common adverbs) can
# never be part of an element's name, so they end a noun phrase. See intelligence/lexical.py.
NP_STOP = NP_STOP | set(lexical.FUNCTION_WORDS)
# Words that may open a noun phrase: determiners, quantifiers and number words ('each main', 'three towns').
NP_STARTERS = DETERMINERS | lexical.DETERMINERS | lexical.QUANTIFIERS | lexical.NUMBER_WORDS
# Tokens that may stand right before a modifier + lexicon head compound ('through branch mains', 'and gas turbine').
# 'to' is left out: without a determiner after it, the next word is usually an infinitive ('to heat water').
COMPOUND_LEFT = NP_STARTERS | (lexical.PREPOSITIONS - {"to"}) | {"and", "or"}
SINGULAR_STARTERS = frozenset("a an each every this that another one".split())
# Head nouns that name an event or state of the element before them ('a pump failure' is about the pump).
EVENT_HEADS = frozenset("failure fault outage breakdown malfunction shutdown stoppage rupture".split())
QUANTITIES = ["width", "thickness", "length", "force", "speed", "temperature", "pressure", "flow", "rate", "reduction",
              "capacity", "load", "demand", "cost", "time", "voltage", "current", "mass", "diameter", "height",
              "variation", "tolerance", "number", "budget", "power", "radius", "stock", "price", "throughput", "latency", "area"]
EXTRA_QUANTITIES = frozenset(("temp", "timeout", "delay", "gain", "ratio", "probability", "horizon", "step", "steps", "periods", "duration", "scale"))
VARIABLE_QUANTITIES = frozenset(QUANTITIES) | EXTRA_QUANTITIES
COMPOUND_QUANTITIES: Dict[str, str] = {
    "arrival rate": "arrival_rate", "service rate": "service_rate", "queue capacity": "queue_capacity",
    "retry probability": "retry_probability", "retry rate": "retry_probability", "timeout threshold": "timeout_threshold",
    "shed threshold": "shed_threshold", "added servers": "added_servers", "max p95 latency": "max_p95_latency",
    "initial temp": "initial_temp", "initial temperature": "initial_temp", "ambient temp": "ambient_temp",
    "ambient temperature": "ambient_temp", "target temp": "target_temp", "target temperature": "target_temp",
    "cooling rate": "cooling_rate", "added cooling rate": "added_cooling_rate", "sim duration": "sim_duration",
    "sim step": "sim_step", "max wait": "max_wait", "min final temp": "min_final_temp",
    "time constant": "time_constant", "second time constant": "second_time_constant", "dead time": "dead_time",
    "sample time": "sample_time", "plant gain": "plant_gain", "disturbance sd": "disturbance_sd",
    "disturbance time constant": "disturbance_time_constant", "measurement noise sd": "measurement_noise_sd",
    "disturbance measurement sd": "disturbance_measurement_sd", "error tolerance": "error_tolerance",
    "top marginal gain": "top_marginal_gain", "decay ratio": "decay_ratio", "saturation scale": "saturation_scale",
    "min utility": "min_utility", "num uses": "num_uses", "inflow mean": "inflow_mean", "inflow sd": "inflow_sd",
    "demand mean": "demand_mean", "demand sd": "demand_sd", "buffer capacity": "buffer_capacity",
    "added capacity": "added_capacity", "initial level": "initial_level", "holding cost": "holding_cost",
    "capacity cost": "capacity_cost", "shortage cost": "shortage_cost", "overflow cost": "overflow_cost",
}
UNIT_RE = (r"(?:req/s|req/min|USD/L/day|EUR/L/day|USD/L|EUR/L|L/day|degC/kW|kN/mm|m/s|1/min|1/s|"
           r"mm|cm|km|m|um|kg|g|kN|N|MPa|GPa|kPa|Pa|%|percent|ms|s|min|hours?|h|days?|degC|C|K|V|A|kW|MW|W|Hz|rpm|"
           r"units?|items?|vehicles?|requests?|servers?|workers?|connections?|uses?|channels?|points?|EUR|USD|dollars?|L)")
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(" + UNIT_RE + r")?(?![\w])")
GOAL_CUES = ("goal", "aim", "objective", "we want", "i want", "need to", "so that", "in order to", "achieve", "maximi", "minimi", "improve", "optimi")
HARD_CUES = ("must not", "cannot", "can not", "never", "shall not", "may not", "no more than", "at most", "at least",
             "not exceed", "not vary", "maximum", "minimum", "upper limit", "lower limit", "must stay", "must remain")
SOFT_CUES = ("should", "prefer", "ideally", "try to", "would like")
LE_WORDS = {"the", "a", "an", "is", "are", "of", "and", "to", "in", "with", "by", "for", "must", "should", "that"}
LIMITATIONS = ("Lexicon, synonym table, verb cue, passive-voice and heuristic pronoun-coreference based. For words outside "
               "the lexicon it also guesses a role from the head noun, hyphen and compound parts, word overlap with the seed "
               "knowledge base, and the linking verb; those roles are low-confidence inferences, can be wrong, and are marked "
               "in node attrs. Implicit entities, long-range coreference, complex subordination and non-English text are not "
               "handled reliably. Output needs human review.")


@dataclass
class PerceptionResult:
    problem: Problem
    facts: List[dict] = field(default_factory=list)
    inferences: List[dict] = field(default_factory=list)
    assumptions: List[dict] = field(default_factory=list)
    unknowns: List[str] = field(default_factory=list)
    clarification_questions: List[str] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)
    entity_decisions: List[dict] = field(default_factory=list)
    limitations: str = LIMITATIONS
    available: bool = True

    def to_dict(self) -> dict:
        return {"problem": self.problem.to_dict(), "facts": self.facts, "inferences": self.inferences,
                "assumptions": self.assumptions, "unknowns": self.unknowns,
                "clarification_questions": self.clarification_questions, "flags": self.flags,
                "entity_decisions": self.entity_decisions, "limitations": self.limitations, "available": self.available}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _norm(tok: str) -> str:
    t = tok.lower()
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith("es") and t[:-2] in LEXICON:
        return t[:-2]
    if t.endswith("s") and not t.endswith("ss") and len(t) > 3 and t[:-1] in LEXICON:
        return t[:-1]
    return t


def _singulars(tok: str) -> List[str]:
    """Lowercased token plus its plausible singular forms (simple suffix rules, no dictionary)."""
    t = tok.lower()
    if t.endswith("'s"):
        t = t[:-2]
    out = [t]
    if t.endswith("ies") and len(t) > 4:
        out.append(t[:-3] + "y")
    if t.endswith(("ches", "shes", "xes", "sses", "zes")) and len(t) > 4:
        out.append(t[:-2])
    if t.endswith("s") and not t.endswith("ss") and len(t) > 3:
        out.append(t[:-1])
    return out


def _lookup_role(tokens: List[Tuple[str, int, int]]) -> Optional[Tuple[str, str]]:
    """Normalised lexicon or synonym lookup for a token window. Returns (label, role) or None."""
    forms: List[List[str]] = [[""]]
    for t in tokens:
        forms.append([(p + " " + f).strip() for p in forms[-1] for f in _singulars(t[0])])
    for phrase in forms[-1]:
        if phrase in LEXICON:
            return phrase, LEXICON[phrase]
    for phrase in forms[-1]:
        if phrase in SYNONYMS:
            return phrase, LEXICON[SYNONYMS[phrase]]
    return None


def _verb_stem(tok: str, table: Optional[dict] = None) -> Optional[str]:
    """Stem of a relation verb cue (VERB_CUES, or `table` when given) inside an inflected form, else None."""
    t = tok.lower()
    table = VERB_CUES if table is None else table
    cands = [t]
    for suf in ("ing", "ed", "es", "s", "d"):
        if t.endswith(suf) and len(t) > len(suf) + 2:
            cands.append(t[: -len(suf)])
            if suf in ("ing", "ed", "es", "d"):
                cands.append(t[: -len(suf)] + "e")
    if t.endswith(("ies", "ied")) and len(t) > 4:
        cands.append(t[:-3] + "y")  # supplies, carried
    for c in cands:
        if c in table:
            return c
    return None


# ------------------------------------------------------------------ role resolution beyond the lexicon
# Each mechanism below is an INFERENCE with its own lower confidence and a recorded source; none is a stated fact.
ROLE_SOURCE_CONFIDENCE = {"lexicon": 0.7, "everyday": 0.5, "head_noun": 0.5, "morphology": 0.45, "knowledge_index": 0.35,
                          "context": 0.25, "modifier": 0.25, "ai_provider": 0.4, "learned": 0.6}
ROLE_SOURCE_TEXT = {
    "everyday": "an everyday noun whose usual role is listed in the everyday vocabulary; a verb frame overrides it",
    "head_noun": "the last word of the phrase matches a lexicon or synonym term",
    "morphology": "a hyphenated part or compound tail matches a lexicon or synonym term",
    "knowledge_index": "word overlap with role-labelled entities in the seed knowledge base",
    "context": "the verb that links it to other entities",
    "modifier": "the first word of the phrase is a lexicon term; the head noun is unknown, so the role is a weak guess",
    "learned": "a term confirmed by repeated user role corrections in the active learned config",
    "ai_provider": "classification by the configured AI provider (a hypothesis)",
}
INDEX_MIN_SCORE = 1.2
INDEX_MIN_MARGIN = 0.4
_INDEX_STOP = NP_STOP | DETERMINERS | LE_WORDS
_role_index_cache: Optional[Dict[str, Dict[str, int]]] = None

# verb cue stem -> (role of the subject, role of the object). Only unknown (None) entities receive these roles.
CONTEXT_ROLES: Dict[str, Tuple[Optional[str], Optional[str]]] = {
    "control": ("controller", None), "adjust": ("controller", None), "regulate": ("controller", None),
    "manage": ("controller", None), "command": ("controller", None), "decide": ("controller", None),
    "assign": ("controller", None),
    "measure": ("sensor", None), "monitor": ("sensor", None), "detect": ("sensor", None), "sense": ("sensor", None),
    "read": ("sensor", None),
    "drive": ("actuator", None), "power": ("actuator", None),
    "produce": ("producer", None), "generate": ("producer", None), "create": ("producer", None),
    "consume": ("consumer", None), "deplete": ("consumer", None),
    "store": ("buffer", None), "hold": ("buffer", None), "accumulate": ("buffer", None),
    "convert": ("transformer", None), "transform": ("transformer", None),
    "dissipate": ("dissipater", None),
    "limit": ("regulator", None), "restrict": ("regulator", None), "constrain": ("regulator", None),
    "carry": ("conduit", None), "deliver": ("conduit", None), "transport": ("conduit", None), "pass": ("conduit", None),
    "feed": ("source", None), "supply": ("source", None),
    # verb frames added in the role-quality pass. The object slot names what is moved, made or processed.
    "review": ("sensor", None), "inspect": ("sensor", None), "test": ("sensor", None), "scan": ("sensor", None),
    "watch": ("sensor", None), "count": ("sensor", None), "observe": ("sensor", None), "ping": ("sensor", None),
    "set": ("controller", None), "schedule": ("controller", None), "approve": ("controller", None),
    "lift": ("actuator", None), "spin": ("actuator", None), "turn": ("actuator", None), "pull": ("actuator", None),
    "filter": ("regulator", None), "reject": ("regulator", None), "screen": ("regulator", None),
    "buy": ("consumer", None), "purchase": ("consumer", None), "borrow": ("consumer", None),
    "lend": ("source", None), "donate": ("source", None), "submit": ("source", None),
    "grind": ("transformer", "medium"), "crush": ("transformer", "medium"), "mix": ("transformer", "medium"),
    "bake": ("transformer", "medium"), "cook": ("transformer", "medium"), "compile": ("transformer", "medium"),
    "assemble": ("transformer", "medium"), "refine": ("transformer", "medium"), "process": ("transformer", "medium"),
    "prepare": ("transformer", "medium"),
    "send": (None, "medium"), "receive": (None, "medium"), "ship": (None, "medium"), "forward": (None, "medium"),
    "lengthen": ("actuator", None), "overload": ("load", None), "exhaust": ("load", None),
    "assess": ("sensor", None), "throttle": ("regulator", None),
    "isolate": ("regulator", None), "queue": ("medium", None),
}
# verbs whose object is the thing moved or made ('carries pollen', 'produces milk'), added next to the subject roles
for _verb in ("produce", "generate", "create", "consume", "carry", "deliver", "transport", "supply", "hold"):
    CONTEXT_ROLES[_verb] = (CONTEXT_ROLES[_verb][0], "medium")
# role for a still-unknown element introduced by a motion preposition ('from the well', 'through the duct', 'to the port')
PREPOSITION_ROLES = {"origin": "source", "path": "conduit"}


def _stem_token(tok: str) -> str:
    t = tok.lower()
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith("s") and not t.endswith(("ss", "us", "is")) and len(t) > 3:
        return t[:-1]
    return t


def _lex_role(word: str, everyday: bool = True) -> Optional[str]:
    """Role of a single word from LEXICON or SYNONYMS. everyday=False skips EVERYDAY_TERMS (used for compound tails)."""
    for f in _singulars(word):
        if f in LEXICON:
            return LEXICON[f]
        if f in SYNONYMS and (everyday or f not in EVERYDAY_TERMS):
            return LEXICON[SYNONYMS[f]]
    return None


def _morphology_role(word: str) -> Optional[str]:
    """Hyphenated parts (last first), then the longest compound tail (4+ letters) found in the lexicon."""
    parts = [p for p in word.lower().split("-") if p]
    if len(parts) > 1:
        for part in reversed(parts):
            r = _lex_role(part, everyday=False)
            if r:
                return r
    w = parts[-1] if parts else word.lower()
    for k in range(1, len(w) - 3):
        tail = w[k:]
        r = _lex_role(tail, everyday=False) if len(tail) >= 4 else None
        if r:
            return r
    return None


def _role_index() -> Dict[str, Dict[str, int]]:
    """token -> role -> count, learned from role-labelled node labels in data/seed_knowledge. Empty if unreadable."""
    global _role_index_cache
    if _role_index_cache is not None:
        return _role_index_cache
    idx: Dict[str, Dict[str, int]] = {}
    try:
        import glob
        import json
        import os
        from knowledge_base.loader import data_dir
        for path in sorted(glob.glob(os.path.join(data_dir(), "seed_knowledge", "*.json"))):
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            for sysd in doc.get("systems", []):
                for n in sysd.get("graph", {}).get("nodes", []):
                    role = n.get("role")
                    if role is None or n.get("kind", "entity") != "entity":
                        continue
                    for tok in re.findall(r"[a-z]{3,}", str(n.get("label", "")).lower()):
                        if tok in _INDEX_STOP:
                            continue
                        c = idx.setdefault(_stem_token(tok), {})
                        c[role] = c.get(role, 0) + 1
    except (OSError, ValueError, ImportError):
        idx = {}
    _role_index_cache = idx
    return idx


def _index_role(words: List[str]) -> Optional[str]:
    idx = _role_index()
    scores: Dict[str, float] = {}
    for k, w in enumerate(words):
        counts = idx.get(_stem_token(w))
        if not counts:
            continue
        total = sum(counts.values())
        weight = 2.0 if k == len(words) - 1 else 1.0
        for role, c in counts.items():
            scores[role] = scores.get(role, 0.0) + weight * (c / total) * (total / (total + 1.0))
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top = ranked[0]
    runner = ranked[1][1] if len(ranked) > 1 else 0.0
    if top[1] >= INDEX_MIN_SCORE and top[1] - runner >= INDEX_MIN_MARGIN:
        return top[0]
    return None


# Learned lexicon overlay for the current perceive_text call (term -> role) and the config version that supplied it.
# A ContextVar is set and reset inside perceive_text, so nothing leaks between calls or threads.
_OVERLAY: contextvars.ContextVar[Optional[Dict[str, str]]] = contextvars.ContextVar("perception_overlay", default=None)
_OVERLAY_VERSION: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("perception_overlay_version", default=None)


def _same_term(a: List[str], b: List[str]) -> bool:
    """Word by word match where plural and singular forms of either side may meet ('flumoxes' = 'flumox')."""
    return len(a) == len(b) and all(set(_singulars(x)) & set(_singulars(y)) for x, y in zip(a, b))


def _overlay_role(words: List[str]) -> Optional[str]:
    overlay = _OVERLAY.get()
    if not overlay:
        return None
    terms = sorted(overlay.items())
    for term, role in terms:
        if _same_term(term.lower().split(), words):
            return role
    for term, role in terms:
        if _same_term(term.lower().split(), words[-1:]):
            return role
    return None


def resolve_unknown_role(words: List[str]) -> Optional[Tuple[str, str]]:
    """Role for a phrase the lexicon missed: learned overlay, head noun, then morphology, then the seed knowledge index.
    Returns (role, source) or None. None means nothing matched; the caller must leave the role unknown.
    The learned overlay never overrides a head word that the lexicon or synonyms already resolve."""
    words = [w.lower() for w in words if w]
    if not words:
        return None
    head = words[-1]
    if _lex_role(head) is None:
        r = _overlay_role(words)
        if r:
            return r, "learned"
    r = _lex_role(head)
    if r:
        return r, ("head_noun" if len(words) > 1 else "morphology")
    r = _morphology_role(head)
    if r:
        return r, "morphology"
    r = _index_role([w for part in words for w in part.split("-") if w])
    if r:
        return r, "knowledge_index"
    return None


def _apply_role(e: dict, role: str, source: str) -> None:
    e["role"], e["role_source"], e["conf"] = role, source, ROLE_SOURCE_CONFIDENCE[source]


def split_sentences(text: str) -> List[Tuple[str, int]]:
    """Split on . ; ! ? and newlines, but not on decimal points."""
    out = []
    for m in re.finditer(r"(?:[^.;!?\n]|(?<=\d)\.(?=\d))+", text):
        seg = m.group(0)
        stripped = seg.strip()
        if stripped:
            out.append((stripped, m.start() + (len(seg) - len(seg.lstrip()))))
    return out


def _entities_in(tokens: List[Tuple[str, int, int]]) -> List[dict]:
    """Longest-match lexicon lookup. tokens: (text, start, end)."""
    found, i = [], 0
    while i < len(tokens):
        hit = None
        for n in (3, 2, 1):
            if i + n > len(tokens):
                continue
            phrase = " ".join(_norm(t[0]) for t in tokens[i:i + n])
            if phrase in LEXICON:
                hit = (phrase, n, LEXICON[phrase])
                break
            alt = _lookup_role(tokens[i:i + n])
            if alt is not None:
                hit = (alt[0], n, alt[1])
                break
        if hit:
            phrase, n, role = hit
            found.append({"key": phrase, "role": role, "start_tok": i, "end_tok": i + n - 1,
                          "start": tokens[i][1], "end": tokens[i + n - 1][2]})
            if phrase in EVERYDAY_TERMS:
                _apply_role(found[-1], role, "everyday")
            i += n
        else:
            i += 1
    _extend_compounds(tokens, found)
    return _add_unknown_nouns(tokens, found)


def _tokenize(sent: str, base: int) -> List[tuple]:
    """(word, start, end, punct_before) tuples; punct_before is True when punctuation separates the word from the
    previous one ('water, heat'), so no noun phrase is built across it."""
    out, prev = [], 0
    for m in re.finditer(r"[A-Za-z][A-Za-z\-']*", sent):
        out.append((m.group(0), base + m.start(), base + m.end(), bool(sent[prev:m.start()].strip())))
        prev = m.end()
    return out


def _joined(tokens, j) -> bool:
    """Token j directly continues token j-1 (no punctuation between them)."""
    return 0 < j < len(tokens) and not (len(tokens[j]) > 3 and tokens[j][3])


def _plural_looking(w: str) -> bool:
    """Ends in a plural or third-person -s ('pumps', 'rises'); 'gas', 'glass', 'bus', 'axis' do not count."""
    w = w.lower()
    return w.endswith("s") and not w.endswith(("ss", "us", "is", "as", "ys")) and len(w) > 3


def _participle(w: str) -> bool:
    """-ed form ('rated', 'filtered'). A participle can modify a noun but is never an element's head noun.
    Words ending in -eed, -bed or -shed ('feed', 'seabed', 'shed') are not treated as participles."""
    w = w.lower()
    return w.endswith("ed") and len(w) > 4 and not w.endswith(("eed", "bed", "shed"))


def _verb_like(w: str) -> bool:
    """A relation verb cue, or a frequent verb from lexical.COMMON_VERBS in base, -s, -ed or -ing form."""
    if _verb_stem(w) is not None:
        return True
    t = w.lower()
    forms = {t, t[:-3] + "y" if t.endswith(("ies", "ied")) else t, t[:-1] if t.endswith("s") else t, t[:-2] if t.endswith("es") else t, t[:-1] if t.endswith("d") else t,
             t[:-2] if t.endswith("ed") else t, t[:-3] if t.endswith("ing") else t, t[:-3] + "e" if t.endswith("ing") else t}
    return bool(forms & lexical.COMMON_VERBS) or t in lexical.IRREGULAR_VERB_FORMS


def _modifier_word(tokens, j, taken) -> bool:
    """A word that can stand before a head noun: a plain word, or an -ing / -ed form used as a modifier
    ('cooling jacket', 'drinking water', 'stirred reactor')."""
    if _plain_word(tokens, j, taken):
        return True
    if j < 0 or j >= len(tokens) or j in taken:
        return False
    w = tokens[j][0].lower()
    return (w.endswith("ing") or _participle(w)) and len(w) > 5 and w not in NP_STOP and _verb_stem(w) is None


def _lexicon_modifier(tokens, j, found, head) -> bool:
    """Token j is a single-word lexicon element directly before the lexicon head `head` ('battery' in 'the battery
    inverter'). Noun-noun compounds in English are head-final, so it is a modifier of the head."""
    w = tokens[j][0].lower()
    if _verb_stem(w) is not None or _plural_looking(w) or w in NP_STOP:
        return False
    return any(x is not head and x["start_tok"] == j and x["end_tok"] == j and x["role"] is not None for x in found)


_COMPARATIVES_BEFORE_THAN = frozenset("faster slower quicker earlier sooner longer shorter".split())
_CLAUSE_SPLIT_WORDS = frozenset("because since although though whereas while when whenever if unless until than which once".split())
_QUEUE_VERB_PREPS = frozenset("behind at in up before on for".split())


def _plain_word(tokens, j, taken) -> bool:
    if j < 0 or j >= len(tokens) or j in taken:
        return False
    w = tokens[j][0].lower()
    if w in _COMPARATIVES_BEFORE_THAN and j + 1 < len(tokens) and tokens[j + 1][0].lower() == "than":
        return False
    return not (w in NP_STOP or w in DETERMINERS or w in QUANTITIES or _verb_stem(w) is not None or w in LEXICON
                or w.endswith(("ing", "ly", "ed")) or _plural_looking(w) or len(w) < 3)


def _extend_compounds(tokens, found) -> None:
    """'the load shedder': a lexicon word after a determiner followed by a plain word is a compound whose HEAD is the
    last word. It is merged only when the head resolves to a role; otherwise the old single-word entity is kept."""
    taken = set()
    for e in found:
        taken.update(range(e["start_tok"], e["end_tok"] + 1))
    # right to left, so in 'the melt pressure gauge' the head 'gauge' takes 'pressure' as a modifier first
    for e in sorted(found, key=lambda x: -x["start_tok"]):
        if e not in found:
            continue
        # modifiers before a lexicon head ('the coolant circulation pump'): the head decides the role. The entity keeps
        # the head's key so later mentions of 'the pump' are the same node; the span covers the whole phrase.
        k = e["start_tok"]
        mods = 0
        while mods < 3 and k - 1 - mods >= 0 and _joined(tokens, k - mods) and (
                _modifier_word(tokens, k - 1 - mods, taken) or _lexicon_modifier(tokens, k - 1 - mods, found, e)):
            mods += 1
        while mods and not (k - mods == 0 or tokens[k - mods - 1][0].lower() in COMPOUND_LEFT):
            mods -= 1
        head = tokens[e["end_tok"]][0].lower()
        # a plural-looking head is usually a verb here ('the lamp discharges'), unless the lexicon term itself ends in -s
        is_verb = _verb_stem(head) is not None or (_plural_looking(head) and head not in LEXICON and head not in SYNONYMS)
        if mods and e["role"] is not None and not is_verb:
            e["start_tok"], e["start"] = k - mods, tokens[k - mods][1]
            e["absorbed"] = True
            taken.update(range(k - mods, k))
            # a lexicon word used as a modifier ('the battery inverter', 'the gas turbine') is part of this element
            for x in list(found):
                if x is not e and x["start_tok"] >= k - mods and x["end_tok"] < k:
                    found.remove(x)
    for e in list(found):
        if e not in found or e["role"] is None or e["start_tok"] != e["end_tok"] or e.get("absorbed"):
            continue
        i, j = e["start_tok"], e["end_tok"] + 1
        if not (i == 0 or tokens[i - 1][0].lower() in COMPOUND_LEFT) or not _plain_word(tokens, j, taken) \
                or not _joined(tokens, j):
            continue
        last = tokens[e["end_tok"]][0].lower()
        if _plural_looking(last) and last not in LEXICON and last not in SYNONYMS:
            continue  # 'users upload': a plural noun is the head, the next word is the verb
        if j + 1 < len(tokens) and _plain_word(tokens, j + 1, taken) and _joined(tokens, j + 1):
            continue  # three plain-looking words in a row: too uncertain to call a compound
        if _verb_like(tokens[j][0]):
            continue
        if j + 1 < len(tokens) and (tokens[j][0].lower(), tokens[j + 1][0].lower()) in PHRASAL_VERB_CUES:
            continue
        words = [tokens[k][0] for k in range(i, j + 1)]
        res = resolve_unknown_role(words)
        e.update(key=" ".join(_norm(w) for w in words), end_tok=j, end=tokens[j][2], absorbed=False, compound=True)
        if res is not None:
            _apply_role(e, res[0], res[1])
        else:
            # 'the source vertex', 'the gate scanner': the head is unknown and English compounds take their role from
            # the head, so the modifier's role is not passed on. On the role-labelled development set that guess was
            # right for 1 of 6 compounds. The element is kept with an unknown role and the user is asked.
            e.update(role=None, role_source=None)
        taken.add(j)


def _add_unknown_nouns(tokens, found):
    """Fallback for vocabulary outside the lexicon: a determiner, quantifier or number word followed by up to three
    plain words becomes an entity with UNKNOWN role (role None, low confidence). The user is asked to confirm its role.

    Two kinds of candidate are marked for the canonicalisation step instead of becoming elements directly:
    - 'drop': a lone participle ('its rated capacity' gives 'rated'), which is a modifier, not a head noun;
    - 'qmod': a phrase directly followed by a quantity word ('the zone temperature', 'an acceptable cost'). It names
      what the quantity belongs to or describes it, and is kept only if it is the same element as another mention."""
    taken = set()
    for e in found:
        taken.update(range(e["start_tok"], e["end_tok"] + 1))
    i = 0
    while i < len(tokens):
        if tokens[i][0].lower() in NP_STARTERS and i not in taken:
            j, words = i + 1, []
            while j < len(tokens) and j not in taken and tokens[j][0].lower() in NP_STARTERS:
                j += 1  # 'all the', 'the three', 'every other'
            while j < len(tokens) and len(words) < 3:
                w = tokens[j][0].lower()
                if not _joined(tokens, j):
                    break
                if not words and _verb_stem(w) is not None and j + 1 < len(tokens) and _plain_word(tokens, j + 1, taken) \
                        and _joined(tokens, j + 1) and not _plural_looking(w) and not w.endswith(("ed", "ing")):
                    words.append(j)  # 'the control room': right after a determiner a verb form is a noun modifier
                    j += 1
                    continue
                if j in taken or w in NP_STOP or w in DETERMINERS or w in QUANTITIES or _verb_stem(w) is not None \
                        or w.endswith("ly") or (w in _COMPARATIVES_BEFORE_THAN and j + 1 < len(tokens) and tokens[j + 1][0].lower() == "than"):
                    break
                if w.endswith("ing") and not (j + 1 < len(tokens) and _plain_word(tokens, j + 1, taken)):
                    break  # an -ing form is kept only as a modifier of a following noun ('the cooling jacket')
                if words and _verb_like(w):
                    break  # 'the treasury wants', 'the deer browse': a frequent verb ends the phrase
                if words and _plural_looking(w) and j + 1 < len(tokens) and _plain_word(tokens, j + 1, taken) \
                        and len(words) >= 1:
                    break  # 'the plant wants higher': a mid-phrase -s form after a noun is the verb
                words.append(j)
                j += 1
                if len(words) == 1 and _plural_looking(w) and w not in LEXICON and j < len(tokens) \
                        and _plain_word(tokens, j, taken):
                    break  # 'the jobs wait', 'the willows recover': a plural first noun is the head
            starter = tokens[i][0].lower()
            if len(words) == 1 and starter in SINGULAR_STARTERS and _plural_looking(tokens[words[0]][0]) \
                    and tokens[words[0]][0].lower() not in LEXICON:
                w0 = tokens[words[0]][0]
                found.append({"key": w0.lower(), "role": None, "start_tok": words[0], "end_tok": words[0],
                              "start": tokens[words[0]][1], "end": tokens[words[0]][2], "fallback": True,
                              "drop": (f"'{w0}' after the singular '{starter}' is a verb form, not a noun", "verb_use")})
                taken.update(words)
                i = max(j, i + 1)
                continue
            # a trailing plural-looking word after a modifier is usually a verb ('the dough rises'), unless a verb or
            # auxiliary follows it, in which case it is the head noun ('the treatment works supplies')
            # a trailing -s word after a modifier may be the verb ('the dough rises', 'the lamp discharges it'): it is
            # dropped when it is a known verb or an object follows it; otherwise it is the plural head ('the extra
            # gates when', 'the treatment works supplies')
            if len(words) >= 2 and _plural_looking(tokens[words[-1]][0]):
                last = tokens[words[-1]][0].lower()
                nxt = tokens[j][0].lower() if j < len(tokens) else ""
                finite_next = nxt and ((_verb_stem(nxt) is not None and _plural_looking(nxt)) or nxt in lexical.AUXILIARIES)
                object_next = nxt in NP_STARTERS or nxt in lexical.PRONOUNS or j in taken  # an element follows
                adverb_next = nxt in lexical.ADVERBS or nxt.endswith("ly")
                two_plurals = _plural_looking(tokens[words[-2]][0])  # 'the fields washes': the second -s is the verb
                if not finite_next and (_verb_like(last) or object_next or adverb_next or two_plurals):
                    words.pop()
                    j = words[-1] + 1
            if words:
                label = " ".join(_norm(tokens[k][0]) for k in words)
                ent = {"key": label, "role": None, "start_tok": words[0], "end_tok": words[-1],
                       "start": tokens[words[0]][1], "end": tokens[words[-1]][2], "fallback": True}
                nxt = tokens[j][0].lower() if j < len(tokens) else ""
                if _participle(tokens[words[-1]][0]) and len(words) == 1:
                    ent["drop"] = (f"'{tokens[words[-1]][0]}' is a participle (a modifier) with no head noun after it",
                                   "participle")
                elif len(words) == 1 and tokens[words[0]][0].lower() in lexical.COMPARATIVE_ADJECTIVES:
                    ent["drop"] = (f"'{tokens[words[0]][0]}' is a comparative adjective with no head noun after it",
                                   "comparative_only")
                elif nxt in QUANTITIES:
                    ent["qmod"] = nxt
                if "drop" not in ent:
                    res = resolve_unknown_role([tokens[k][0] for k in words])
                    if res is not None:
                        _apply_role(ent, res[0], res[1])
                found.append(ent)
                taken.update(words)
            i = max(j, i + 1)
        else:
            i += 1
    _add_bare_plurals(tokens, found)
    found.sort(key=lambda e: e["start_tok"])
    return found


def _add_bare_plurals(tokens, found) -> None:
    """Plural nouns without a determiner ('Producers publish events', 'Wolves hunt deer'). A plural-looking word that
    opens the sentence before a verb, or directly follows a relation verb ('publish events'), is an element. The
    plural form is required: a bare singular is too often an adjective, a mass noun or a verb."""
    taken = set()
    for e in found:
        taken.update(range(e["start_tok"], e["end_tok"] + 1))
    for j, t in enumerate(tokens):
        w = t[0].lower()
        if j in taken or not _plural_looking(w) or w in NP_STOP or w in QUANTITIES or w.endswith(("ing", "ly", "ed")) \
                or _verb_stem(w) is not None or _verb_like(w) or _participle(w):
            continue
        after_because = j > 0 and tokens[j - 1][0].lower() in ("because", "since")
        opens = (j == 0 and j + 1 < len(tokens) and _joined(tokens, j + 1) and (
            _verb_like(tokens[j + 1][0]) or _verb_stem(tokens[j + 1][0], CONTEXT_ROLES) is not None)) or (
            after_because and j + 1 < len(tokens) and _joined(tokens, j + 1) and _verb_stem(tokens[j + 1][0]) is not None
        )
        after_verb = j > 0 and (j - 1) not in taken and not tokens[j - 1][0].lower().endswith("ing") and (_verb_stem(tokens[j - 1][0]) is not None
                                or _verb_stem(tokens[j - 1][0], CONTEXT_ROLES) is not None) and _joined(tokens, j) \
            and (j + 1 >= len(tokens) or not _plain_word(tokens, j + 1, taken) or not _joined(tokens, j + 1))
        if not (opens or after_verb):
            continue
        ent = {"key": _norm(w), "role": None, "start_tok": j, "end_tok": j, "start": t[1], "end": t[2], "fallback": True}
        res = resolve_unknown_role([tokens[j][0]])
        if res is not None:
            _apply_role(ent, res[0], res[1])
        found.append(ent)
        taken.add(j)


# ------------------------------------------------------------------ canonicalisation across the whole text
def _lemma(w: str) -> str:
    """Singular form used only for identity (never shown): 'mains' -> 'main', 'works' -> 'work', 'gas' stays."""
    t = w.lower()
    if t.endswith("'s"):
        t = t[:-2]
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith(("ches", "shes", "xes", "sses", "zes")) and len(t) > 4:
        return t[:-2]
    if _plural_looking(t):
        return t[:-1]
    return t


def _mention_role(words: List[str]) -> Tuple[Optional[str], Optional[str]]:
    """(role, source) for a phrase: whole-phrase lexicon or synonym hit first, then resolve_unknown_role."""
    hit = _lookup_role([(w, 0, 0) for w in words])
    if hit is not None:
        return hit[1], ("everyday" if hit[0] in EVERYDAY_TERMS else "lexicon")
    res = resolve_unknown_role(words)
    return (res[0], res[1]) if res else (None, None)


def _canonicalize(mentions: List[dict], text: str) -> Tuple[Dict[int, dict], List[dict]]:
    """Decide, for every candidate mention in the text, which element it is or why it is not one.

    mentions: dicts with words (surface tokens), offsets (per-token (start, end)), key, role, role_source, start, end
    and optional 'drop' / 'qmod' marks from the chunker. Returns (groups, decisions): groups maps a group number to
    {key, label, span, role, role_source, aliases, mentions}; each mention gets 'gid' (None when dropped).
    decisions lists every dropped or merged candidate with its rule and a reason.

    Rules, in order:
    1. event head: 'a trunk main failure' is about the trunk main; the head word is cut and the rest is the mention.
    2. participle: a lone -ed modifier is dropped.
    3. variants: mentions whose words have the same singular forms are one element ('main' / 'mains').
    4. quantity modifier: a phrase followed by a quantity word is kept only as another mention of an existing element.
    5. head noun: a mention whose words are the tail of exactly one longer element is that element ('the works' in
       a text that names 'the treatment works'). If two or more longer elements share the tail ('trunk main', 'branch
       main'), the short mention is generic and is dropped rather than made a separate element.
    """
    decisions: List[dict] = []

    def record(m, action, rule, reason, into=None):
        decisions.append({"candidate": text[m["start"]:m["end"]], "span": [m["start"], m["end"]], "action": action,
                          "rule": rule, "into": into, "reason": reason})

    for m in mentions:
        m["gid"] = None
        if m.get("absorbed"):
            # 'the coolant circulation pump': the element is named by the whole phrase, its role comes from the head
            m["key"] = " ".join(_norm(w) for w in m["words"])
        if m.get("drop"):
            record(m, "dropped", m["drop"][1], m["drop"][0])
            m["dead"] = True
            continue
        if len(m["words"]) > 1 and _lemma(m["words"][-1]) in EVENT_HEADS:
            before = text[m["start"]:m["end"]]
            m["words"], m["offsets"] = m["words"][:-1], m["offsets"][:-1]
            m["end"] = m["offsets"][-1][1]
            m["key"] = " ".join(_norm(w) for w in m["words"])
            m["role"], m["role_source"] = _mention_role(m["words"])
            m["event_note"] = (f"'{before}' names an event ('{before.split()[-1]}') of '{m['key']}'; "
                               f"the element is '{m['key']}'")
        m["lemma"] = tuple(_lemma(w) for w in m["words"])

    groups: Dict[tuple, dict] = {}
    for m in mentions:
        if m.get("dead") or m.get("qmod"):
            continue
        g = groups.setdefault(m["lemma"], {"lemma": m["lemma"], "mentions": [], "alive": True})
        g["mentions"].append(m)

    # 4. quantity modifiers
    for m in mentions:
        if m.get("dead") or not m.get("qmod"):
            continue
        target = groups.get(m["lemma"])
        if target is None:
            longer = [g for g in groups.values() if len(g["lemma"]) > len(m["lemma"]) and g["lemma"][-len(m["lemma"]):] == m["lemma"]]
            target = longer[0] if len(longer) == 1 else None
        if target is None:
            record(m, "dropped", "quantity_modifier",
                   f"'{text[m['start']:m['end']]}' only describes the quantity '{m['qmod']}' that follows it and is not "
                   "named as an element anywhere else in the text")
            m["dead"] = True
        else:
            target["mentions"].append(m)
            m["merge_note"] = ("quantity_modifier", f"modifies the quantity '{m['qmod']}' here; same element as "
                                                    f"'{' '.join(target['lemma'])}'")

    # 5. head-noun mentions, longest groups first so nested names collapse into the longest one
    for g in sorted(groups.values(), key=lambda g: (-len(g["lemma"]), g["mentions"][0]["start"])):
        n = len(g["lemma"])
        longer = [h for h in groups.values() if h["alive"] and h is not g and len(h["lemma"]) > n and h["lemma"][-n:] == g["lemma"]]
        if not longer:
            continue
        if len(longer) == 1:
            h = longer[0]
            for m in g["mentions"]:
                m.setdefault("merge_note", ("head_noun", f"shortened mention of '{' '.join(h['lemma'])}', the only "
                                                         f"element in the text whose name ends in '{' '.join(g['lemma'])}'"))
            h["mentions"].extend(g["mentions"])
            g["alive"] = False
        else:
            names = sorted({" ".join(h["lemma"]) for h in longer})
            for m in g["mentions"]:
                record(m, "dropped", "generic_mention",
                       f"'{text[m['start']:m['end']]}' could refer to any of {', '.join(repr(x) for x in names)}; it is "
                       "not made a separate element")
                m["dead"] = True
            g["alive"] = False

    out: Dict[int, dict] = {}
    alive = sorted((g for g in groups.values() if g["alive"]), key=lambda g: min(m["start"] for m in g["mentions"]))
    for gid, g in enumerate(alive):
        ms = sorted(g["mentions"], key=lambda m: m["start"])
        own = [m for m in ms if m["lemma"] == g["lemma"]] or ms
        rep = max(own, key=lambda m: (len(m["words"]), -m["start"]))
        roled = [m for m in ms if m.get("role")]
        best = max(roled, key=lambda m: (ROLE_SOURCE_CONFIDENCE.get(m.get("role_source") or "lexicon", 0.7), -m["start"])) if roled else None
        label = rep["key"]
        aliases = []
        for m in ms:
            m["gid"] = gid
            surface = text[m["start"]:m["end"]]
            if m.get("event_note"):
                record(m, "merged", "event_head", m["event_note"], into=label)
            if m["lemma"] != g["lemma"] or m.get("merge_note"):
                rule, why = m.get("merge_note") or ("variant", f"same word forms as '{label}' (singular and plural)")
                record(m, "merged", rule, f"'{surface}': {why}", into=label)
            elif m["key"] != label and m["lemma"] == g["lemma"] and surface.lower() != text[rep["start"]:rep["end"]].lower():
                record(m, "merged", "variant", f"'{surface}' is a singular or plural form of '{label}'", into=label)
            if surface.lower() not in {a.lower() for a in aliases} and surface.lower() != text[rep["start"]:rep["end"]].lower():
                aliases.append(surface)
        out[gid] = {"key": label, "span": text[rep["start"]:rep["end"]], "start": rep["start"], "end": rep["end"],
                    "role": best["role"] if best else None,
                    "role_source": (best.get("role_source") or "lexicon") if best else None,
                    "role_note": best.get("role_note") if best else None, "aliases": aliases}
    decisions.sort(key=lambda d: d["span"][0])
    return out, decisions


PATH_PREPOSITIONS = {"from": "origin", "through": "path", "via": "path", "along": "path", "across": "path",
                     "to": "goal", "into": "goal", "onto": "goal", "towards": "goal", "toward": "goal"}


def _path_role(toks, e) -> Optional[str]:
    """origin / path / goal when the element's phrase is introduced by a motion preposition ('from the works',
    'through the trunk main', 'to a junction', 'out of the zone'); None otherwise."""
    k = e["start_tok"] - 1
    while k >= 0 and toks[k][0].lower() in NP_STARTERS:
        k -= 1
    if k < 0:
        return None
    w = toks[k][0].lower()
    if w == "of" and k > 0 and toks[k - 1][0].lower() == "out":
        return "origin"
    return PATH_PREPOSITIONS.get(w)


def _path_edges(g, toks, ents, ci, seg_end, sent) -> bool:
    """Movement along a stated path: 'water flows from the works through the trunk main to a junction' gives
    works -> trunk main -> junction (flows_to). The moving thing (the subject) is not an edge end. 'The works supplies
    water to the towns' gives works -> towns as well as the usual subject -> object edge. Returns True when an edge was
    added this way, so the caller skips its subject -> first object rule for this cue."""
    roles = [(e, _path_role(toks, e)) for e in ents if e["start_tok"] < seg_end]
    origin = [e for e, r in roles if r == "origin"]
    path = [e for e, r in roles if r == "path" and e["start_tok"] > ci]
    goals = [e for e, r in roles if r == "goal" and e["start_tok"] > ci]
    chain = origin[:1] + path
    if not chain:
        subj = [e for e in ents if e["end_tok"] < ci]
        direct = [e for e in ents if e["start_tok"] > ci and _path_role(toks, e) is None]
        if not (subj and goals and direct):
            return False
        # 'X supplies Y to Z': X -> Y (what is supplied) and X -> Z (who receives it)
        pairs = [(subj[-1], direct[0])] + [(subj[-1], z) for z in goals]
    else:
        if len(chain) + len(goals[:1]) < 2:
            return False
        pairs = list(zip(chain, chain[1:])) + [(chain[-1], z) for z in goals]
    added = False
    for a_e, b_e in pairs:
        a, b = a_e["nid"], b_e["nid"]
        if a == b or any(x.source == a and x.target == b and x.relation == "flows_to" for x in g.edges):
            continue
        g.add_edge(a, b, "flows_to", 1.0, Provenance.USER, span=sent, confidence=0.6)
        added = True
    return added


# Change-of-level verbs. 'X grows with Y' or 'X fills from Y' says Y flows into X; 'X shrinks with Y' or 'X drains
# through Y' says X flows out to Y. Only a following preposition in the matching set makes the frame.
INFLOW_VERBS = frozenset("grow grew grown rise rose risen increase fill swell gain refill climb".split())
OUTFLOW_VERBS = frozenset("shrink shrank shrunk fall fell fallen drop drain empty leak decrease leave left sink "
                          "escape".split())
INFLOW_PREPS = frozenset("with from by".split())
OUTFLOW_PREPS = frozenset("with through into to by via".split())
_CONJ_SUBJECT = frozenset("and but or then".split())


def _change_verb(w: str) -> Optional[str]:
    """'in' for an inflow verb form, 'out' for an outflow verb form, else None."""
    t = w.lower()
    forms = {t}
    for suf in ("ing", "ed", "es", "s", "d"):
        if t.endswith(suf) and len(t) > len(suf) + 2:
            forms.add(t[: -len(suf)])
    if t.endswith("ing") and len(t) > 5 and t[-4] == t[-5]:
        forms.add(t[:-4])  # 'dropping'
    if t.endswith("ed") and len(t) > 4 and t[-3] == t[-4]:
        forms.add(t[:-3])  # 'dropped'
    if forms & INFLOW_VERBS:
        return "in"
    if forms & OUTFLOW_VERBS:
        return "out"
    return None


def _change_edges(g, toks, ents, sent, skip: Optional[set] = None) -> bool:
    """Stock and flow from change-of-level verbs: 'savings grow with income and shrink with spending' gives
    income -> savings and savings -> spending (flows_to). A verb right after 'and' / 'but' reuses the subject of the
    previous change verb in the sentence. Returns True when an edge was added."""
    added, last_subj = False, None
    skip = skip or set()
    for i, t in enumerate(toks):
        if i in skip:
            continue
        kind = _change_verb(t[0])
        if kind is None or i + 1 >= len(toks):
            continue
        k = i + 1
        if toks[k][0].lower() in lexical.ADVERBS or toks[k][0].lower().endswith("ly"):
            k += 1  # 'fills slowly from'
        if k >= len(toks) or toks[k][0].lower() not in (INFLOW_PREPS if kind == "in" else OUTFLOW_PREPS):
            continue
        other = next((e for e in ents if e["start_tok"] > k), None)
        if other is None or other["start_tok"] - k > 3:
            continue
        before = [e for e in ents if e["end_tok"] < i]
        prev = toks[i - 1][0].lower() if i > 0 else ""
        subj = last_subj if prev in _CONJ_SUBJECT and last_subj is not None else (before[-1] if before else None)
        if subj is None or subj["nid"] == other["nid"]:
            continue
        last_subj = subj
        a, b = (other["nid"], subj["nid"]) if kind == "in" else (subj["nid"], other["nid"])
        if not any(x.source == a and x.target == b and x.relation == "flows_to" for x in g.edges):
            g.add_edge(a, b, "flows_to", 1.0, Provenance.USER, span=sent, confidence=0.5)
            added = True
    return added


def _bare_object(toks, e) -> bool:
    """The element's phrase is not introduced by a preposition (skipping determiners and quantifiers)."""
    k = e["start_tok"] - 1
    while k >= 0 and toks[k][0].lower() in NP_STARTERS:
        k -= 1
    return k < 0 or toks[k][0].lower() not in lexical.PREPOSITIONS


def _context_roles(toks, ents, sent) -> None:
    """Give still-unknown entities a role from the verb that links them (subject of 'controls' -> controller).
    Weakest evidence, recorded with source 'context'; only entities whose role is None are touched, except that an
    everyday noun defaulted to medium (a thing that is moved) takes the subject role of an agent verb ('the car
    measures its speed' makes the car a sensor)."""
    for i, t in enumerate(toks):
        stem = _verb_stem(t[0], CONTEXT_ROLES)
        if stem is None:
            continue
        subj = [e for e in ents if e["end_tok"] < i]
        obj = [e for e in ents if e["start_tok"] > i]
        if not subj or not obj:
            continue
        # the object slot needs a direct object: an element after a preposition ('to the kitchen') is not one
        direct = obj[0] if _bare_object(toks, obj[0]) else None
        for slot, (e, role) in enumerate(((subj[-1], CONTEXT_ROLES[stem][0]), (direct, CONTEXT_ROLES[stem][1]))):
            if e is None:
                continue
            if slot == 0 and i > 0 and toks[i - 1][0].lower() in _PASSIVE_AUX and t[0].lower().endswith(("ed", "en")):
                continue  # passive voice: 'milk is turned away' makes milk a patient, not an actuator
            moved_agent = slot == 0 and e.get("role_source") == "everyday" and e["role"] == "medium"
            if role is not None and (e["role"] is None or moved_agent):
                _apply_role(e, role, "context")
                e["role_note"] = f"verb '{t[0]}'"
    # passive frame: 'the level is monitored by the foreman', 'the reservoir is fed by a river and drained by households'
    for i, t in enumerate(toks):
        if t[0].lower() != "by" or i == 0:
            continue
        verb = toks[i - 1][0].lower()
        stem = _passive_stem(verb, CONTEXT_ROLES)
        agent = next((e for e in ents if e["start_tok"] > i and _path_role(toks, e) is None), None)
        if stem is None or agent is None or agent["start_tok"] - i > 3 \
                or CONTEXT_ROLES[stem][0] is None or agent["role"] is not None:
            continue
        _apply_role(agent, CONTEXT_ROLES[stem][0], "context")
        agent["role_note"] = f"passive verb '{toks[i - 1][0]}'"
    for e in ents:
        pr = PREPOSITION_ROLES.get(_path_role(toks, e) or "")
        if e["role"] is None and pr is not None:
            _apply_role(e, pr, "context")
            e["role_note"] = "motion preposition"


def _passive_stem(tok: str, table: Optional[dict] = None) -> Optional[str]:
    """Verb stem for a past participle (regular -ed/-en/-t or irregular) in `table` (default ALL_VERB_CUES)."""
    t = tok.lower()
    table = ALL_VERB_CUES if table is None else table
    irr = _PASSIVE_IRREGULAR.get(t)
    if irr is not None and irr in table:
        return irr
    if t.endswith(("ed", "en")) or (t.endswith("t") and t in _PASSIVE_IRREGULAR):
        return _verb_stem(t, table)
    return None


def _is_plural_entity(e: dict) -> bool:
    words = e.get("words") or []
    return bool(words) and _plural_looking(words[-1])


def _resolve_pronoun(word: str, history: List[Tuple[str, str, bool]], exclude: set) -> Optional[Tuple[str, str]]:
    """Heuristic antecedent lookup from recent entities (most recent first), matching number when possible."""
    w = word.lower()
    if w not in _COREF_PRONOUNS or not history:
        return None
    want_plur = w in _PLUR_PRONOUNS
    for nid, label, is_plur in reversed(history):
        if nid not in exclude and is_plur == want_plur:
            return nid, label
    for nid, label, _ in reversed(history):
        if nid not in exclude:
            return nid, label
    return None


def _record_edge(g, a: str, b: str, rel: str, sent: str, conf: float = 0.6, flags: Optional[List[str]] = None) -> bool:
    if a == b or any(e.source == a and e.target == b and e.relation == rel for e in g.edges):
        return False
    g.add_edge(a, b, rel, 1.0, Provenance.USER, span=sent, confidence=conf, flags=list(flags or []))
    return True


def _passive_edges(g, toks, ents, splits, sent, res: PerceptionResult) -> Tuple[bool, set]:
    """Passive voice edges: 'X is fed by Y and drained by Z' -> Y flows_to X, X flows_to Z.
    Returns (added_any, consumed_token_indices) so the active cue loop skips passive verbs."""
    added = False
    consumed: set = set()
    inside = {k for e in ents if e["start_tok"] < e["end_tok"] for k in range(e["start_tok"], e["end_tok"] + 1)}
    last_patient = None
    last_aux_clause = None
    for i, t in enumerate(toks):
        w = t[0].lower()
        if w != "by" or i == 0 or i in inside:
            continue
        vi = i - 1
        while vi >= 0 and (toks[vi][0].lower() in lexical.ADVERBS or toks[vi][0].lower().endswith("ly")):
            vi -= 1
        if vi < 0 or vi in inside:
            continue
        verb_tok = toks[vi][0].lower()
        stem = _passive_stem(verb_tok, ALL_VERB_CUES)
        if stem is None:
            continue
        c_start = max([0] + [sp for sp in splits if sp <= vi])
        c_end = min([len(toks)] + [sp for sp in splits if sp > i])
        # Check for passive auxiliary before this participle, or coordinated 'and <pp> by' sharing the previous auxiliary.
        aux_i = vi - 1
        while aux_i >= c_start and (toks[aux_i][0].lower() in lexical.ADVERBS or toks[aux_i][0].lower().endswith("ly")):
            aux_i -= 1
        has_aux = aux_i >= c_start and toks[aux_i][0].lower() in _PASSIVE_AUX
        coordinated = (not has_aux and vi > 0 and toks[vi - 1][0].lower() in ("and", "or")
                       and last_patient is not None and last_aux_clause == c_start)
        if not (has_aux or coordinated):
            continue
        if has_aux:
            subj_cands = [e for e in ents if c_start <= e["end_tok"] < aux_i]
            patient = subj_cands[-1] if subj_cands else None
            last_patient, last_aux_clause = patient, c_start
        else:
            patient = last_patient
        agent = next((e for e in ents if i < e["start_tok"] < c_end and e["start_tok"] - i <= 4), None)
        if patient is None or agent is None or patient["nid"] == agent["nid"]:
            continue
        consumed.add(vi)
        if stem in _OUTFLOW_PASSIVE_STEMS:
            a, b, rel = patient["nid"], agent["nid"], "flows_to"
        else:
            rel, rev = ALL_VERB_CUES[stem]
            a, b = (patient["nid"], agent["nid"]) if rev else (agent["nid"], patient["nid"])
        if _record_edge(g, a, b, rel, sent, conf=0.6, flags=["passive_voice"]):
            added = True
    return added, consumed


def _phrasal_edges(g, toks, ents, splits, consumed, sent, prior_history, res: PerceptionResult) -> Tuple[bool, set]:
    """Two-word phrasal/causal verbs: 'lead to', 'result in', 'slow down', 'turn on/off', 'let out', 'spill over'."""
    added = False
    used: set = set()
    inside = {k for e in ents if e["start_tok"] < e["end_tok"] for k in range(e["start_tok"], e["end_tok"] + 1)}
    for i in range(len(toks) - 1):
        if i in consumed or i in inside or (i + 1) in inside:
            continue
        hit = PHRASAL_VERB_CUES.get((toks[i][0].lower(), toks[i + 1][0].lower()))
        if hit is None:
            continue
        c_start = max([0] + [sp for sp in splits if sp <= i])
        c_end = min([len(toks)] + [sp for sp in splits if sp > i + 1])
        history = prior_history + [(e["nid"], e["key"], _is_plural_entity(e)) for e in ents if e["end_tok"] < i]
        subj_cands = [e for e in ents if c_start <= e["end_tok"] < i]
        subj_pron = None
        if not subj_cands and c_start < len(toks) and toks[c_start][0].lower() == "which":
            subj_cands = [e for e in ents if e["end_tok"] < c_start][-1:]
        elif not subj_cands:
            for k in range(c_start, i):
                if toks[k][0].lower() in _COREF_PRONOUNS:
                    subj_pron = toks[k][0].lower()
                    break
        obj_cands = [e for e in ents if i + 1 < e["start_tok"] < c_end]
        obj_pron = None
        if not obj_cands:
            for k in range(i + 2, min(c_end, i + 4)):
                if toks[k][0].lower() in _COREF_PRONOUNS:
                    obj_pron = toks[k][0].lower()
                    break
        if not (subj_cands or subj_pron) or not (obj_cands or obj_pron):
            continue
        rel, rev = hit
        flags: List[str] = ["phrasal_verb"]
        conf = 0.6
        if subj_cands:
            a, a_label = subj_cands[-1]["nid"], subj_cands[-1]["key"]
        else:
            ex = {obj_cands[0]["nid"]} if obj_cands else set()
            r = _resolve_pronoun(subj_pron, history, ex)
            if r is None:
                continue
            a, a_label = r
            flags.append("coreference")
            conf = 0.4
            res.inferences.append({"statement": f"Resolved '{subj_pron}' to '{a_label}' in: {sent}",
                                   "provenance": "computation", "confidence": conf, "source": "coreference"})
        if obj_cands:
            b, b_label = obj_cands[0]["nid"], obj_cands[0]["key"]
        else:
            r = _resolve_pronoun(obj_pron, history, {a})
            if r is None:
                continue
            b, b_label = r
            flags.append("coreference")
            conf = 0.4
            res.inferences.append({"statement": f"Resolved '{obj_pron}' to '{b_label}' in: {sent}",
                                   "provenance": "computation", "confidence": conf, "source": "coreference"})
        if rev:
            a, b = b, a
        if _record_edge(g, a, b, rel, sent, conf=conf, flags=flags):
            added = True
        used.update((i, i + 1))
    return added, used


def _infinitive_edges(g, toks, ents, splits, consumed, sent, prior_history, res: PerceptionResult) -> Tuple[bool, set]:
    """Infinitive complements: 'probe tells controller to open the valve ... and to close it'."""
    added = False
    used: set = set()
    inside = {k for e in ents if e["start_tok"] < e["end_tok"] for k in range(e["start_tok"], e["end_tok"] + 1)}
    last_actor = None
    last_obj: Optional[Tuple[str, str]] = None
    for i, t in enumerate(toks):
        if i in consumed or i in inside or t[0].lower() != "to" or i + 1 >= len(toks):
            continue
        vi = i + 1
        if vi in inside:
            continue
        stem = _verb_stem(toks[vi][0], ALL_VERB_CUES)
        if stem is None:
            continue
        c_end = min([len(toks)] + [sp for sp in splits if sp > vi])
        # Actor is the object of a preceding trigger verb ('tells a controller to open'), or reused across 'and to close'.
        actor = None
        if i >= 2 and toks[i - 1][0].lower() in ("and", "or") and last_actor is not None:
            actor = last_actor
        else:
            # Find the closest preceding entity before 'to', and check there is a trigger verb before that entity.
            before = [e for e in ents if e["end_tok"] < i and i - e["end_tok"] <= 3]
            if before:
                cand = before[-1]
                has_trigger = any(_verb_stem(toks[k][0], {v: True for v in _INF_TRIGGER_VERBS}) is not None
                                  for k in range(max(0, cand["start_tok"] - 4), cand["start_tok"]))
                if has_trigger:
                    actor = cand
        if actor is None:
            continue
        last_actor = actor
        history = prior_history + [(e["nid"], e["key"], _is_plural_entity(e)) for e in ents if e["end_tok"] < vi]
        obj_cands = [e for e in ents if vi < e["start_tok"] < c_end]
        target_nid, flags, conf = None, ["infinitive_complement"], 0.55
        if obj_cands and obj_cands[0]["start_tok"] - vi <= 4:
            target_nid = obj_cands[0]["nid"]
            last_obj = (target_nid, obj_cands[0]["key"])
        elif vi + 1 < c_end and toks[vi + 1][0].lower() in _COREF_PRONOUNS:
            pron = toks[vi + 1][0].lower()
            if i >= 2 and toks[i - 1][0].lower() in ("and", "or") and last_obj is not None and last_obj[0] != actor["nid"]:
                r = last_obj
            else:
                r = _resolve_pronoun(pron, history, {actor["nid"]})
            if r is not None:
                target_nid = r[0]
                flags.append("coreference")
                conf = 0.4
                res.inferences.append({"statement": f"Resolved '{pron}' to '{r[1]}' in: {sent}",
                                       "provenance": "computation", "confidence": conf, "source": "coreference"})
        if target_nid is None:
            continue
        rel, rev = ALL_VERB_CUES[stem]
        a, b = (target_nid, actor["nid"]) if rev else (actor["nid"], target_nid)
        if _record_edge(g, a, b, rel, sent, conf=conf, flags=flags):
            added = True
        used.add(vi)
    return added, used


def _is_english(text: str) -> bool:
    toks = re.findall(r"[a-zA-Z]+", text.lower())
    if len(toks) < 4:
        return True
    ratio = sum(1 for t in toks if t in LE_WORDS) / len(toks)
    non_ascii = sum(1 for ch in text if ord(ch) > 127) / max(len(text), 1)
    return ratio >= 0.08 and non_ascii < 0.2


def _num(s: str) -> float:
    return float(s)


def _quantities(sentence: str, base: int) -> List[dict]:
    out = []
    low = sentence.lower()
    for m in NUM_RE.finditer(sentence):
        unit = m.group(2)
        before = re.findall(r"[a-z0-9]+", low[:m.start()])[-6:]
        after = re.findall(r"[a-z]+", low[m.end():])[:2]
        name = None
        for k in (3, 2):
            if len(before) >= k:
                cand = " ".join(before[-k:])
                if cand in COMPOUND_QUANTITIES:
                    name = COMPOUND_QUANTITIES[cand]
                    break
        if name is None and unit in ("servers", "workers", "connections"):
            name = "servers"
        elif name is None and unit in ("uses", "channels"):
            name = "num_uses"
        if name is None and len(after) >= 1 and after[0] in VARIABLE_QUANTITIES:
            name = after[0]
        if name is None:
            name = next((w for w in reversed(before) if w in VARIABLE_QUANTITIES), None)
        if name is None:
            name = next((w for w in after if w in VARIABLE_QUANTITIES), None)
        if name is None and unit is None and after and after[0] not in NP_STOP and after[0] not in LE_WORDS:
            unit, name = after[0], "count"  # bare number followed by a counted noun, for example '20 bikes'
        if name is None and unit is None:
            continue
        out.append({"name": name, "value": _num(m.group(1)), "unit": unit, "span": [base + m.start(), base + m.end()],
                    "sentence": sentence})
    return out


def perceive_text(text: str, title: str = "", overlay: Optional[Dict[str, str]] = None,
                  overlay_version: Optional[str] = None) -> PerceptionResult:
    """Perceive free text. overlay (term -> role, from a learned config) is optional; None keeps the built-in behaviour."""
    tok = _OVERLAY.set(dict(overlay) if overlay else None)
    tok_v = _OVERLAY_VERSION.set(overlay_version)
    try:
        return _perceive_text(text, title)
    finally:
        _OVERLAY.reset(tok)
        _OVERLAY_VERSION.reset(tok_v)


def _perceive_text(text: str, title: str = "") -> PerceptionResult:
    pid = _slug(title) or "problem"
    problem = Problem(id=pid, title=title or "Untitled problem", statement=text)
    res = PerceptionResult(problem)
    if not text or not text.strip():
        res.unknowns.append("input is empty")
        res.clarification_questions.append("Please describe the problem, its parts and what you want to achieve.")
        res.flags.append("empty_input")
        return res
    if not _is_english(text):
        res.flags.append("low_confidence_non_english")
    g = problem.graph
    nodes: Dict[str, Node] = {}
    constraints: List[Constraint] = []
    goal: List[str] = []
    var_seen: Dict[str, Variable] = {}
    # pass 1: candidate mentions per sentence
    sentences = []
    mentions: List[dict] = []
    for sent, base in split_sentences(text):
        toks = _tokenize(sent, base)
        ents = _entities_in(toks)
        real = [x for x in ents if not x.get("drop")]
        # a lexicon noun that is also a verb cue between two entities is a verb ("feeds", "supplies", "requests queue behind")
        # and 'switches on/off' is a phrasal verb, not a noun entity.
        keep = []
        for e in ents:
            single = e["start_tok"] == e["end_tok"]
            w0 = toks[e["start_tok"]][0].lower()
            nxt = toks[e["end_tok"] + 1][0].lower() if e["end_tok"] + 1 < len(toks) else ""
            object_after = any(x["start_tok"] > e["end_tok"] for x in real) or nxt in NP_STARTERS or nxt in lexical.PRONOUNS
            prev_w = toks[e["start_tok"] - 1][0].lower() if e["start_tok"] > 0 else ""
            bare_queue_verb = (w0 == "queue" and prev_w not in NP_STARTERS and nxt in _QUEUE_VERB_PREPS)
            phrasal_switch = (w0 in ("switch", "switches") and prev_w not in NP_STARTERS and nxt in ("on", "off")
                              and (w0 == "switches" or any(x["end_tok"] < e["start_tok"] for x in real)))
            if single and phrasal_switch:
                res.entity_decisions.append({"candidate": text[e["start"]:e["end"]], "span": [e["start"], e["end"]],
                                             "action": "dropped", "rule": "verb_use", "into": None,
                                             "reason": f"'{toks[e['start_tok']][0]} {nxt}' is used as a phrasal verb"})
                continue
            if single and e["role"] is not None and _verb_stem(toks[e["start_tok"]][0]) is not None and any(x["end_tok"] < e["start_tok"] for x in real) \
                    and object_after and (w0.endswith(("s", "ed")) or bare_queue_verb):
                res.entity_decisions.append({"candidate": text[e["start"]:e["end"]], "span": [e["start"], e["end"]],
                                             "action": "dropped", "rule": "verb_use", "into": None,
                                             "reason": f"'{toks[e['start_tok']][0]}' is used as a verb between two elements"})
                continue
            e["words"] = [toks[k][0] for k in range(e["start_tok"], e["end_tok"] + 1)]
            e["offsets"] = [(toks[k][1], toks[k][2]) for k in range(e["start_tok"], e["end_tok"] + 1)]
            keep.append(e)
        mentions.extend(keep)
        sentences.append((sent, base, toks, keep))
    # Link bare single-word mentions of entities already found elsewhere in the same document (zero new nodes).
    # e.g. 'accrues interest, which raises the balance, which accrues more interest' links the first 'interest'.
    known_single: Dict[str, dict] = {}
    for m in mentions:
        if len(m["words"]) == 1 and not m.get("drop") and not m.get("qmod"):
            lem = _lemma(m["words"][0])
            if len(lem) >= 4 and lem not in NP_STOP and lem not in lexical.FUNCTION_WORDS \
                    and _verb_stem(lem, ALL_VERB_CUES) is None and lem not in lexical.COMMON_VERBS \
                    and lem not in lexical.COMPARATIVE_ADJECTIVES:
                known_single.setdefault(lem, m)
    if known_single:
        for sent, base, toks, keep in sentences:
            taken = {k for e in keep for k in range(e["start_tok"], e["end_tok"] + 1)}
            added_here = False
            for j, t in enumerate(toks):
                if j in taken or t[0].lower() in NP_STOP or t[0].lower() in lexical.FUNCTION_WORDS:
                    continue
                if t[0].lower().endswith(("ing", "ed", "ly")):
                    continue
                lem = _lemma(t[0])
                proto = known_single.get(lem)
                if proto is None:
                    continue
                # Avoid picking up a noun modifier directly before another entity token.
                if j + 1 in taken and _joined(toks, j + 1):
                    continue
                ent = {"key": proto["key"], "role": proto.get("role"), "start_tok": j, "end_tok": j,
                       "start": t[1], "end": t[2], "words": [t[0]], "offsets": [(t[1], t[2])], "fallback": True}
                if proto.get("role_source"):
                    ent["role_source"] = proto["role_source"]
                keep.append(ent)
                mentions.append(ent)
                taken.add(j)
                added_here = True
            if added_here:
                keep.sort(key=lambda e: e["start_tok"])
    groups, decisions = _canonicalize(mentions, text)
    res.entity_decisions.extend(decisions)
    res.entity_decisions.sort(key=lambda d: d["span"][0])
    gid_node: Dict[int, str] = {}
    used_ids = set()
    for gid, grp in groups.items():
        nid = _slug(grp["key"]) or f"element_{gid + 1}"
        base_id, k = nid, 2
        while nid in used_ids:
            nid, k = f"{base_id}_{k}", k + 1
        used_ids.add(nid)
        gid_node[gid] = nid
    # pass 2: roles from linking verbs for elements still without one (all sentences first, so the role does not
    # depend on which sentence mentions the element first)
    live_by_sentence = []
    for sent, base, toks, ents in sentences:
        ents = [e for e in ents if e.get("gid") is not None]
        for e in ents:
            e["nid"] = gid_node[e["gid"]]
            if groups[e["gid"]]["role"] is not None:
                e["role"] = groups[e["gid"]]["role"]
                e["role_source"] = groups[e["gid"]]["role_source"]
        _context_roles(toks, ents, sent)
        for e in ents:
            grp = groups[e["gid"]]
            weak = grp["role_source"] == "everyday" and e.get("role_source") == "context"
            if (grp["role"] is None or weak) and e["role"] is not None:
                grp.update(role=e["role"], role_source=e.get("role_source", "context"), role_note=e.get("role_note"))
        live_by_sentence.append((sent, base, toks, ents))
    # pass 3: elements, relations, constraints and quantities per sentence
    history: List[Tuple[str, str, bool]] = []
    for sent, base, toks, ents in live_by_sentence:
        for e in ents:
            nid = e["nid"]
            if nid not in nodes:
                grp = groups[e["gid"]]
                key, role = grp["key"], grp["role"]
                known = role is not None
                src = grp.get("role_source") or "lexicon" if known else None
                attrs = {"role_source": src} if src and src != "lexicon" else {}
                if grp["aliases"]:
                    attrs["aliases"] = list(grp["aliases"])
                nodes[nid] = Node(nid, key, "entity", role, attrs, Provenance.USER, span=grp["span"],
                                  confidence=ROLE_SOURCE_CONFIDENCE.get(src, 0.7) if known else 0.3)
                res.facts.append({"statement": f"'{key}' is mentioned", "span": [grp["start"], grp["end"]], "provenance": "user"})
                if known and src == "lexicon":
                    res.inferences.append({"statement": f"Role of '{key}' inferred as {role} from keyword lexicon",
                                           "provenance": "computation", "confidence": 0.7})
                elif known:
                    note = f" ({grp['role_note']})" if grp.get("role_note") else ""
                    if src == "learned":
                        note += f" (learned config version {_OVERLAY_VERSION.get() or 'unversioned'})"
                    res.inferences.append({"statement": f"Role of '{key}' inferred as {role}: {ROLE_SOURCE_TEXT[src]}{note}. "
                                                        "This is a guess, not a stated fact.",
                                           "provenance": "computation", "confidence": ROLE_SOURCE_CONFIDENCE[src],
                                           "source": src, "span": [grp["start"], grp["end"]]})
                    res.clarification_questions.append(f"Is '{key}' really a {role} (role guessed by {src.replace('_', ' ')})?")
                else:
                    res.unknowns.append(f"role of '{key}' is unknown (word not in lexicon)")
                    res.clarification_questions.append(f"What function does '{key}' serve (supply, storage, control, sensing, load, ...)?")
        # relation cues (clause-scoped so verbs never jump across 'because', 'when', 'while', etc.)
        cues = []
        inside = {k for e in ents if e["start_tok"] < e["end_tok"] for k in range(e["start_tok"], e["end_tok"] + 1)}
        # Include single-token entities that are NOT nouns inside phrases only when not matching an entity itself.
        ent_tokens = {k for e in ents for k in range(e["start_tok"], e["end_tok"] + 1)}
        linking_adj_prev = _PASSIVE_AUX | frozenset("become becomes became stay stays remain remains feel feels very too quite so".split())
        for i, t in enumerate(toks):
            stem = _verb_stem(t[0], ALL_VERB_CUES)
            if stem is None or i in inside:
                continue
            prev_w = toks[i - 1][0].lower() if i > 0 else ""
            if prev_w in DETERMINERS and i + 1 in ent_tokens:
                continue  # 'the set temperature', 'a control loop' are noun modifiers, not verbs
            if stem not in VERB_CUES:
                if i in ent_tokens:
                    continue
                if prev_w in linking_adj_prev:
                    continue  # 'gets warm', 'is open', 'stays closed' are predicate adjectives
                if stem == "warm" and not t[0].lower().endswith(("s", "ed")):
                    continue  # bare 'warm' before a noun ('lets warm air in') is an adjective
                if i == 0 and t[0].lower().endswith("ing"):
                    continue  # sentence-initial gerund ('Opening the door lets...')
            cues.append((i, stem))
        splits = [k for k, t in enumerate(toks) if t[0].lower() in _CLAUSE_SPLIT_WORDS]
        for k, t in enumerate(toks):
            if k > 0 and t[3] and any(ci < k for ci, _ in cues) and any(ci >= k for ci, _ in cues):
                splits.append(k)
        splits = sorted(set(splits))
        p_added, consumed = _passive_edges(g, toks, ents, splits, sent, res)
        used_cue = p_added or _change_edges(g, toks, ents, sent, skip=consumed)
        ph_added, ph_used = _phrasal_edges(g, toks, ents, splits, consumed, sent, history, res)
        used_cue = used_cue or ph_added
        consumed.update(ph_used)
        inf_added, inf_used = _infinitive_edges(g, toks, ents, splits, consumed, sent, history, res)
        used_cue = used_cue or inf_added
        consumed.update(inf_used)
        for n_cue, (ci, stem) in enumerate(cues):
            if ci in consumed:
                continue
            c_start = max([0] + [sp for sp in splits if sp <= ci])
            c_end = min([len(toks)] + [sp for sp in splits if sp > ci])
            seg_end = min(c_end, cues[n_cue + 1][0]) if n_cue + 1 < len(cues) else c_end
            if ALL_VERB_CUES[stem] == ("flows_to", False) and _path_edges(g, toks, ents, ci, seg_end, sent):
                used_cue = True
                continue
            # Build antecedent list up to this cue (previous sentences + entities earlier in this sentence).
            hist_now = history + [(e["nid"], nodes[e["nid"]].label, _is_plural_entity(e)) for e in ents if e["end_tok"] < ci]
            subj = [e for e in ents if c_start <= e["end_tok"] < ci]
            subj_coref = None
            if not subj and c_start < len(toks) and toks[c_start][0].lower() == "which":
                subj = [e for e in ents if e["end_tok"] < c_start][-1:]
            elif not subj:
                for k in range(c_start, ci):
                    wk = toks[k][0].lower()
                    if wk in _COREF_PRONOUNS and not (wk in ("this", "that") and k + 1 < ci):
                        subj_coref = wk
                        break
            obj = [e for e in ents if ci < e["start_tok"] < c_end]
            obj_coref = None
            if not obj:
                for k in range(ci + 1, min(c_end, ci + 4)):
                    wk = toks[k][0].lower()
                    if wk in _COREF_PRONOUNS and not (wk in ("this", "that") and k + 1 < c_end and toks[k + 1][0].lower() not in NP_STOP):
                        obj_coref = wk
                        break
            rel, rev = ALL_VERB_CUES[stem]
            if (subj or subj_coref) and not (obj or obj_coref) and c_end < len(toks) and toks[c_end][0].lower() == "because" and rel in ("inhibits", "activates"):
                next_end = min([len(toks)] + [sp for sp in splits if sp > c_end])
                cause_ents = [e for e in ents if c_end < e["start_tok"] < next_end]
                if cause_ents and subj:
                    a, b = cause_ents[-1]["nid"], subj[-1]["nid"]
                    if a != b and not any(e.source == a and e.target == b and e.relation == rel for e in g.edges):
                        g.add_edge(a, b, rel, 1.0, Provenance.USER, span=sent, confidence=0.5)
                    used_cue = True
                continue
            if not (subj or subj_coref) or not (obj or obj_coref):
                continue
            flags: List[str] = []
            conf = 0.6
            if subj:
                s_e = subj[-1]
                s_nid = s_e["nid"]
                s_role = groups[s_e["gid"]]["role"]
            else:
                ex = {obj[0]["nid"]} if obj else set()
                r = _resolve_pronoun(subj_coref, hist_now, ex)
                if r is None:
                    continue
                s_nid = r[0]
                s_role = nodes[s_nid].role if s_nid in nodes else None
                flags.append("coreference")
                conf = 0.4
                res.inferences.append({"statement": f"Resolved '{subj_coref}' to '{r[1]}' in: {sent}",
                                       "provenance": "computation", "confidence": conf, "source": "coreference"})
            if obj:
                o_nid = obj[0]["nid"]
            else:
                r = _resolve_pronoun(obj_coref, hist_now, {s_nid})
                if r is None:
                    continue
                o_nid = r[0]
                flags.append("coreference")
                conf = 0.4
                res.inferences.append({"statement": f"Resolved '{obj_coref}' to '{r[1]}' in: {sent}",
                                       "provenance": "computation", "confidence": conf, "source": "coreference"})
            if s_nid == o_nid or flags.count("coreference") >= 2:
                continue
            if stem == "reduce" and s_role == "transformer":
                rel = "converts"
            a, b = (o_nid, s_nid) if rev else (s_nid, o_nid)
            dup = any(e.source == a and e.target == b and e.relation == rel for e in g.edges)
            if not dup:
                g.add_edge(a, b, rel, 1.0, Provenance.USER, span=sent, confidence=conf, flags=flags)
            used_cue = True
        if not used_cue and len(ents) >= 2:
            first, second = ents[0], ents[1]
            if first["nid"] != second["nid"]:
                a, b = first["nid"], second["nid"]
                if not any({e.source, e.target} == {a, b} for e in g.edges):
                    g.add_edge(a, b, "couples_to", 0.5, Provenance.COMPUTATION, span=sent, confidence=0.3,
                               flags=["assumed_relation"])
                    res.assumptions.append({"statement": f"Assumed '{nodes[a].label}' couples to '{nodes[b].label}' (no relation verb recognised)",
                                            "span": sent, "provenance": "computation", "confidence": 0.3})
        for e in ents:
            history.append((e["nid"], nodes[e["nid"]].label, _is_plural_entity(e)))
        if len(history) > 12:
            history = history[-12:]
        low = sent.lower()
        is_constraint = False
        # constraints
        hard = any(c in low for c in HARD_CUES) or ("must" in low and bool(_quantities(sent, base)))
        soft = any(c in low for c in SOFT_CUES)
        if hard or soft:
            qs = _quantities(sent, base)
            expr = None
            if qs:
                q = qs[0]
                op = ">=" if any(w in low for w in ("at least", "minimum", "lower limit")) else "<="
                expr = {"var": q["name"] or "unknown_quantity", "op": op, "value": q["value"], "unit": q["unit"]}
                if q["name"] is None:
                    expr = None
            is_constraint = True
            kind = "hard" if hard else "soft"
            constraints.append(Constraint(f"c{len(constraints) + 1}", sent, kind, expr, Provenance.USER))
            if expr is None:
                res.unknowns.append(f"constraint '{sent}' has no numeric limit or the quantity could not be identified")
        # quantities
        for q in ([] if is_constraint else _quantities(sent, base)):
            nm = q["name"] or f"value_{len(var_seen) + 1}"
            if nm not in var_seen:
                v = Variable(name=nm, unit=q["unit"], role="parameter", value=q["value"])
                var_seen[nm] = v
                res.facts.append({"statement": f"{nm} = {q['value']} {q['unit'] or ''}".strip(), "span": q["span"], "provenance": "user"})
                if q["name"] is None:
                    res.unknowns.append(f"number {q['value']} {q['unit'] or ''} has no recognised quantity name".replace("  ", " "))
        # goal
        if any(c in low for c in GOAL_CUES):
            goal.append(sent)
    problem.graph = g
    for nid, n in nodes.items():
        g.nodes.append(n)
    # node order stable by first appearance (dict preserves insertion)
    problem.constraints = constraints
    problem.variables = list(var_seen.values())
    problem.goal = " ".join(goal)
    # unknowns and questions
    if not goal:
        res.unknowns.append("no goal or objective statement found")
        res.clarification_questions.append("What outcome do you want to achieve, and how will you measure it?")
    if not nodes:
        res.unknowns.append("no known entities recognised in the text")
        res.clarification_questions.append("Which parts or actors are involved? Name the main components.")
    connected = {e.source for e in g.edges} | {e.target for e in g.edges}
    for nid, n in nodes.items():
        if nid not in connected and len(nodes) > 1:
            res.unknowns.append(f"'{n.label}' has no recognised relationship to other elements")
            res.clarification_questions.append(f"How does '{n.label}' interact with the other components?")
    if not var_seen:
        res.unknowns.append("no numeric quantities found")
        res.clarification_questions.append("What are the key quantities (sizes, rates, capacities, limits) and their units?")
    for c in constraints:
        if c.expression is None:
            res.clarification_questions.append(f"What numeric limit applies to: '{c.description}'?")
    if not constraints:
        res.unknowns.append("no explicit constraints found")
        res.clarification_questions.append("Which limits must never be violated (hard) and which are preferences (soft)?")
    # de-duplicate keep order
    res.unknowns = list(dict.fromkeys(res.unknowns))
    res.clarification_questions = list(dict.fromkeys(res.clarification_questions))
    return res


# ------------------------------------------------------------------ optional AI classification (off by default)
def classify_unknown_roles(result: PerceptionResult, provider) -> PerceptionResult:
    """Ask `provider` to classify ONLY the entities still without a role into the fixed ROLES set.

    Never called by perceive_text. Any provider failure propagates (no fallback, no invented roles). The reply is
    validated first: it must match the schema, name only labels that were asked about, and use roles inside
    ROLES, otherwise ProviderSchemaError is raised and the result is left unchanged. Accepted roles are recorded
    as inferences with provenance 'ai_hypothesis' and low confidence; they are never facts."""
    from ai_providers.base import CompletionRequest, ProviderSchemaError, validate_schema
    nodes = [n for n in result.problem.graph.nodes if n.kind == "entity" and n.role is None]
    if not nodes:
        return result
    statement = result.problem.statement or ""
    sentences = [x for x, _ in split_sentences(statement)]
    items = []
    for n in nodes:
        ctx = next((x for x in sentences if n.label.lower() in x.lower()), "")
        items.append({"label": n.label, "sentence": ctx})
    schema = {"type": "object", "required": ["roles"], "properties": {"roles": {"type": "array", "items": {
        "type": "object", "required": ["label", "role"],
        "properties": {"label": {"type": "string"}, "role": {"type": "string", "enum": list(ROLES)}}}}}}
    prompt = ("Classify each entity into exactly one functional role from this list: " + ", ".join(ROLES) +
              ". Answer only for the labels given. If unsure, omit the label.\nEntities (JSON): " + json.dumps(items))
    out = provider.complete(CompletionRequest(prompt=prompt, task="classify_roles", schema=schema, temperature=0.0))
    errs = validate_schema(out.parsed, schema)
    if errs:
        raise ProviderSchemaError("; ".join(errs[:5]))
    by_label = {n.label: n for n in nodes}
    seen = set()
    for item in out.parsed["roles"]:
        if item["label"] not in by_label:
            raise ProviderSchemaError(f"provider named an entity that was not asked about: {item['label']!r}")
        if item["label"] in seen:
            raise ProviderSchemaError(f"provider returned the label {item['label']!r} twice")
        seen.add(item["label"])
    for item in out.parsed["roles"]:
        n = by_label[item["label"]]
        n.role = item["role"]
        n.attrs["role_source"] = "ai_provider"
        n.confidence = ROLE_SOURCE_CONFIDENCE["ai_provider"]
        result.inferences.append({"statement": f"Role of '{n.label}' classified as {n.role} by {out.provider} ({out.model}): "
                                               "an AI hypothesis, not a stated fact.",
                                  "provenance": "ai_hypothesis", "confidence": n.confidence, "source": "ai_provider",
                                  "span": n.span})
        result.unknowns = [u for u in result.unknowns if u != f"role of '{n.label}' is unknown (word not in lexicon)"]
    return result


# ------------------------------------------------------------------ CSV
def _pearson(a: List[float], b: List[float]) -> Optional[float]:
    n = len(a)
    if n < 3:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va == 0 or vb == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


def perceive_csv(text: str, title: str = "csv data") -> PerceptionResult:
    problem = Problem(id=_slug(title) or "csv", title=title, statement=f"Tabular data: {title}")
    res = PerceptionResult(problem)
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as e:  # pragma: no cover
        res.flags.append("csv_parse_error")
        res.unknowns.append(f"CSV could not be parsed: {e}")
        return res
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        res.unknowns.append("CSV has no data rows")
        res.clarification_questions.append("Provide a header row and at least a few data rows.")
        res.flags.append("empty_input")
        return res
    header, data = [h.strip() for h in rows[0]], rows[1:]
    cols: Dict[str, List[float]] = {}
    col_units: Dict[str, Optional[str]] = {}
    col_names: Dict[str, str] = {}
    for j, raw_h in enumerate(header):
        m_u = re.match(r"^(.*?)\s*[\(\[]\s*([^\)\]]+?)\s*[\)\]]\s*$", raw_h)
        h_clean = m_u.group(1).strip() if m_u else raw_h
        h_unit = m_u.group(2).strip() if m_u else None
        vals, bad = [], 0
        for r in data:
            cell = r[j].strip() if j < len(r) else ""
            try:
                vals.append(float(cell))
            except ValueError:
                bad += 1
        if vals and bad == 0:
            cols[raw_h] = vals
            col_names[raw_h] = h_clean
            col_units[raw_h] = h_unit
        else:
            res.unknowns.append(f"column '{raw_h}' is non-numeric or has {bad} missing or invalid cells; not analysed")
    res.facts.append({"statement": f"{len(data)} rows and {len(header)} columns: {', '.join(header)}", "provenance": "user"})
    time_cols = []
    for raw_h, vals in cols.items():
        h_clean = col_names[raw_h]
        unit = col_units[raw_h]
        mean = sum(vals) / len(vals)
        var = sum((x - mean) ** 2 for x in vals) / max(len(vals), 1)
        sd = math.sqrt(var)
        problem.variables.append(Variable(h_clean, unit, min(vals), max(vals), "observed", mean))
        problem.graph.nodes.append(Node(_slug(h_clean), h_clean, "variable", "medium",
                                        {"mean": mean, "min": min(vals), "max": max(vals), "sd": round(sd, 4)},
                                        Provenance.USER, confidence=0.5))
        res.facts.append({"statement": f"{h_clean}: min {min(vals):g}, max {max(vals):g}, mean {mean:g}, sd {sd:g}",
                          "provenance": "computation"})
        low_h = h_clean.lower()
        mono = len(vals) >= 3 and all(b >= a for a, b in zip(vals, vals[1:])) and vals[-1] > vals[0]
        if mono and (low_h in ("t", "sec", "min") or any(k in low_h for k in ("time", "day", "hour", "minute", "second", "step", "index", "period"))):
            time_cols.append(raw_h)
    names = list(cols)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            r = _pearson(cols[a], cols[b])
            if r is not None and abs(r) >= 0.7:
                rel = "activates" if (a in time_cols and r > 0) else ("inhibits" if (a in time_cols and r < 0) else "couples_to")
                problem.graph.add_edge(_slug(col_names[a]), _slug(col_names[b]), rel, abs(r), Provenance.COMPUTATION,
                                       confidence=abs(r), flags=["correlation_not_causation"])
                trend_txt = f"{col_names[a]} and {col_names[b]} correlate (r={r:.2f}); correlation is not causation"
                res.inferences.append({"statement": trend_txt, "provenance": "computation", "confidence": abs(r)})
    res.assumptions.append({"statement": "Columns treated as independent variables; time order and causality are unknown",
                            "provenance": "computation"})
    res.unknowns.append("no goal stated for the data")
    res.clarification_questions.append("Which column is the outcome you want to improve, and which columns can you change?")
    res.unknowns = list(dict.fromkeys(res.unknowns))
    return res


# ------------------------------------------------------------------ hooks
def perceive_pdf(path: str) -> PerceptionResult:
    """PDF hook. Requires the optional `pypdf` package, unavailable in the sandbox."""
    res = PerceptionResult(Problem(id="pdf", title=path, statement=""))
    if importlib.util.find_spec("pypdf") is None:
        res.available = False
        res.flags.append("pdf_unavailable")
        res.unknowns.append("PDF extraction needs the optional dependency pypdf, which is not installed")
        return res
    from pypdf import PdfReader  # pragma: no cover  (UNVERIFIED: not run in sandbox)
    text = "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)  # pragma: no cover
    return perceive_text(text, path)  # pragma: no cover


def perceive_image(path: str) -> PerceptionResult:
    """Image hook. OCR or vision models are not available; always reports unavailable."""
    res = PerceptionResult(Problem(id="image", title=path, statement=""))
    res.available = False
    res.flags.append("image_unavailable")
    res.unknowns.append("Image understanding needs an OCR or vision provider that is not configured")
    return res
