"""Network step: search for what people write about each product outside the app stores and the vendor's own sites.

  ~/.claude/bin/infisical-kn-personal-dev uv run teardown-kit cross comments collect search [product ...]   # parallel-cli and firecrawl

For every product the same angles (who is speaking: teacher, learner, parent, school leader; leaving, comparing, money,
news and unions) are searched in its market languages, plus the product's own `search` queries, each on two engines
(`parallel-cli search --mode advanced` and `firecrawl search`). Every query is logged once in raw/discovery.jsonl.
Results that name the product, are not on a vendor, app-store or listicle site, are added to web_urls.tsv for web.py,
community sites first, up to PAGES per product. Edit web_urls.tsv by hand to add or drop pages.
"""

import json
import re
import subprocess
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlsplit

from .collect import read_jsonl, write_jsonl

PAGES = 48  # per product
ENGINES = ("parallel", "firecrawl")
ANGLES = {
    "en": {
        "teacher": "{t} teacher experience honest opinion",
        "learner": "{t} student complaint problem",
        "parent": "{t} parents worried concerns about child",
        "leader": "{t} school district board meeting stopped using OR switched from",
        "compare": "{t} vs alternative users which is better forum",
        "money": "{t} refund scam cancel subscription complaint",
        "news": "{t} news teachers union concerns quoted",
        "blog": "why I stopped using {t} OR my experience with {t} blog",
    },
    "pt": {
        "teacher": "{t} professor experiência opinião",
        "learner": "{t} aluno reclamação problema",
        "parent": "{t} pais preocupados filho",
        "leader": "{t} escola parou de usar OR trocou plataforma",
        "money": "{t} reembolso golpe cancelamento reclamação",
    },
    "es": {
        "teacher": "{t} docentes experiencia opinión",
        "learner": "{t} estudiante queja problema",
        "money": "{t} reembolso estafa cancelar",
    },
    "id": {
        "teacher": "{t} pengalaman guru ulasan",
        "learner": "{t} keluhan siswa",
        "money": "{t} penipuan refund berhenti langganan",
    },
    "fr": {
        "teacher": "{t} avis professeur expérience",
        "learner": "{t} élève plainte problème",
        "parent": "{t} parents inquiets",
        "leader": "{t} établissement académie syndicat enseignants critique",
        "money": "{t} remboursement arnaque résiliation",
    },
    "zh": {
        "teacher": "{t} 老师 使用 评价",
        "learner": "{t} 学生 吐槽 体验",
        "parent": "{t} 家长 担心 效果 投诉",
        "leader": "{t} 学校 停用 OR 加盟商 投诉",
        "money": "{t} 退款 骗局 投诉",
        "compare": "{t} 对比 哪个好",
    },
    "hi": {"learner": "{t} app शिकायत समस्या छात्र", "money": "{t} रिफंड धोखा पैसा कट गया"},
    "vi": {"parent": "{t} đánh giá phụ huynh", "money": "{t} hoàn tiền lừa đảo"},
    "sw": {"learner": "{t} app maoni ya wanafunzi KCSE"},
}
# never read: app stores (collected by collect.py), video (video.py), tool directories and listicle farms
SKIP = (
    r"(^|\.)(play\.google\.com|apps\.apple\.com|youtube\.com|youtu\.be|apkpure|apkcombo|uptodown|softonic|appbrain|justuseapp|"
    r"toolradar|tooliverse|aitooldiscovery|dbotmaker|saasinspector|shouldiuse|kuraplan|testedintelligence|leapscopeai|topsaitool|"
    r"reviewramble|lastverified|the-ai-future|aitoolsofthetrade|exploreai|goshoal|f6s|sameteampartners|huntfortools|rightaichoice|"
    r"mathsense|correxio|theaidirectory|teachertoolsrated|aiteacherhacks|topreviewed|presentofai|hokai|sota2|willitsurvive|krain|"
    r"crunchbase|tracxn|alt-hn|hackernews|pitchbook|zoominfo|rocketreach|indeed|glassdoor|ambitionbox|naukri|linkedin\.com/jobs|wikipedia)\b"
)
# read first: places where the public writes
COMMUNITY = (
    r"reddit\.com/r/\w+/comments/|trustpilot|g2\.com|capterra|commonsense\.org|edtechimpact|producthunt|quora|studentdoctor|"
    r"allnurses|another71|kiasuparents|hardwarezone|nairaland|neoprofs|thestudentroom|mumsnet|kenyatalk|mouthshut|consumercomplaints|"
    r"complaintsboard|sitejabber|reclameaqui|zhihu|tieba|forum|community|complaint|reclama"
)
_pace = threading.Lock()


def run_parallel(query):
    p = subprocess.run(
        [
            "parallel-cli",
            "search",
            query,
            "-q",
            query,
            "--mode",
            "advanced",
            "--max-results",
            "12",
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=200,
        check=False,
    )
    res = json.loads(p.stdout[p.stdout.find("{") :])["results"]
    return [
        {
            "url": r["url"],
            "title": r.get("title") or "",
            "excerpt": " ".join(r.get("excerpts") or [])[:3000],
        }
        for r in res
    ]


def run_firecrawl(query):
    for attempt in range(4):
        with _pace:  # the plan allows 15 searches a minute, shared
            time.sleep(4.5)
        p = subprocess.run(
            ["firecrawl", "search", query, "--limit", "10", "--json"],
            capture_output=True,
            text=True,
            timeout=200,
            check=False,
        )
        if "Rate limit" not in p.stdout + p.stderr:
            break
        time.sleep(30)
    d = json.loads(p.stdout[p.stdout.find("{") :])
    d = d.get("data", d)
    return [
        {
            "url": r["url"],
            "title": r.get("title") or "",
            "excerpt": str(r.get("description") or "")
            + " "
            + str(r.get("markdown") or "")[:3000],
        }
        for r in d.get("web") or []
    ]


def search(job):
    product, angle, engine, query = job
    entry = {
        "product": product,
        "angle": angle,
        "engine": engine,
        "query": query,
        "date": time.strftime("%Y-%m-%d"),
    }
    try:
        return entry | {
            "results": {"parallel": run_parallel, "firecrawl": run_firecrawl}[engine](
                query
            )
        }
    except (ValueError, KeyError, subprocess.TimeoutExpired) as e:
        return entry | {"results": [], "error": f"{type(e).__name__}: {e}"[:200]}


def canonical(url):
    url = url.split("#")[0]
    url = re.sub(r"(reddit\.com/r/\w+/comments/\w+).*$", r"\1", url)
    url = re.sub(
        r"://([a-z]{2}\.)?trustpilot\.com", "://www.trustpilot.com", url
    )  # country sites repeat the same reviews
    return url.replace("://old.reddit.com", "://www.reddit.com").rstrip("/")


def queries(p):
    term = p.get("term", p["name"])
    for i, lang in enumerate(p.get("langs", ["en"])):
        for angle, template in ANGLES[lang].items():
            yield (
                (angle if i == 0 and lang == "en" else f"{angle} ({lang})"),
                template.format(t=term),
            )
    for q in p.get("search", []):
        yield "niche", q


def main(here, only):
    cfg = tomllib.loads((here / "sources.toml").read_text())
    products = [p for p in cfg["product"] if not only or p["key"] in only]
    log_path = here / "raw" / "discovery.jsonl"
    log = [x for x in read_jsonl(log_path) if x.get("engine")]
    done = {(x["product"], x["engine"], x["query"]) for x in log if not x.get("error")}
    jobs = [
        (p["key"], a, e, q)
        for p in products
        for a, q in queries(p)
        for e in ENGINES
        if (p["key"], e, q) not in done
    ]
    by_engine = {e: [j for j in jobs if j[2] == e] for e in ENGINES}
    print({e: len(v) for e, v in by_engine.items()}, "searches to run", flush=True)
    with ThreadPoolExecutor(5) as a, ThreadPoolExecutor(2) as b:
        new = (
            list(a.map(search, by_engine["parallel"]))
            if not by_engine["firecrawl"]
            else None
        )
        if new is None:
            fp, ff = (
                a.map(search, by_engine["parallel"]),
                b.map(search, by_engine["firecrawl"]),
            )
            new = list(fp) + list(ff)
    redo = {(j[0], j[2], j[3]) for j in jobs}
    log = [x for x in log if (x["product"], x["engine"], x["query"]) not in redo] + new

    tsv = here / "web_urls.tsv"
    have = (
        [tuple(x.split("\t")) for x in tsv.read_text().split("\n") if x.strip()]
        if tsv.exists()
        else []
    )
    seen = {(k, canonical(u)) for k, u in have}
    for p in cfg["product"]:
        k, match = p["key"], re.compile(p.get("match", p["key"]), re.IGNORECASE)
        vendor = re.compile(p["vendor"], re.IGNORECASE) if p.get("vendor") else None
        found = [r for x in log if x["product"] == k for r in x["results"]]
        found += [
            {
                "url": f"https://www.trustpilot.com/review/{d}",
                "title": p["name"],
                "excerpt": p["name"],
            }
            for d in p.get("trustpilot", [])[:1]
        ]
        fresh = {}
        for rank, r in enumerate(found):
            url = canonical(r["url"])
            host = urlsplit(url).netloc.lower().removeprefix("www.")
            if (
                (k, url) in seen
                or re.search(SKIP, url.split("://")[-1])
                or not match.search(
                    unquote(url) + " " + r["title"] + " " + r["excerpt"]
                )
            ):
                continue
            if (
                vendor
                and vendor.search(host)
                and not re.search(r"community\.|forumbee", host)
            ):
                continue  # the vendor's own site
            hits, first = fresh.get(url, (0, rank))
            fresh[url] = (hits + 1, first)
        room = PAGES - sum(1 for key, _ in have if key == k)
        ranked = sorted(
            fresh,
            key=lambda u: (not re.search(COMMUNITY, u), -fresh[u][0], fresh[u][1]),
        )
        for url in ranked[: max(room, 0)]:
            have.append((k, url))
            seen.add((k, url))
    tsv.write_text("".join(f"{k}\t{u}\n" for k, u in have))
    # the log keeps addresses and titles; excerpts were only needed to choose pages
    write_jsonl(
        log_path,
        [
            x
            | {
                "results": [
                    {"url": r["url"], "title": r.get("title", "")[:120], "excerpt": ""}
                    for r in x["results"]
                ]
            }
            for x in log
        ],
    )
    print(
        sum(1 for x in new if x.get("error")),
        "searches failed;",
        len(have),
        "pages listed",
    )
