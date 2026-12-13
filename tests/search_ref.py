"""Python reference implementation of md2site client-side search scoring.

Must stay in lockstep with ``static/js/search-core.js``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from typing import Any

_KH = re.compile("([\u3040-\u30ff\u31f0-\u31ff\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]+)")
_CJK = re.compile(
    "([\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
    "\uac00-\ud7af\u1100-\u11ff\u3130-\u318f\U00020000-\U0002ceaf]+)"
)
_WS = (
    " \t\n\v\f\r\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_FIELD = re.compile(r"(tag|title|in):", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class _W:
    word: str
    index: int


def _is_ln(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LN"


def _is_lnm(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LNM"


def normalize_text(s: str | None) -> str:
    if not s:
        return ""
    parts = _KH.split(unicodedata.normalize("NFKC", str(s)))
    for i in range(0, len(parts), 2):
        d = unicodedata.normalize("NFKD", parts[i])
        parts[i] = "".join(c for c in d if unicodedata.category(c)[0] != "M")
    return "".join(parts).lower()


def _runs(text: str, pred: Any) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    start = -1
    for i, ch in enumerate(text):
        if pred(ch):
            if start < 0:
                start = i
        elif start >= 0:
            out.append((start, text[start:i]))
            start = -1
    if start >= 0:
        out.append((start, text[start:]))
    return out


def tokenize(text: str | None) -> list[str]:
    n = normalize_text(text)
    out: list[str] = []
    for _, run in _runs(n, _is_ln):
        for i, g in enumerate(_CJK.split(run)):
            if not g:
                continue
            if i % 2 == 0 or len(g) < 2:
                out.append(g)
            else:
                out.extend(g[j : j + 2] for j in range(len(g) - 1))
    return out


def _words_at(text: str | None) -> list[_W]:
    out: list[_W] = []
    if not text:
        return out
    t = str(text)
    astral = 0
    prev = 0
    for idx, run in _runs(t, _is_lnm):
        astral += sum(1 for c in t[prev:idx] if ord(c) > 0xFFFF)
        prev = idx
        out.extend(_W(w, idx + astral) for w in tokenize(run))
    return out


_AZ = re.compile(r"[a-z]+")
_SKIP = {"series", "species", "always"}
_ERX = set(
    [
        "server",
        "header",
        "footer",
        "filter",
        "number",
        "letter",
        "member",
        "order",
        "render",
        "center",
        "matter",
        "master",
        "border",
        "folder",
        "browser",
        "parser",
        "scanner",
        "worker",
        "anchor",
        "layer",
        "router",
        "buffer",
        "error",
        "author",
    ]
)
_ES = re.compile(r"(ss|sh|ch|x|z)es$")


@cache
def stem(w: str) -> str:
    if len(w) < 4 or len(w) > 40 or not _AZ.fullmatch(w) or w in _SKIP:
        return w
    r = w
    if len(r) >= 6 and r.endswith("ies"):
        r = r[:-3] + "y"
    elif _ES.search(r):
        r = r[:-2]
    elif r.endswith("s") and not re.search(r"(ss|us|is)$", r):
        r = r[:-1]
    if r.endswith("ing") and len(r) >= 7:
        r = r[:-3]
    elif r.endswith("ed") and len(r) >= 6 or r.endswith("er") and len(r) >= 6 and r not in _ERX:
        r = r[:-2]
    return r


def stem_match(w: str, t: str) -> bool:
    sw, st = stem(w), stem(t)
    return sw in (st, t) or w == st or sw + "e" in (t, st) or st + "e" in (w, sw)


def dl(a: str, b: str, m: int) -> int:
    n, k = len(a), len(b)
    if abs(n - k) > m:
        return m + 1
    p2: list[int] = []
    p1 = list(range(k + 1))
    for i in range(1, n + 1):
        c = [i]
        mn = i
        for j in range(1, k + 1):
            v = min(p1[j] + 1, c[j - 1] + 1, p1[j - 1] + (0 if a[i - 1] == b[j - 1] else 1))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, p2[j - 2] + 1)
            c.append(v)
            mn = min(mn, v)
        if mn > m:
            return m + 1
        p2, p1 = p1, c
    return min(p1[k], m + 1)


def _near(vocab: list[str], t: str, m: int, lim: int) -> list[str]:
    if len(t) < 4 or len(t) > 40 or not _AZ.fullmatch(t):
        return []
    o = []
    for v in vocab:
        if v == t:
            continue
        d = dl(v, t, m)
        if d <= m:
            o.append((d, v))
    o.sort()
    return [v for _, v in o[:lim]]


def parse_query(rq: str | None) -> dict[str, Any]:
    rs = str(rq or "")
    tr = len(rs) > 200
    raw = rs[:200]
    pos: list[str] = []
    neg: list[str] = []
    ph: list[list[str]] = []
    nph: list[list[str]] = []
    tags: list[str] = []
    titles: list[str] = []
    ins: list[str] = []
    cnt = 0

    def add(ts: list[str], d: list[str]) -> None:
        nonlocal cnt, tr
        for t in ts:
            if cnt >= 8:
                tr = True
                return
            d.append(t)
            cnt += 1

    i = 0
    n = len(raw)
    while i < n:
        while i < n and raw[i] in _WS:
            i += 1
        if i >= n:
            break
        is_n = False
        if raw[i] == "-" and i + 1 < n and raw[i + 1] not in _WS:
            is_n = True
            i += 1
        fld = None
        fm = None if is_n else _FIELD.match(raw, i)
        if fm and i + len(fm.group(0)) < n and raw[i + len(fm.group(0))] not in _WS:
            fld = fm.group(1).lower()
            i += len(fm.group(0))
        qd = False
        if i < n and raw[i] == '"':
            cl = raw.find('"', i + 1)
            if cl != -1:
                val = raw[i + 1 : cl]
                qd = True
                i = cl + 1
            else:
                i += 1
                continue
        else:
            st = i
            while i < n and raw[i] not in _WS:
                i += 1
            val = raw[st:i]
        if fld == "in":
            p = re.sub(r"/+", "/", normalize_text(val).strip("/"))
            if p:
                if cnt >= 8:
                    tr = True
                else:
                    ins.append(p)
                    cnt += 1
            continue
        ts = tokenize(val)
        if not ts:
            continue
        if fld == "tag":
            add(ts, tags)
        elif fld == "title":
            add(ts, titles)
        elif qd and len(ts) >= 2:
            if cnt + len(ts) > 8:
                f = 8 - cnt
                tr = True
                if f >= 2:
                    (nph if is_n else ph).append(ts[:f])
                    cnt = 8
                elif f == 1 and not is_n:
                    pos.append(ts[0])
                    cnt = 8
            else:
                (nph if is_n else ph).append(ts)
                cnt += len(ts)
        else:
            add(ts, neg if is_n else pos)
    hl = [*pos, *titles]
    for p in ph:
        hl.extend(p)
    return {
        "posTerms": pos,
        "negTerms": neg,
        "phrases": ph,
        "negPhrases": nph,
        "tagFilters": tags,
        "titleFilters": titles,
        "inFilters": ins,
        "highlightTokens": hl,
        "truncated": tr,
    }


def _build_h(e: dict[str, Any]) -> list[dict[str, Any]]:
    st: list[tuple[int, str]] = []
    out: list[dict[str, Any]] = []
    t = e.get("t") or ""
    for h in e.get("h") or []:
        tx = h[0] or ""
        hid = h[1] or ""
        lv = h[2] if len(h) > 2 and h[2] is not None else 2
        while st and st[-1][0] >= lv:
            st.pop()
        st.append((lv, tx))
        cr = [t] if t and st[0][1] != t else []
        cr.extend(x[1] for x in st)
        out.append(
            {"text": tx, "id": hid, "pathLabel": " \u203a ".join(cr), "words": _words_at(tx)}
        )
    return out


@dataclass(frozen=True, slots=True)
class _Hit:
    ex: bool
    wi: int
    ci: int
    q: float = 1.0


def _p_hit(ws: list[_W], tok: str, o: dict[str, Any] | None = None) -> _Hit | None:
    b: _Hit | None = None
    for i, w in enumerate(ws):
        if w.word.startswith(tok):
            ex = w.word == tok
            if b is None or (ex and not b.ex) or (ex == b.ex and i == 0 and b.wi > 0):
                b = _Hit(ex, i, w.index, 1.0)
    if b or o is None:
        return b
    if o["st"] and _AZ.fullmatch(tok):
        for i, w in enumerate(ws):
            if stem_match(w.word, tok):
                return _Hit(False, i, w.index, 0.9)
    f = o["fz"].get(tok)
    if f:
        for i, w in enumerate(ws):
            if w.word in f:
                return _Hit(False, i, w.index, 0.5)
    return None


def _ph_off(ws: list[_W], ph: list[str]) -> int:
    pl = len(ph)
    if not pl or len(ws) < pl:
        return -1
    for i in range(len(ws) - pl + 1):
        if all(ws[i + j].word == ph[j] for j in range(pl)):
            return ws[i].index
    return -1


def _g_hit(gs: list[list[_W]], t: str, o: dict[str, Any] | None = None) -> _Hit | None:
    b: _Hit | None = None
    for g in gs:
        h = _p_hit(g, t, o)
        if h and (b is None or (h.ex and not b.ex)):
            b = h
    return b


def _in_ok(u: str, p: str) -> bool:
    if not u.startswith(p):
        return False
    rest = u[len(p) :]
    return p.endswith("/") or rest in ("", ".html", ".htm") or u[len(p) : len(p) + 1] == "/"


def _score(e: dict[str, Any], q: dict[str, Any], o: dict[str, Any]) -> dict[str, Any] | None:
    tw = _words_at(e.get("t") or "")
    hs = _build_h(e)
    kw = [_words_at(x) for x in e.get("k") or []]
    aw = [_words_at(x) for x in e.get("a") or []]
    ww = [_words_at(x) for x in e.get("w") or []]
    bw = _words_at(e.get("b") or "")
    u = str(e.get("u") or "").lower()
    for p in q["inFilters"]:
        if not _in_ok(u, p):
            return None
    for t in q["tagFilters"]:
        if not _g_hit(kw, t):
            return None
    for t in q["titleFilters"]:
        if not _p_hit(tw, t):
            return None
    for nt in q["negTerms"]:
        if (
            _p_hit(tw, nt)
            or _p_hit(bw, nt)
            or _g_hit(kw, nt)
            or _g_hit(aw, nt)
            or _g_hit(ww, nt)
            or any(_p_hit(h["words"], nt) for h in hs)
        ):
            return None
    for np_ in q["negPhrases"]:
        if (
            _ph_off(tw, np_) != -1
            or any(_ph_off(h["words"], np_) != -1 for h in hs)
            or any(_ph_off(w, np_) != -1 for w in aw)
            or any(_ph_off(w, np_) != -1 for w in ww)
            or _ph_off(bw, np_) != -1
        ):
            return None
    sc = 0.0
    ts = 0.0
    fb = -1
    h_sc: dict[int, float] = {}
    for ph in q["phrases"]:
        ok = False
        if _ph_off(tw, ph) != -1:
            ok = True
            sc += 120
            ts += 120
        for j, h in enumerate(hs):
            if _ph_off(h["words"], ph) != -1:
                ok = True
                sc += 65
                h_sc[j] = h_sc.get(j, 0) + 65
        if any(_ph_off(w, ph) != -1 for w in aw):
            ok = True
            sc += 45
        bo = _ph_off(bw, ph)
        if bo != -1:
            ok = True
            sc += 35
            if fb == -1 or bo < fb:
                fb = bo
        if not ok:
            return None
    for tok in q["posTerms"]:
        ok = False
        th = _p_hit(tw, tok, o)
        if th:
            ok = True
            pts = (
                (200 + (20 if th.wi == 0 else 0)) if th.ex else (140 + (15 if th.wi == 0 else 0))
            ) * th.q
            sc += pts
            ts += pts
        bh0 = 0
        for j, h in enumerate(hs):
            hh = _p_hit(h["words"], tok, o)
            if hh:
                ok = True
                pts = (
                    (90 + (10 if hh.wi == 0 else 0)) if hh.ex else (65 + (8 if hh.wi == 0 else 0))
                ) * hh.q
                h_sc[j] = h_sc.get(j, 0) + pts
                if pts > bh0:
                    bh0 = pts
        sc += bh0
        for g, ep, pp in ((kw, 50, 38), (aw, 48, 36), (ww, 42, 32)):
            h2 = _g_hit(g, tok, o)
            if h2:
                ok = True
                sc += (ep if h2.ex else pp) * h2.q
        bh = _p_hit(bw, tok, o)
        if bh:
            ok = True
            sc += (8 if bh.ex else 5) * bh.q
            if fb == -1 or bh.ci < fb:
                fb = bh.ci
        if not ok:
            return None
    if not sc:
        sc += 140 if q["titleFilters"] else 50 if q["tagFilters"] else 10
    d = e.get("d") or 0
    if d > 0:
        sc *= 1 + d * 0.005
    r_h = sorted(h_sc.items(), key=lambda kv: (-kv[1], kv[0]))
    url = e.get("u") or ""
    tu = url
    hl = None
    hp = None
    if r_h and ts == 0:
        th_ = hs[r_h[0][0]]
        if th_["id"]:
            tu = url + "#" + th_["id"]
            hl = th_["text"]
            hp = th_["pathLabel"]
    sh = []
    for j, _ in r_h[:3]:
        x = hs[j]
        if x["id"]:
            sh.append(
                {
                    "label": x["text"],
                    "pathLabel": x["pathLabel"],
                    "id": x["id"],
                    "url": url + "#" + x["id"],
                }
            )
    return {
        "entry": e,
        "url": tu,
        "headingLabel": hl,
        "headingPath": hp,
        "sectionHits": sh,
        "bodyOffset": fb,
        "score": sc,
        "tokens": q["highlightTokens"],
    }


def _all_words(e: dict[str, Any]) -> list[str]:
    ws = [e.get("t") or "", e.get("b") or ""]
    ws += [h[0] or "" for h in e.get("h") or []]
    for key in ("k", "a", "w"):
        ws += list(e.get(key) or [])
    return [w.word for x in ws for w in _words_at(x)]


def search_with_meta(
    entries: list[dict[str, Any]],
    query: str,
    *,
    limit: int = 10,
    fuzzy: bool = True,
    stemming: bool = True,
) -> dict[str, Any]:
    q = parse_query(query)

    def mk(r: list[dict[str, Any]], sg: str | None = None) -> dict[str, Any]:
        return {
            "results": r,
            "truncated": q["truncated"],
            "suggestion": sg,
            "highlightTokens": q["highlightTokens"],
        }

    if not entries or not (
        q["posTerms"] or q["phrases"] or q["tagFilters"] or q["titleFilters"] or q["inFilters"]
    ):
        return mk([])
    o: dict[str, Any] = {"st": stemming, "fz": {}}
    words = sorted({w for e in entries for w in _all_words(e)})
    vocab: set[str] = set()
    for e in entries:
        parts = [e.get("t") or ""] + [h[0] or "" for h in e.get("h") or []]
        for key in ("k", "a", "w"):
            parts += list(e.get(key) or [])
        vocab.update(w.word for x in parts for w in _words_at(x) if _AZ.fullmatch(w.word))
    vs = sorted(vocab)

    def exists(t: str) -> bool:
        return any(
            w.startswith(t) or (stemming and _AZ.fullmatch(t) is not None and stem_match(w, t))
            for w in words
        )

    pos = set(q["posTerms"])
    req = [*q["posTerms"], *q["tagFilters"], *q["titleFilters"]]
    for p in q["phrases"]:
        req.extend(p)
    for t in req:
        if exists(t):
            continue
        if t in pos:
            m = 2 if len(t) >= 8 else 1 if len(t) >= 4 else 0
            v = _near(vs, t, m, 20) if fuzzy and m else []
            if v:
                o["fz"][t] = set(v)
                continue
        sg = None
        if pos:
            ch = False
            out = []
            for x in q["posTerms"]:
                if exists(x):
                    out.append(x)
                    continue
                n = _near(vs, x, 2, 1)
                if n:
                    ch = True
                    out.append(n[0])
                else:
                    out.append(x)
            if ch:
                sg = " ".join(out)
        return mk([], sg)
    res = [h for e in entries if (h := _score(e, q, o)) is not None]
    res.sort(key=lambda r: (-r["score"], len(r["entry"]["u"]), r["entry"]["u"]))
    return mk(res[:limit])


def search_entries(
    entries: list[dict[str, Any]], query: str, *, limit: int = 10
) -> list[dict[str, Any]]:
    return search_with_meta(entries, query, limit=limit)["results"]
