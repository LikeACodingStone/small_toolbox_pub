#!/usr/bin/env python3
"""Add coordinates to parsed spots with the GSI address search.

usage: geocode.py SPOTS_IN.json SPOTS_OUT.json CACHE.json
Safe to re-run: answers are kept in CACHE.json.
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

API = "https://msearch.gsi.go.jp/address-search/AddressSearch?q="


def query_for(address):
    """Drop building names and floor numbers, which the search cannot use."""
    a = unicodedata.normalize("NFKC", address)
    a = re.sub(r"(?<=\d)[‐−ー―–—]+(?=\d)", "-", a)
    a = re.sub(r"^(\S{2,4}[都道府県])\s+", r"\1", a)
    a = re.split(r"[\s(、,【※「]", a)[0]
    a = re.sub(r"\d+(階|F).*$", "", a)
    # Keep everything up to the last number: "北8条西3丁目" must not be cut after the 8.
    m = re.match(r"(.*\d(?:丁目|番地|番|号)?)", a)
    return (m.group(1) if m else a).rstrip("-の")


def level(title):
    """How fine the match is: exact (house number), block (chome) or area."""
    t = unicodedata.normalize("NFKC", title)
    if re.search(r"(番地?|号|\d)$", t):
        return "exact"
    if t.endswith("丁目"):
        return "block"
    return "area"


def lookup(q):
    url = API + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": "address-lookup-script"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # network hiccup: wait and retry
            print("retry", q, e, flush=True)
            time.sleep(5 * (attempt + 1))
    return None


def main(src, dst, cache_path):
    with open(src, encoding="utf-8") as f:
        spots = json.load(f)
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    queries = sorted({query_for(s["address"]) for s in spots} - set(cache))
    print(f"{len(queries)} addresses to look up", flush=True)
    for n, q in enumerate(queries, 1):
        found = lookup(q)
        if found is not None:
            pref = re.match(r"北海道|東京都|京都府|大阪府|.{2,3}県", q)
            hits = [h for h in found
                    if not pref or h["properties"]["title"].startswith(pref.group())]
            if hits:
                lon, lat = hits[0]["geometry"]["coordinates"]
                title = hits[0]["properties"]["title"]
                cache[q] = {"lat": lat, "lon": lon, "match": title, "level": level(title)}
            else:
                cache[q] = None
        if n % 50 == 0 or n == len(queries):
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
            print(f"{n}/{len(queries)}", flush=True)
        time.sleep(0.6)

    out, missing = [], []
    for s in spots:
        hit = cache.get(query_for(s["address"]))
        if hit:
            out.append({**s, **hit})
        else:
            missing.append(s)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    counts = {k: sum(s["level"] == k for s in out) for k in ("exact", "block", "area")}
    print(f"located={len(out)} {counts} missing={len(missing)}")
    for s in missing:
        print("  ", s["card"], s["address"])


if __name__ == "__main__":
    main(*sys.argv[1:4])
