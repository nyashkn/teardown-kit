"""The hand check: how good are the decision models, and which way of asking is best?

  teardown-kit cross comments check draw      # writes hand_draw.jsonl (ids) and prints the comments without any label
  teardown-kit cross comments check judge     # sends the hand-labelled rows to every candidate (judge.py; costs cents)
  teardown-kit cross comments check           # scores, picks judge, question set and threshold -> method.toml, agreement.json

hand.tsv: product<TAB>row id<TAB>dev|test<TAB>topics, primary first ("price:complaint access:complaint", "-" for none)<TAB>speaker.
The second reader writes hand.tsv from the printed text alone, before any model sees those rows. The method is chosen on the
dev rows only; the figures quoted are from the test rows.
"""

import json
import random

from .collect import read_jsonl, write_jsonl
from .labels import best, judgments, ranked

CANDIDATES = ("perplexity/pplx-decider-v1.2", "typesafe/jev-1.16", "liquid/d1.3")
SETS = ("choice", "noul")
THRESHOLDS = {
    "choice": (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 1.01),
    "noul": (0.3, 0.5, 0.6, 0.7, 0.8, 0.9),
}
SEED, N_STORE, N_WEB, N_DEV = 11, 80, 80, 60
STORES = ("google_play", "app_store")


def draw(here):
    old = {
        (x["product"], x["id"])
        for x in read_jsonl(here / "hand_draw.jsonl")
        if x.get("set") == "old"
    }
    rows = [
        r
        for r in read_jsonl(here / "corpus.jsonl")
        if not r.get("flag") and (r["product"], r["id"]) not in old
    ]
    rng = random.Random(SEED)
    picked = rng.sample(
        [r for r in rows if r["source"] in STORES], N_STORE
    ) + rng.sample([r for r in rows if r["source"] not in STORES], N_WEB)
    rng.shuffle(picked)
    kept = [x for x in read_jsonl(here / "hand_draw.jsonl") if x.get("set") == "old"]
    write_jsonl(
        here / "hand_draw.jsonl",
        kept
        + [
            {
                "product": r["product"],
                "id": r["id"],
                "set": "dev" if i < N_DEV else "test",
            }
            for i, r in enumerate(picked)
        ],
    )
    for i, r in enumerate(picked, 1):
        print(
            i,
            f"[{r['product']} | {r.get('channel')} | {r.get('thread') or ''} | {r.get('role') or ''} {r.get('rating') or ''}]",
            " ".join(((r.get("title") or "") + " " + r["text"])[:600].split()),
        )


def hand(here):
    out = {}
    for line in (here / "hand.tsv").read_text().split("\n"):
        if line.strip():
            product, rid, part, tags, who = line.split("\t")
            out[product, rid] = {
                "set": part,
                "tags": []
                if tags == "-"
                else [tuple(t.split(":")) for t in tags.split()],
                "speaker": who,
            }
    return out


def score(got, truth, keys, qset, t):
    """Primary topic right, precision and recall of the topic set (1 to 3), praise/complaint/request on a right primary."""
    s = {
        "rows": 0,
        "primary": 0,
        "both": 0,
        "model": 0,
        "hand": 0,
        "kind_n": 0,
        "kind": 0,
        "none_right": 0,
        "none_hand": 0,
    }
    for key in keys:
        if key not in got:
            continue
        h, m = truth[key]["tags"], ranked(got[key], qset, t)
        ht, mt = [x for x, _ in h], [x for x, _ in m]
        s["rows"] += 1
        s["primary"] += (ht[0] if ht else None) == (mt[0] if mt else None)
        s["both"] += len(set(ht) & set(mt))
        s["model"] += len(mt)
        s["hand"] += len(ht)
        s["none_hand"] += not ht
        s["none_right"] += not ht and not mt
        if ht and mt and mt[0] in ht:
            s["kind_n"] += 1
            s["kind"] += best(got[key]["kind"], skip=("none",)) == dict(h)[mt[0]]
    p, r = s["both"] / max(s["model"], 1), s["both"] / max(s["hand"], 1)
    s |= {
        "precision": round(p, 3),
        "recall": round(r, 3),
        "f1": round(2 * p * r / max(p + r, 1e-9), 3),
        "primary_share": round(s["primary"] / max(s["rows"], 1), 3),
    }
    return s


def speaker_score(got, truth, keys):
    s = {
        "rows": 0,
        "same": 0,
        "hand_known": 0,
        "model_known": 0,
        "known_both": 0,
        "known_same": 0,
    }
    for key in keys:
        if key not in got:
            continue
        a = got[key]["speaker"]
        who = (
            a["choice"]
            if (a.get("probabilities") or {}).get(a["choice"], 1) >= 0.5
            else "unknown"
        )
        h = truth[key]["speaker"]
        s["rows"] += 1
        s["same"] += who == h
        s["hand_known"] += h != "unknown"
        s["model_known"] += who != "unknown"
        s["known_both"] += h != "unknown" and who != "unknown"
        s["known_same"] += h != "unknown" and who == h
    return s


def judge_rows(here):
    from . import judge

    write_jsonl(
        here / "hand_ids.jsonl", [{"product": p, "id": i} for p, i in hand(here)]
    )
    wanted = set(hand(here))
    rows = [
        r
        for r in read_jsonl(here / "corpus.jsonl")
        if (r["product"], r["id"]) in wanted
    ]
    for model in CANDIDATES:
        for qset in SETS:
            print(model, qset)
            judge.send(here, judge.jobs_for(here, rows, model, qset), dry=False)


def quality(s):
    return s["primary_share"] + s["f1"]


def evaluate(here):
    truth, got = hand(here), judgments(here)
    dev = [k for k, v in truth.items() if v["set"] != "test"]
    test = [k for k, v in truth.items() if v["set"] == "test"]
    table = []
    for model in CANDIDATES:
        for qset in SETS:
            g = got.get((model, qset))
            if not g:
                continue
            # threshold: the best mean of primary accuracy and set F1 on the dev rows
            t = max(
                THRESHOLDS[qset],
                key=lambda t: quality(score(g, truth, dev, qset, t)),
            )
            table.append(
                {
                    "model": model,
                    "qset": qset,
                    "threshold": t,
                    "dev": score(g, truth, dev, qset, t),
                    "test": score(g, truth, test, qset, t),
                    "speaker_dev": speaker_score(g, truth, dev),
                    "speaker_test": speaker_score(g, truth, test),
                }
            )
    for x in table:
        d, t = x["dev"], x["test"]
        print(
            f"{x['model']:30s} {x['qset']:6s} t={x['threshold']:<4} dev primary {d['primary_share']:.2f} f1 {d['f1']:.2f} | "
            f"test primary {t['primary_share']:.2f} P {t['precision']:.2f} R {t['recall']:.2f} | speaker {x['speaker_test']['same']}/{x['speaker_test']['rows']}"
        )
    chosen = max(table, key=lambda x: x["dev"]["primary_share"] + x["dev"]["f1"])
    second = max(
        (x for x in table if x["model"] != chosen["model"]),
        key=lambda x: x["dev"]["primary_share"] + x["dev"]["f1"],
    )
    (here / "method.toml").write_text(
        "# written by check.py: the best way of asking on the hand-labelled dev rows\n"
        f'model = "{chosen["model"]}"\nqset = "{chosen["qset"]}"\nthreshold = {chosen["threshold"]}\n'
        f'second_model = "{second["model"]}"\nsecond_qset = "{second["qset"]}"\n'
    )
    result = {
        "candidates": table,
        "chosen": chosen,
        "second": second,
        "haiku": haiku(here, got, chosen),
    }
    (here / "agreement.json").write_text(json.dumps(result, indent=1) + "\n")
    print(
        "chosen:",
        chosen["model"],
        chosen["qset"],
        chosen["threshold"],
        "| second:",
        second["model"],
        second["qset"],
    )
    print("against the earlier Haiku labels:", result["haiku"])


def haiku(here, got, chosen):
    """The chosen method against the Haiku labels of the first pass, on the rows both have."""
    g = got.get((chosen["model"], chosen["qset"]), {})
    truth = {
        (x["product"], x["id"]): {"tags": [tuple(t) for t in x["tags"]]}
        for x in read_jsonl(here / "haiku_labels.jsonl")
    }
    for v in truth.values():  # `general` stands only alone
        v["tags"] = [t for t in v["tags"] if t[0] != "general"] or v["tags"]
    return score(g, truth, list(truth), chosen["qset"], chosen["threshold"])
