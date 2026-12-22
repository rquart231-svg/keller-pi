"""Liest den Vermerk der Zweitprüfung aus der PR-Beschreibung und setzt den Commit-Status „Zweitprüfung“.

  Zweitprüfung: bestanden @<Commit>          -> success (nur für genau diesen Commit)
  Zweitprüfung: nicht bestanden @<Commit>    -> failure
  sonst (offen, fehlt, anderer Commit, widersprüchliche Zeilen, Zusätze in der Zeile) -> pending
Beschreibung und Commit werden frisch von GitHub geholt, nicht aus dem Ereignis: Der jüngste Stand zählt."""
import json
import os
import re
import subprocess

KONTEXT = "Zweitprüfung"
TEXT = {"success": "Bestanden für diesen Commit", "failure": "Nicht bestanden, siehe PR-Beschreibung",
        "pending": "Steht für diesen Commit noch aus"}


def status(body, head):
    text = re.sub(r"<!--.*?(-->|\Z)", "", body or "", flags=re.S)
    text = re.sub(r"[*_`]", "", text).lower()                       # Hervorhebungen zählen nicht
    lines = [m.strip() for m in re.findall(r"^\W*zweitprüfung:(.*)$", text, re.M)]
    marks = [re.fullmatch(r"(nicht\s+)?bestanden\s*@([0-9a-f]{7,40})\.?", ln) for ln in lines]
    here = [m for m in marks if m and head.startswith(m[2])]
    if any(m[1] for m in here):
        return "failure"
    return "success" if here and len(here) == len(lines) else "pending"     # jede widersprüchliche Zeile verhindert Grün


def gh(*args):
    return json.loads(subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE, text=True).stdout)


def main():
    repo = os.environ["REPO"]
    pr = gh(f"repos/{repo}/pulls/{os.environ['PR']}")
    head = pr["head"]["sha"]
    state = status(pr["body"], head)
    gh(f"repos/{repo}/statuses/{head}", "-f", f"state={state}", "-f", f"context={KONTEXT}", "-f", f"description={TEXT[state]}")
    print(f"{KONTEXT} für {head[:7]}: {state}")


if __name__ == "__main__":
    main()
