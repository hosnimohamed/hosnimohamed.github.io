#!/usr/bin/env python3
"""Refresh _data/scholar.json from the public Google Scholar profile page.

Google has no official API and sometimes blocks automated visits. When that
happens the last good numbers are kept. The script only fails (so GitHub sends
an email) once the numbers are more than 30 days old.
"""
import datetime
import difflib
import html
import json
import pathlib
import re
import sys
import unicodedata
import urllib.request

PROFILE = "https://scholar.google.com/citations?user=Cd2fxdoAAAAJ&hl=en"
NAME = "Mohamed Hosni"
FILE = pathlib.Path(__file__).resolve().parent.parent / "_data" / "scholar.json"


def read_profile():
    """The profile page shows at most 100 papers at a time."""
    pages = []
    while not pages or pages[-1].count('<tr class="gsc_a_tr">') == 100:
        request = urllib.request.Request(f"{PROFILE}&pagesize=100&cstart={100 * len(pages)}",
                                         headers={"User-Agent": "Mozilla/5.0 (compatible; profile-citation-check)"})
        with urllib.request.urlopen(request, timeout=30) as response:
            pages.append(response.read().decode("utf-8", "replace"))
    return pages


def totals(page):
    """All-time citations, h-index and i10-index."""
    name = re.search(r'id="gsc_prf_in">([^<]+)<', page)
    cells = re.findall(r'class="gsc_rsb_std">(\d+)<', page)
    # 3 rows (citations, h, i10) of 2 columns (all time, recent)
    if not name or name.group(1).strip() != NAME or len(cells) != 6:
        raise ValueError("Google Scholar did not show the expected profile page")
    return {"citations": int(cells[0]), "h_index": int(cells[2]), "i10_index": int(cells[4])}


def letters(title):
    title = unicodedata.normalize("NFKD", html.unescape(title)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", title)


def paper_citations(page, publications):
    """{paper id: [citations, number of its "cited by" page]} for the papers in publications.yml."""
    profile = {}
    for row in re.findall(r'<tr class="gsc_a_tr">.*?</tr>', page, flags=re.S):
        title = re.search(r'class="gsc_a_at">(.*?)</a>', row, flags=re.S)
        cited = re.search(r'cites=([\d,]+)" class="gsc_a_ac[^"]*">(\d+)<', row)
        if title:
            key, value = letters(title.group(1)), [int(cited.group(2)), cited.group(1)] if cited else [0, ""]
            profile[key] = max(value, profile.get(key, value))
    if not profile:
        raise ValueError("Google Scholar did not show the list of papers")
    papers = {}
    for block in re.split(r"^(?=- id: )", publications, flags=re.M)[1:]:
        title = re.search(r"^  title: (.*)$", block, flags=re.M)
        title = letters(title.group(1)) if title else ""
        same = [title] if title in profile else difflib.get_close_matches(title, profile, 1, 0.9)
        if same and profile[same[0]][0]:
            papers[block.split(maxsplit=3)[2]] = profile[same[0]]
    return papers


def check(new, old):
    """Keep the old numbers when the new ones look wrong."""
    for data in (old, new):
        data["sum"] = sum(paper[0] for paper in data.get("papers", {}).values())
    for key in ("citations", "sum"):
        if new[key] < old[key] * 0.8:
            raise ValueError(f"{key} fell from {old[key]} to {new[key]}, numbers kept")
    del old["sum"], new["sum"]


def to_text(data):
    """JSON with one line for each paper."""
    papers = ",\n".join(f"    {json.dumps(key)}: {json.dumps(value)}" for key, value in data["papers"].items())
    top = json.dumps({key: value for key, value in data.items() if key != "papers"}, indent=2)
    return top[:-2] + ',\n  "papers": {\n' + papers + "\n  }\n}\n"


def main():
    old = json.loads(FILE.read_text(encoding="utf-8"))
    today = datetime.date.today()
    age = (today - datetime.date.fromisoformat(old["updated"])).days
    try:
        pages = read_profile()
        new = {**totals(pages[0]), "updated": today.isoformat(),
               "papers": paper_citations("".join(pages), FILE.with_name("publications.yml").read_text(encoding="utf-8"))}
        check(new, old)
    except (OSError, ValueError) as error:
        print(f"::warning::Kept the numbers from {old['updated']}: {error}")
        return 1 if age > 30 else 0

    changed = any(new[key] != old.get(key) for key in new if key != "updated")
    if changed or age >= 7:  # refresh the date weekly even if nothing changed
        FILE.write_text(to_text(new), encoding="utf-8")
    print("changed" if changed else "no change", {**new, "papers": len(new["papers"])})
    return 0


if __name__ == "__main__":
    sys.exit(main())
