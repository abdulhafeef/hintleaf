"""Independent judgments. Keep the original academic set for development."""

import os
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from hintleaf.storage.indexer import refresh
from hintleaf.storage.ranked import ranked_search

# One record per document key, with optional competing body text.
DOCUMENTS = {
    "join": "SQL Join Algorithms",
    "cost": "SQL Query Cost Estimation",
    "acid": "DB Transactions and ACID",
    "consistent": "Distributed DB Consistency",
    "paging": "OS Demand Paging",
    "frames": "OS Page Replacement Policies",
    "mutex": "Dining Philosophers and Mutex Locks",
    "process": "Process Scheduling Round Robin",
    "net": "CN TCP Congestion Control",
    "ip": "IPv6 Address Allocation",
    "dns": "DNS Cache Expiry",
    "http": "HTTP Status Codes 404 and 503",
    "syntax": "Compiler Syntax Analysis",
    "lex": "Compiler Lexical Analysis",
    "grammar": "Context Free Grammar Examples",
    "dfa": "DFA State Minimization",
    "linear": "ML Linear Regression",
    "logit": "ML Logistic Regression",
    "metrics": "AI Classification Precision and Recall",
    "vision": "AI Computer Vision Lab",
    "c": "C Pointer Arithmetic",
    "cpp": "C++ Pointer Ownership",
    "cs": "C# Memory Management",
    "r": "R Statistical Inference",
    "lab1": "CS301 Lab 1 Arrays",
    "lab10": "CS301 Lab 10 Graphs",
    "exam": "CS302 IA 2 Syllabus",
    "exam2": "CS302 IA 1 Syllabus",
    "kn": "ಕನ್ನಡ ವ್ಯಾಕರಣ ಪರಿಚಯ",
    "poems": "ಕನ್ನಡ ಕವಿತೆಗಳು",
    "notes": "ಕನ್ನಡ Python ತರಗತಿ",
    "db": "ಕನ್ನಡ DB ಕೈಪಿಡಿ",
    "bus": "Bengaluru Bus Pass Renewal",
    "train": "Bengaluru Train Tickets",
    "bill": "Electricity Bill April 2026",
    "march": "Electricity Bill March 2026",
    "rent": "Apartment Rental Agreement",
    "deposit": "Apartment Security Deposit",
    "travel": "Summer Travel Checklist",
    "visa": "Passport Renewal Checklist",
    "bake": "Banana Bread Recipe",
    "bread": "Whole Wheat Bread Recipe",
    "repair": "Laptop Battery Replacement",
    "power": "Laptop Battery Health",
    "invoice": "Printer Repair Invoice",
    "purchase": "Printer Purchase Invoice",
    "meal": "Weekly Meal Plan",
    "calendar": "Weekly Study Plan",
    "repeat": "Practice Practice Session",
    "seminar": "Research Seminar Schedule",
    "alternate": "Research Seminar Schedule",
    "appendix": "Appendix A",
    "reference": "Technical References",
}
# A relevance label is a set, not a required ordering among equally useful files.
LABELS = """
SQL join algorithms|join
join SQL|join
sql cost|cost
estimation query|cost
ACID DB|acid
Transactions ACID|acid
DB consistency|consistent
consistency distributed|consistent
OS paging|paging
demand PAGING|paging
replacement OS|frames
page policies|frames
mutex dining|mutex
philosophers locks|mutex
Round-Robin|process
Scheduling Process|process
CN congestion|net
TCP control|net
allocation IPv6|ip
IPv6 address|ip
DNS CACHE|dns
expiry dns|dns
HTTP 404|http
503 status|http
syntax compiler|syntax
COMPILER ANALYSIS|syntax lex
Lexical analysis|lex
compiler lexical|lex
context-free grammar|grammar
Examples Grammar|grammar
state minimization|dfa
DFA state|dfa
linear ML|linear
ML Regression|linear logit
logistic regression|logit
ML logistic|logit
AI precision|metrics
Recall Classification|metrics
Computer Vision|vision
vision lab ai|vision
C pointer|c
arithmetic C|c
C++ pointer|cpp
ownership C++|cpp
C# management|cs
memory c#|cs
inference R|r
R statistical|r
CS301 Lab 1|lab1
arrays cs301|lab1
CS301 Lab 10|lab10
graphs CS301|lab10
IA 2|exam
CS302 syllabus|exam exam2
IA 1|exam2
1 syllabus|exam2
ಕನ್ನಡ ವ್ಯಾಕರಣ|kn
ಪರಿಚಯ ಕನ್ನಡ|kn
ಕವಿತೆಗಳು|poems
ಕನ್ನಡ ಕವಿತೆಗಳು|poems
Python ಕನ್ನಡ|notes
ತರಗತಿ Python|notes
DB ಕನ್ನಡ|db
ಕೈಪಿಡಿ|db
pass renewal|bus
Bengaluru BUS|bus
train tickets|train
Bengaluru tickets|train
April electricity|bill
bill 2026|bill march
March Bill|march
2026 March|march
rental agreement|rent
agreement apartment|rent
security deposit|deposit
deposit apartment|deposit
Summer checklist|travel
travel checklist|travel
passport renewal|visa
checklist renewal|visa
banana recipe|bake
bread recipe|bread bake
wheat bread|bread
whole recipe|bread
battery replacement|repair
replacement laptop|repair
battery health|power
laptop battery|repair power
printer invoice|invoice purchase
repair invoice|invoice
purchase printer|purchase
invoice purchase|purchase
meal plan|meal
weekly plan|meal calendar
study weekly|calendar
plan study|calendar
Practice Practice|repeat
session practice|repeat
Research Seminar Schedule|seminar alternate
schedule research|seminar alternate
SQL optimiz|
C++ arithmetic|
April 2025|
ಕನ್ನಡ Java|
DNS renewal|
IA 3|
Lab 100|
whole banana|
Invoice printer cloud|
Practices Practices|
CS304|
Vision OS|
"""


def evaluate(root: Path) -> None:
    keys = {}
    for i, (key, heading) in enumerate(DOCUMENTS.items()):
        name = f"notes-{i}.md"
        if key == "appendix":
            name = "SQL Join Algorithms.md"
        elif key == "reference":
            name = "Bengaluru Bus Pass Renewal.md"
        keys[name] = key
        body = {
            "appendix": "Battery replacement " * 12,
            "reference": "ML Logistic Regression " * 10,
            "exam": "IA 1 first semester",
            "power": "Laptop battery replacement parts",
        }.get(key, "Reading material.")
        (root / name).write_text(
            f"# Collection\n## {heading}\n{body}", encoding="utf-8"
        )
    refresh(root, content=True)
    for scope in ("heading", "combined"):
        ranks = []
        p3 = []
        absent = []
        refs = snippets = returned = 0
        for line in LABELS.strip().splitlines():
            query, label = line.split("|")
            relevant = set(label.split())
            hits = ranked_search(query, scope=scope, limit=len(keys)).hits
            found = [keys[h.file.name] for h in hits]
            if not relevant:
                absent.append(bool(hits))
                if hits:
                    print(scope, "absent hit", query, found[:3])
                continue
            rank = next((i for i, k in enumerate(found, 1) if k in relevant), 0)
            ranks.append(rank)
            p3.append(len(relevant.intersection(found[:3])) / 3)
            if rank != 1:
                print(scope, "weak", query, "rank", rank, found[:3])
            for hit, key in zip(hits, found, strict=True):
                if key in relevant:
                    returned += 1
                    refs += int(
                        hit.line == 2
                        and hit.hierarchy == ("Collection", DOCUMENTS[key])
                    )
                    snippets += int(
                        bool(hit.excerpts) and hit.excerpts[0][1] == DOCUMENTS[key]
                    )
        print(
            scope,
            "positive",
            len(ranks),
            "first",
            ranks.count(1),
            "top3",
            sum(0 < r <= 3 for r in ranks),
            "MRR",
            mean(1 / r if r else 0 for r in ranks),
            "P@3",
            mean(p3),
            "absent",
            len(absent),
            "false",
            sum(absent),
            "relevant retrieved",
            returned,
            "references",
            refs,
            "excerpts",
            snippets,
        )


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        os.environ["HINTLEAF_INDEX"] = str(Path(temp) / "index.db")
        root = Path(temp) / "collection"
        root.mkdir()
        evaluate(root)
