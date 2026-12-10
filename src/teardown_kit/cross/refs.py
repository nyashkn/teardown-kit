"""Resolve the evidence references used in jobs.toml and whitespace.toml against the subjects' files. Every reference either resolves or is
reported; nothing is rendered unresolved.

Reference kinds (k): claim (p, r), review (p, r 'file#line'), theme (p, f, path, of), decision (p, r), pattern (p, r), gap (p, f, q),
measure (id: a `[[measure]]` of portfolio.toml). `resolve` returns {k, p, r, n, ok, problem, stamp, text, url, label} where `stamp` is the
evidence stamp of what the reference rests on:
  stated  a vendor claim, or a picture of the vendor's own app, tour, video, demo, store art or UI text
  mockup  a picture on the vendor's website
  tp      a third-party claim, review or recording
  read    a count or sentence of our own packs (theme counts, gap statements, patterns, measures)
"""

from __future__ import annotations

import json
import re

from teardown_kit.cross.corpus import Corpus


def _dig(d, path: str):
    for k in path.split("."):
        d = d[k]
    return d


class Refs:
    def __init__(self, corpus: Corpus):
        self.c = corpus
        self.p = corpus.p
        self._json: dict = {}

    def _by_id(self, s: str, kind: str) -> dict:
        return {
            r["id"]: r
            for r in (self.c.decisions(s) if kind == "decision" else self.c.patterns(s))
        }

    def measure(self, mid: str) -> tuple[int, int]:
        """(hits, total) over every claim quote of every subject: a count we can re-run, never a recollection."""
        rx = re.compile(self.p.measures[mid]["pattern"], re.IGNORECASE)
        hits = tot = 0
        for s in self.p.order:
            for c in self.c.claims(s).values():
                tot += 1
                hits += bool(rx.search(c["quote"]))
        return hits, tot

    def measure_text(self, mid: str) -> str:
        n, tot = self.measure(mid)
        return self.p.measures[mid]["text"].format(n=n, total=f"{tot:,}")

    def resolve(self, ev: dict) -> dict:
        short, k = self.p.short, ev["k"]
        p = ev.get("p", "all") if k == "measure" else ev["p"]
        out = {
            "k": k,
            "p": p,
            "r": ev.get("id") if k == "measure" else ev.get("r"),
            "n": ev.get("n", ""),
            "ok": True,
            "problem": "",
            "stamp": "read",
            "text": "",
            "url": "",
            "label": "",
        }
        try:
            if k == "measure":
                n, tot = self.measure(ev["id"])
                out.update(
                    text=self.measure_text(ev["id"]),
                    label=f"count·{ev['id']}",
                    n_of=[n, tot],
                )
            elif k == "claim":
                c = self.c.claims(p)[ev["r"]]
                out.update(
                    text=c["quote"],
                    url=c["url"],
                    stamp="tp" if c["origin"] == "tp" else "stated",
                    label=f"{short[p]}·{ev['r']}",
                )
            elif k == "review":
                r = self.c.reviews(p)[ev["r"]]
                out.update(
                    text=re.sub(r"\s+", " ", r.get("text") or "").strip(),
                    url=r.get("url") or r.get("thread") or "",
                    stamp="tp",
                    label=f"{short[p]}·{ev['r']}",
                )
                assert out["text"], "empty review text"
            elif k == "theme":
                if (p, ev["f"]) not in self._json:
                    self._json[(p, ev["f"])] = json.loads(
                        (self.p.subject(p).path / ev["f"]).read_text()
                    )
                d = self._json[(p, ev["f"])]
                n, tot = _dig(d, ev["path"]), _dig(d, ev["of"])
                out.update(
                    text=f"{n} of {tot} read",
                    stamp="read",
                    label=f"{short[p]}·{ev['path'].split('.')[-1]}",
                    url=ev["f"],
                    r=ev["path"],
                    n_of=[n, tot],
                )
            elif k in ("decision", "pattern"):
                row = self._by_id(p, k)[ev["r"]]
                out.update(
                    text=row["title"],
                    label=f"{short[p]}·{ev['r']}",
                    stamp=self.c.decision_stamp(row) if k == "decision" else "read",
                )
            elif k == "gap":
                ln = self.c.quote_in(p, ev["f"], ev["q"])
                assert ln, f"quote not found in {p}/{ev['f']}"
                out.update(
                    text=ev["q"],
                    stamp="read",
                    label=f"{short[p]}·{ev['f'].split('/')[-1]}:{ln}",
                    url=f"{p}/{ev['f']}",
                    r=f"{ev['f']}:{ln}",
                )
            else:
                raise AssertionError(f"unknown kind {k}")
        except (KeyError, AssertionError, ValueError, OSError) as e:
            out.update(
                ok=False,
                problem=f"{k} {p} {ev.get('r') or ev.get('q') or ev.get('path')}: {type(e).__name__} {e}",
            )
        return out
