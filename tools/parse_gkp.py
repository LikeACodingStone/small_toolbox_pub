#!/usr/bin/env python3
"""Turn a saved GKP search result page into a list of pickup spots.

usage: parse_gkp.py PAGE.html SPOTS.json
Save the page first: https://www.gk-p.jp/mhcard/?pref=zenkoku
"""
import json
import re
import sys
from html.parser import HTMLParser

PREFS = ("北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 "
         "新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県 京都府 大阪府 兵庫県 奈良県 "
         "和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 福岡県 佐賀県 長崎県 熊本県 "
         "大分県 宮崎県 鹿児島県 沖縄県").split()
PREF = re.compile("|".join(PREFS))
TOWN = re.compile(r"[^\s、。（(【】※：:①②③]{1,10}?[郡市区町村]")
NUMBER = re.compile(r"[0-9０-９一二三四五六七八九十]+\s*(丁目|番|[-－‐−ー‑―]\s*[0-9０-９])|[^0-9０-９\sF第]\s*[0-9０-９]{2,}(?![0-9０-９]*\s*[階F時:：月日])")


class Rows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.in_table, self.cell = [], False, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table" and "table1" in (a.get("class") or ""):
            self.in_table = True
        if not self.in_table:
            return
        if tag == "tr":
            self.rows.append([])
        elif tag == "td":
            self.cell = {"text": "", "links": [], "img": None}
        elif self.cell is not None:
            if tag == "br":
                self.cell["text"] += "\n"
            elif tag == "a" and a.get("href"):
                self.cell["links"].append(a["href"])
            elif tag == "img":
                self.cell["img"] = a.get("src")

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.rows[-1].append(self.cell)
            self.cell = None
        elif tag == "table":
            self.in_table = False

    def handle_data(self, data):
        if self.cell is not None:
            self.cell["text"] += data.replace("\r", "").replace("\n", "")


def lines(cell):
    return [x.strip() for x in cell["text"].split("\n") if x.strip()]


def places(cell, card):
    """Yield (name, address) for each address found in the pickup-place cell."""
    code = int(card[:2]) if card[:2].isdigit() else 0
    name, after_contact = None, False
    for line in lines(cell):
        if "問合せ" in line or "問い合わせ" in line or "問合わせ" in line or "お問合" in line:
            after_contact = True
        if line.startswith(("電話", "TEL", "Tel", "（電話", "FAX", "〒", "※")):
            continue
        line = re.sub(r"^(住所[：:]|〒\s*[0-9０-９]{3}[-－][0-9０-９]{4})\s*", "", line)
        pref = PREF.match(line)
        rest = line[pref.end():] if pref else line
        if TOWN.match(rest) and (NUMBER.search(rest) or pref):
            if not after_contact:
                if not pref and code:
                    yield (name or line, PREFS[code - 1] + line)
                else:
                    yield (name or line, line)
            name = None
        else:
            name = line


def main(page, out):
    parser = Rows()
    with open(page, encoding="utf-8") as f:
        parser.feed(f.read())
    spots, skipped = [], []
    for row in parser.rows:
        if len(row) != 7:
            continue
        town, image, series, issued, place, hours, stock = row
        label = " ".join(lines(town))
        card = (image["img"] or label).rsplit("/", 1)[-1].rsplit(".", 1)[0]
        found = list(places(place, card))
        if not found:
            skipped.append(f"{card} {label}: {' / '.join(lines(place))}")
        for i, (name, address) in enumerate(found):
            spots.append({
                "id": f"{card}#{i}",
                "card": card,
                "town": label,
                "series": series["text"].strip(),
                "place": name,
                "address": address,
                "detail": "\n".join(lines(place)),
                "hours": "\n".join(lines(hours)),
                "stockUrl": (stock["links"] or [""])[0],
            })
    with open(out, "w", encoding="utf-8") as f:
        json.dump(spots, f, ensure_ascii=False, indent=1)
    cards = len({s["card"] for s in spots})
    print(f"rows={sum(len(r) == 7 for r in parser.rows)} cards={cards} spots={len(spots)}")
    print(f"rows without a usable address: {len(skipped)}")
    for s in skipped:
        print("  ", s)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
