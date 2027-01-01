"""Small, versioned offline retrieval benchmark and paired prompt metrics."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import mean

from .knowledge import retrieve
from .studio import rank


def average(values):
    values = list(values)
    return round(mean(values), 6) if values else None


def retrieval_metrics(cases):
    positive, negative = [], []
    for expected, actual in cases:
        gold = set(expected)
        if not gold:
            negative.append(not actual)
            continue
        hits = [i for i, key in enumerate(actual[:3],1) if key in gold]
        positive.append((len(gold.intersection(actual[:1]))/len(gold),
                         len(gold.intersection(actual[:3]))/len(gold),
                         1/hits[0] if hits else 0))
    return dict(positive=len(positive), negative=len(negative), rejection=average(negative),
                **{name:average(x[i] for x in positive)
                   for i,name in enumerate(("recall1","recall3","mrr3"))})


def benchmark(path=None):
    path = path or Path(__file__).resolve().parents[1]/"eval/retrieval.json"
    fixture = json.loads(path.read_text(encoding="utf-8-sig"))
    docs = fixture["documents"]
    text = "\n".join(d[1] for d in docs)
    items = [dict(id=k,tags=tags) for k,_,tags in docs]
    rows = []
    for query,expected in fixture["cases"]:
        notes = [docs[r["line"]-1][0] for r in retrieve(text,query)]
        assets = [r["id"] for r in rank(query,items)][:3]
        rows.append(dict(query=query,expected=expected,notes=notes,assets=assets))
    return dict(cases=rows, **{key:retrieval_metrics((r["expected"],r[key]) for r in rows)
                              for key in ("notes","assets")})


def paired(rows, planned=None):
    groups = defaultdict(dict)
    for r in rows:
        groups[r["subject"],r["topic"]][r["variant"]] = r
    pairs = [g for g in groups.values() if all(k in g and not g[k].get("blocked")
                                               for k in ("baseline","fewshot"))]
    result = dict(planned=planned if planned is not None else len(groups), pairs=len(pairs),
                  incomplete=(planned if planned is not None else len(groups))-len(pairs),
                  failed=sum(not r["valid"] and not r.get("blocked") for r in rows))
    for variant in ("baseline","fewshot"):
        records = [p[variant] for p in pairs]
        result[variant] = dict(pass_rate=average(bool(r["valid"] and r.get("review")) for r in records),
            seconds=average(r["seconds"] for r in records),
            cost=average(r["cost_delta"] for r in records),
            abs_deviation=average(abs(p[variant]["predicted_deviation"]) for p in pairs
                                 if all(p[k]["valid"] for k in ("baseline","fewshot"))))
    result["by_subject"] = {}
    for subject, _ in groups:
        part = [g for g in pairs if g["baseline"]["subject"]==subject]
        result["by_subject"][subject] = dict(pairs=len(part),
            **{v:average(bool(g[v]["valid"] and g[v].get("review")) for g in part)
               for v in ("baseline","fewshot")})
    result["errors"] = dict(Counter(r.get("error","unknown") for r in rows if not r["valid"]))
    result["pending_cny"] = round(sum(r.get("pending_cny",0) for r in rows),6)
    result["missing_rate"] = round(result["incomplete"]/result["planned"],6) if result["planned"] else None
    return result
