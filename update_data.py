#!/usr/bin/env python3
"""Scrape ipowatch.in and write data.json for the IPO GMP Tracker.

Run by GitHub Actions every 30 minutes (see .github/workflows/update-ipo-data.yml).
If the scrape fails or looks wrong, data.json is left untouched.
"""
import datetime as dt
import json
import pathlib
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

BASE = "https://ipowatch.in"
GMP_URL = BASE + "/ipo-grey-market-premium-latest-ipo-gmp/"
OUT = pathlib.Path(__file__).resolve().parent / "data.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; IPOTrackerBot/1.0; personal use)"}
MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
HOLIDAYS = {"2026-12-25"}  # NSE/BSE closed days used only to estimate missing dates
ALIASES = {  # site spelling -> name already used in the app (keeps saved applications linked)
    "sillverton industries": "Silverton Industries",
    "appl containers": "APPL Containers",
}
KEEP_DAYS_AFTER_LISTING = 21

D = r"(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})"


def norm(n):
    return re.sub(r"[^a-z0-9]+", " ", n.lower()).strip()


def num(s):
    return float(s.replace(",", ""))


def iso(d, m, y):
    return f"{int(y):04d}-{MON[m]:02d}-{int(d):02d}"


def flat(html):
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return soup, re.sub(r"\s+", " ", soup.get_text(" "))


def fetch(url):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return r.text


def next_days(start_iso, n):
    d = dt.date.fromisoformat(start_iso)
    while n:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in HOLIDAYS:
            n -= 1
    return d.isoformat()


CARD = re.compile(
    r"^(?P<name>.+?)\s+\d{1,2} [A-Z][a-z]{2}\s*-\s*\d{1,2} [A-Z][a-z]{2}\s+"
    r"(?P<type>Mainboard|NSE Emerge|BSE SME|SME)\s*(?P<status>Open|Closed|Upcoming)\s+"
    r"GMP\s*(?P<sign>[+\-\u2212\u2013]?)\s*(?:\u20b9\s*(?P<gmp>[\d,.]+)|\u20b9?\s*-)"
    r"(?:.*?Price Band\s*\u20b9\s*(?P<pb>[\d,.]+))?"
)


def parse_card(text):
    m = CARD.match(re.sub(r"\s+", " ", text).strip())
    if not m:
        return None
    g = num(m.group("gmp")) if m.group("gmp") else 0.0
    if m.group("sign") in ("-", "\u2212", "\u2013"):
        g = -g
    return {"name": m.group("name").strip(), "t": "Main" if m.group("type") == "Mainboard" else "SME",
            "status": m.group("status"), "gmp": g,
            "pb": num(m.group("pb")) if m.group("pb") else None}


def parse_detail(t, kind):
    """t = whitespace-normalised page text. Returns dict (missing keys = not found)."""
    out = {}
    m = re.search(r"IPO Date (%s) to (%s)" % (D, D), t)
    if m:
        g = re.findall(D, m.group(0))
        out["open"], out["close"] = iso(*g[0]), iso(*g[1])
    m = re.search(r"Price Band \u20b9\s*([\d,.]+)(?: - \u20b9\s*([\d,.]+))?", t)
    if m:
        out["lo"] = num(m.group(1))
        out["hi"] = num(m.group(2)) if m.group(2) else out["lo"]
    m = re.search(r"Total Issue Size Approx ([\d,.]+) Cr", t) or re.search(r"Issue Size ([\d,.]+) Cr", t)
    if m:
        out["size"] = num(m.group(1))
    lot = re.search(r"Lot Size ([\d,]+) Shares", t)
    mn = re.search(r"Individual investors \(Retail\) \(Min\) (\d+) ([\d,]+)", t)
    if kind == "SME" and mn:
        out["lot"] = int(num(mn.group(2)))          # minimum application, e.g. 2 lots
    elif lot and int(num(lot.group(1))) > 0:
        out["lot"] = int(num(lot.group(1)))
    m = re.search(D + r" Basis of Allotment", t)
    if m:
        out["allot"] = iso(*m.groups())
    m = re.search(r"Listing Date " + D, t)
    if m:
        out["list"] = iso(*m.groups())
    m = re.search(r"Subscription ([\d.]+)\s*x", t)
    if m and float(m.group(1)) > 0:
        out["sub"] = float(m.group(1))
    return out


def parse_listings(soup):
    """Listed IPO performance table -> {normalised name: list price}."""
    res = {}
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=re.compile(r"/ipo/.+-ipo-details"))
        cells = [re.sub(r"\s+", " ", c.get_text(" ")).strip() for c in tr.find_all("td")]
        if not a or len(cells) < 4:
            continue
        m = re.search(r"\u20b9\s*([\d,.]+)", cells[3])
        if m:
            res[norm(a.get_text(" "))] = num(m.group(1))
    return res


def main():
    old = {}
    if OUT.exists():
        try:
            prev = json.loads(OUT.read_text(encoding="utf-8"))
            old = {norm(x["n"]): x for x in prev.get("ipos", [])}
        except Exception:
            prev = {}
    else:
        prev = {}

    soup, _ = flat(fetch(GMP_URL))
    cards, seen = [], set()
    for a in soup.find_all("a", href=re.compile(r"/[a-z0-9-]+-ipo-details/?$")):
        c = parse_card(a.get_text(" "))
        url = a["href"] if a["href"].startswith("http") else BASE + a["href"]
        if c and url not in seen:
            seen.add(url)
            c["url"] = url
            cards.append(c)
    listed = parse_listings(soup)
    print(f"{len(cards)} IPOs on GMP page, {len(listed)} listing rows")
    if len(cards) < 5:
        sys.exit("Too few IPOs parsed; leaving data.json unchanged")

    ipos = {}
    for c in cards:
        name = ALIASES.get(norm(c["name"]), c["name"])
        prior = old.get(norm(name)) or {}
        try:
            time.sleep(1)
            _, t = flat(fetch(c["url"]))
            d = parse_detail(t, c["t"])
        except Exception as e:
            print("detail failed:", c["name"], e)
            d = {}
        rec = {k: prior.get(k) for k in ("lo", "hi", "lot", "size", "open", "close", "allot", "list")}
        rec.update({k: v for k, v in d.items() if k != "sub"})
        if rec.get("hi") is None and c.get("pb"):
            rec["hi"] = c["pb"]
        if rec.get("lo") is None and rec.get("hi") is not None:
            rec["lo"] = rec["hi"]
        if rec.get("lo") is None or rec.get("hi") is None or not rec.get("open") or not rec.get("close"):
            print("skipping (no price band or dates yet):", name)
            continue
        est = []
        if not rec.get("allot"):
            rec["allot"] = next_days(rec["close"], 1); est.append("allot")
        if not rec.get("list"):
            rec["list"] = next_days(rec["close"], 3); est.append("list")
        hist = list(prior.get("hist") or [])
        if not hist or hist[-1] != c["gmp"]:
            hist.append(c["gmp"])
        rec.update({
            "n": name, "t": c["t"], "size": rec.get("size") or 0, "lot": rec.get("lot"),
            "gmp": c["gmp"], "hist": hist[-14:],
            "sub": {"r": None, "q": None, "n": None, "t": d["sub"]} if d.get("sub") else prior.get("sub"),
        })
        notes = []
        if est:
            notes.append("Dates estimated.")
        if rec["lot"] is None:
            notes.append("Lot size not announced yet.")
        if c["t"] == "SME" and rec["lot"]:
            notes.append("SME: lot is the minimum application (2 lots).")
        if notes:
            rec["note"] = " ".join(notes)
        if prior.get("listPrice") is not None:
            rec["listPrice"] = prior["listPrice"]
        ipos[norm(name)] = {k: rec[k] for k in
            ("n", "t", "lo", "hi", "lot", "size", "open", "close", "allot", "list", "gmp", "hist", "sub", "note", "listPrice") if k in rec}

    today = dt.date.today()
    for k, v in old.items():                      # keep recently listed IPOs (holdings need them)
        if k not in ipos:
            try:
                if (today - dt.date.fromisoformat(v["list"])).days <= KEEP_DAYS_AFTER_LISTING:
                    ipos[k] = v
            except Exception:
                pass
    for k, price in listed.items():
        for key, v in ipos.items():
            if key == k or key.startswith(k) or k.startswith(key):
                v["listPrice"] = price

    result = sorted(ipos.values(), key=lambda x: (x["open"], x["n"]))
    now = dt.datetime.now(dt.timezone.utc)
    same = prev.get("ipos") == result
    try:
        fresh = (now - dt.datetime.fromisoformat(prev["ts"].replace("Z", "+00:00"))).total_seconds() < 6 * 3600
    except Exception:
        fresh = False
    if same and fresh:
        print("No changes")
        return
    ist = now + dt.timedelta(hours=5, minutes=30)
    OUT.write_text(json.dumps({"updated": ist.strftime("%d %b %Y, %H:%M IST"),
                               "ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "ipos": result},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(result)} IPOs")


if __name__ == "__main__":
    main()
