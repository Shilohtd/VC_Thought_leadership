"""Check Grok's X handles against the handles member firms link from their own team and bio pages.

Inputs: x_intake/handles.csv (Grok) and data/people_links.csv (firm sites; X rows whose handle matches the person's name).
Writes x_intake/handles_reconciled.csv with a status per handle:
  confirmed       Grok's handle is the one the firm's site links for that person
  site_only       the firm's site links this person's handle; Grok did not list it (add it)
  conflict        the firm's site links a different handle for the same person
  grok_only       Grok's handle, not on the firm's site (not wrong, just unconfirmed)
Usage: python3 collect/reconcile_handles.py
"""
import csv, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, ROOT


def norm_person(p):
    return re.sub(r"[^a-z]", "", (p or "").lower())


def main():
    grok = list(csv.DictReader(open(os.path.join(ROOT, "x_intake", "handles.csv"), encoding="utf-8-sig")))
    site = [r for r in csv.DictReader(open(os.path.join(DATA, "people_links.csv"))) if r["kind"] == "x" and r.get("name_match") == "yes"]
    site_by = {}
    for r in site:
        site_by.setdefault((r["firm"], norm_person(r["person"])), set()).add(r["value"].lower())
    site_handles = {r["value"].lower(): r for r in site}
    out, seen = [], set()
    for g in grok:
        h = g["handle"].lstrip("@").lower()
        key = (g["firm"], norm_person(g["person"]))
        s = site_by.get(key, set())
        if h in site_handles:
            status, ev = "confirmed", site_handles[h]["evidence"]
        elif s:
            status, ev = "conflict", "firm site links @" + ", @".join(sorted(s))
        else:
            status, ev = "grok_only", g.get("evidence", "")
        out.append({"firm": g["firm"], "person": g["person"], "handle": h, "role": g.get("role", ""), "status": status, "evidence": ev})
        seen.add(h)
    for h, r in site_handles.items():
        if h not in seen:
            out.append({"firm": r["firm"], "person": r["person"], "handle": h, "role": "", "status": "site_only", "evidence": r["evidence"]})
    out.sort(key=lambda r: (r["firm"], r["status"], r["person"]))
    with open(os.path.join(ROOT, "x_intake", "handles_reconciled.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["firm", "person", "handle", "role", "status", "evidence"])
        w.writeheader()
        w.writerows(out)
    from collections import Counter
    print(Counter(r["status"] for r in out))


if __name__ == "__main__":
    main()
