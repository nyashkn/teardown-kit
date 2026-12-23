"""Turn cached decision-model answers into labels: ranked topics, what the writer does, who speaks, what is left out.

The method (judge, question set, threshold) is in method.toml, written by check.py from the hand-labelled rows.
"""

import tomllib

from .collect import read_jsonl

PROMO = (
    0.9  # above this the judge's "this is promotion" keeps a web comment out of counts
)
SPEAKER_MIN = 0.5
COUNTED_FLAGS = (None,)


def method(here):
    return tomllib.loads((here / "method.toml").read_text())


def judgments(here):
    """{(model, qset): {(product, id): answers}}"""
    out = {}
    for x in read_jsonl(here / "raw" / "judgments.jsonl.gz"):
        out.setdefault((x["model"], x["qset"]), {}).setdefault(
            (x["product"], x["id"]), {}
        ).update(x["answers"])
    return out


def ranked(ans, qset, t):
    """Up to three (topic, weight), primary first. `choice`: the top option, then every option at least t.
    `noul`: every yes/no at least t. `general` stands only alone."""
    if qset == "choice":
        probs = ans["topic"].get("probabilities") or {ans["topic"]["choice"]: 1.0}
        order = sorted(probs.items(), key=lambda kv: -kv[1])
        if order[0][0] == "none":
            return []
        got = [order[0]] + [(k, p) for k, p in order[1:] if k != "none" and p >= t]
    else:
        got = sorted(
            (
                (k[2:], a["noul"])
                for k, a in ans.items()
                if k.startswith("t_") and a["noul"] >= t
            ),
            key=lambda kv: -kv[1],
        )
    specific = [x for x in got if x[0] != "general"]
    return [(k, round(p, 3)) for k, p in (specific or got)[:3]]


def best(choice_answer, skip=()):
    probs = {
        k: v
        for k, v in (choice_answer.get("probabilities") or {}).items()
        if k not in skip
    }
    return max(probs, key=probs.get) if probs else choice_answer.get("choice")


def speaker(ans, row, cfg):
    """(who, how we know): the judge from text and channel; else an app or community built for one role."""
    a = ans["speaker"]
    who = a["choice"]
    p = (a.get("probabilities") or {}).get(who, 1.0)
    if who != "unknown" and p >= SPEAKER_MIN:
        return who, "text or channel"
    if role := cfg["actor_by_app"].get(row.get("app") or ""):
        return role, "single-role app"
    if role := cfg["actor_by_community"].get((row.get("channel") or "").lower()):
        return role, "single-role community"
    return "unknown", None


def label(row, ans, qset, t, cfg):
    topics = ranked(ans, qset, t)
    first = best(ans["kind"], skip=("none",))
    tags = []
    for i, (topic, weight) in enumerate(topics):
        k = ans.get(f"k_{topic}")
        tags.append([topic, first if i == 0 or k is None else best(k), weight])
    flag = row.get("flag")
    if (
        flag is None
        and row["source"] not in ("google_play", "app_store")
        and ans["promo"]["noul"] >= PROMO
    ):
        flag = "promotional"
    who, basis = speaker(ans, row, cfg)
    return {"tags": tags, "actor": who, "actor_basis": basis, "flag": flag}


def picked(here):
    """{(product, id): [topic, ...]} for the chosen method: what the second pass asks praise/complaint/request about."""
    m = method(here)
    got = judgments(here).get((m["model"], m["qset"]), {})
    return {
        key: [k for k, _ in ranked(a, m["qset"], m["threshold"])]
        for key, a in got.items()
    }
