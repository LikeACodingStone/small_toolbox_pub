#!/usr/bin/env python3
"""Sharpen neighbourhood-level spots by finding the facility by name in OpenStreetMap.

usage: refine.py SPOTS.json CACHE.json [LIMIT]
Rewrites SPOTS.json in place. Run after geocode.py. Safe to re-run.
A match is accepted only if its name agrees and it lies near the address point.
Data (c) OpenStreetMap contributors, ODbL.
"""
import json
import math
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

API = "https://nominatim.openstreetmap.org/search?"
MAX_METRES = 6000  # a rural "area" point can be a few km from the building


# Too common to identify one building on their own.
GENERIC = {"観光案内所", "無印良品"}
BRANCH = ("庁舎", "支所", "出張所")


def right_branch(full, found):
    """A branch office must not be matched to the main city or town hall."""
    return all(word not in full or word in found for word in BRANCH)


def clean(name):
    """Remove weekday labels, list numbers, bracketed notes and floor numbers."""
    n = unicodedata.normalize("NFKC", name)
    n = re.sub(r"【.*?】|\(.*?\)|\[.*?\]|「|」|『|』|^[①-⑳・●■◆※\d.]+", " ", n)
    n = re.sub(r"(地下)?\d+(階|F).*$", "", n)
    return " ".join(n.split())


def variants(name):
    full = clean(name)
    out = [full]
    if "内" in full:  # "Xセンター内 Y案内所": try the building, then the desk
        out += [p.strip() for p in full.split("内", 1)]
    out += full.split(" ")
    seen = []
    for v in out:
        if len(v) >= 4 and v not in GENERIC and v not in seen:
            seen.append(v)
    return seen[:3]


def key(text):
    t = unicodedata.normalize("NFKC", text).replace("ヶ", "ケ")
    return re.sub(r"[\s・\-「」()\"']|道の駅", "", t)


def names_agree(wanted, found):
    a, b = key(wanted), key(found)
    if len(a) < 3 or len(b) < 3:
        return False
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    # Partial matches must cover most of the longer name, or "町役場" would match anything.
    return short in long and len(short) >= 5 and len(short) >= 0.6 * len(long)


def metres(lat1, lon1, lat2, lon2):
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return 6371000 * math.hypot(x, math.radians(lat2 - lat1))


def search(query, lat, lon):
    d = 0.08
    params = {"q": query, "format": "jsonv2", "limit": 5, "countrycodes": "jp",
              "namedetails": 1, "accept-language": "ja", "bounded": 1,
              "viewbox": f"{lon - d},{lat + d},{lon + d},{lat - d}"}
    req = urllib.request.Request(API + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "manhole-card-spot-locator/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def pick(query, hits, lat, lon):
    for h in hits:
        kind, sub = h.get("category"), h.get("type")
        if kind in ("boundary", "place") or (kind == "highway" and sub not in ("services", "rest_area")):
            continue
        names = list((h.get("namedetails") or {}).values()) + [h.get("name") or ""]
        hlat, hlon = float(h["lat"]), float(h["lon"])
        if metres(lat, lon, hlat, hlon) <= MAX_METRES and any(names_agree(query, n) for n in names):
            return {"lat": hlat, "lon": hlon, "match": h.get("name") or names[0]}
    return None


def main(path, cache_path, limit=None):
    with open(path, encoding="utf-8") as f:
        spots = json.load(f)
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    todo = [s for s in spots if s["level"] in ("area", "block")][:int(limit) if limit else None]
    fixed, failures = [], 0
    for n, s in enumerate(todo, 1):
        for query in variants(s["place"]):
            k = f"{query}|{s['lat']:.4f},{s['lon']:.4f}"
            if k not in cache:
                time.sleep(1.1)  # the service allows at most one request per second
                try:
                    cache[k] = pick(query, search(query, s["lat"], s["lon"]), s["lat"], s["lon"])
                    failures = 0
                except Exception as e:
                    print("request failed:", e, flush=True)
                    failures += 1
                    if failures >= 3:
                        sys.exit("The service is refusing requests; stopping.")
                    time.sleep(30)
                    continue
                with open(cache_path, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
            if cache[k] and right_branch(clean(s["place"]), cache[k]["match"]):
                fixed.append((s, cache[k]))
                break
        if n % 25 == 0:
            print(f"{n}/{len(todo)} checked, {len(fixed)} found", flush=True)
    for s, hit in fixed:
        moved = metres(s["lat"], s["lon"], hit["lat"], hit["lon"])
        print(f"{s['place']} -> {hit['match']} (moved {moved:.0f} m)")
        s.update(lat=hit["lat"], lon=hit["lon"], match=hit["match"], level="facility")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(spots, f, ensure_ascii=False, separators=(",", ":"))
    print(f"checked={len(todo)} found={len(fixed)}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
