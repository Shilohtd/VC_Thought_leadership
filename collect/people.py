"""Build data/people.csv (person, firm) from the member monitor's team-page snapshots.

Reads the newest snapshots/sites/<date>/<slug>/team.txt in the NVCA_NON_MEMBER_MONITOR repo (member_monitor/),
keeps lines shaped like a personal name, and drops common page words. Used to spot member people in press
headlines and podcast titles. Usage: python3 collect/people.py /path/to/NVCA_NON_MEMBER_MONITOR
"""
import csv, glob, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, members, slug

NAME = re.compile(r"^(?:Dr\.? )?([A-Z][a-zA-Z'’.-]+(?: [A-Z]\.)?(?: (?:van |de |von |da |del |di |le )?[A-Z][a-zA-Z'’-]+){1,2})(?:,? (?:MD|PhD|M\.D\.|Ph\.D\.|CFA|JD))?$")
BAD = set("""about team our people portfolio companies company contact news blog home investors investor operators partners partner
venture ventures capital fund funds core growth seed early stage advisors advisor board directors leadership founders founder
stories podcasts insights perspectives careers jobs privacy policy terms legal cookie cookies login sign subscribe menu close
read more learn view all back next previous search filter linkedin twitter email managing general principal associate analyst
operations platform finance marketing talent legal investment investments life sciences health healthcare technology enterprise
consumer climate energy fintech software security data office san francisco new york boston palo alto menlo park los angeles
chief executive officer president vice director head senior global north america europe asia israel india london""".split())


def main():
    repo = sys.argv[1]
    days = sorted(glob.glob(os.path.join(repo, "member_monitor", "snapshots", "sites", "20*")))
    base = days[-1]
    rows = set()
    for m in members():
        p = os.path.join(base, slug(m["firm"]), "team.txt")
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8", errors="ignore"):
            line = line.strip()
            mm = NAME.match(line)
            if not mm:
                continue
            name = mm.group(1)
            toks = [t.lower().strip(".") for t in name.split()]
            if any(t in BAD for t in toks) or len(name) > 40:
                continue
            rows.add((name, m["firm"]))
    with open(os.path.join(DATA, "people.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["person", "firm"])
        for r in sorted(rows):
            w.writerow(r)
    print(len(rows), "people from", os.path.basename(base))


if __name__ == "__main__":
    main()
