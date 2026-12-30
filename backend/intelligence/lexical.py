"""Closed-class English word lists shared by perception and domain detection.

Closed classes (determiners, pronouns, prepositions, conjunctions, auxiliaries, quantifiers, number words) are small,
fixed sets that do not grow with new vocabulary. A word in one of them can never be the head noun of an element, so
perception uses them as phrase boundaries and domain detection ignores them. These are general grammar lists, not a
list of words seen in any example.
"""
from __future__ import annotations

DETERMINERS = frozenset("the a an this that these those each every its their our my your his her either neither".split())
PRONOUNS = frozenset(("it they them he she him we us you i me itself themselves himself herself ourselves "
                      "who whom whose what which whatever whichever one ones something anything nothing everything "
                      "someone anyone everyone nobody somebody").split())
PREPOSITIONS = frozenset(("about above across after against along alongside amid among around at before behind below "
                          "beneath beside besides between beyond by despite down during except for from in inside into "
                          "like near of off on onto out outside over past per since through throughout till to toward "
                          "towards under underneath until up upon via with within without").split())
CONJUNCTIONS = frozenset("and or but nor so yet because although though unless whereas whether if while when where "
                         "than then once as".split())
AUXILIARIES = frozenset(("is are was were be been being am has have had having do does did done can could may might must "
                         "shall should will would not no").split())
# quantifiers and determiner-like adjectives: they modify a noun and are never its head
QUANTIFIERS = frozenset(("all both each every whole entire half several few fewer many much most more less least some any "
                         "none enough various numerous own same other another such certain").split())
NUMBER_WORDS = frozenset(("zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty "
                          "hundred hundreds thousand thousands million millions first second third fourth fifth single "
                          "double dozen").split())
# common degree and sentence adverbs (closed in practice; -ly adverbs are caught by suffix)
ADVERBS = frozenset(("also very too only just even still again always never often sometimes soon already almost "
                     "quite rather instead away back further here there now later together").split())

# Frequent English verbs that are rarely used as nouns in technical text. Perception uses them only to end a noun
# phrase that has already started ('the treasury wants', 'the deer browse'); they are never relation cues.
COMMON_VERBS = frozenset(("want need seem become remain allow let make keep begin start stop happen appear decide "
                          "release sell buy browse die absorb recover upload wait arrive leave enter join visit hunt "
                          "bear grow fall rise sink float shade kill lose win pay spend charge fill empty open close "
                          "break burn melt boil freeze cool warm swing turn rotate spin climb drop pick bring put "
                          "receive accept reject approve refuse respond complain switch help try plan expect "
                          "vary oscillate converge settle wash go come watch collapse fail").split())
# Irregular past forms of common verbs (a closed set): 'strip made of copper' is not a compound.
IRREGULAR_VERB_FORMS = frozenset(("made said went gone took taken gave given kept held brought built bought sold left "
                                  "lost paid sent spent ran rose risen fell fallen grew grown froze frozen broke broken "
                                  "chose drove driven flew flown got became began begun came found told thought stood "
                                  "wrote written fed led met won shut hit").split())
# Comparative adjectives that should never become standalone entity nodes without a following head noun.
COMPARATIVE_ADJECTIVES = frozenset(("larger smaller bigger higher lower greater fewer worse better harder softer "
                                    "faster slower thicker thinner deeper shallower warmer colder hotter "
                                    "fuller emptier drier wetter longer shorter stronger weaker earlier sooner "
                                    "quicker quieter louder closer farther").split())

FUNCTION_WORDS = DETERMINERS | PRONOUNS | PREPOSITIONS | CONJUNCTIONS | AUXILIARIES | QUANTIFIERS | NUMBER_WORDS | ADVERBS


def stem_word(word: str) -> str:
    """Light deterministic suffix stripping shared by lexical similarity and domain detection."""
    w = word.lower()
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
    if len(w) > 3 and w.endswith("e") and not w.endswith(("ee", "ie", "ye")):
        w = w[:-1]
    return w


def closed_class(word: str) -> str:
    """Name of the closed class `word` belongs to, or '' if none."""
    w = word.lower()
    for name, group in (("determiner", DETERMINERS), ("pronoun", PRONOUNS), ("preposition", PREPOSITIONS),
                        ("conjunction", CONJUNCTIONS), ("auxiliary", AUXILIARIES), ("quantifier", QUANTIFIERS),
                        ("number word", NUMBER_WORDS), ("adverb", ADVERBS)):
        if w in group:
            return name
    return ""
