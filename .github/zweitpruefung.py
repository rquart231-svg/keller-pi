"""Liest den Vermerk der Zweitprüfung aus der PR-Beschreibung und setzt den Commit-Status „Zweitprüfung“.

  Zweitprüfung: bestanden @<Commit>          -> success (nur für genau diesen Commit)
  Zweitprüfung: nicht bestanden @<Commit>    -> failure
  sonst (offen, fehlt, anderer Commit)       -> pending
Beschreibung und Commit werden frisch von GitHub geholt, nicht aus dem Ereignis: Der jüngste Stand zählt."""
import json
import os
import re
import subprocess

KONTEXT = "Zweitprüfung"
TEXT = {"success": "Bestanden für diesen Commit", "failure": "Nicht bestanden, siehe PR-Beschreibung",
        "pending": "Steht für diesen Commit noch aus"}


def status(body, head):
    found = [bool(nein) for nein, sha in
             re.findall(r"^\W*Zweitprüfung:\W*(nicht\s+)?bestanden\W*@([0-9a-f]{7,40})\b", body or "", re.M)
             if head.startswith(sha)]
    if not found:
        return "pending"
    return "failure" if any(found) else "success"      # im Zweifel gilt das Nein


def gh(*args):
    return json.loads(subprocess.run(["gh", "api", *args], check=True, capture_output=True, text=True).stdout)


def main():
    repo = os.environ["REPO"]
    pr = gh(f"repos/{repo}/pulls/{os.environ['PR']}")
    head = pr["head"]["sha"]
    state = status(pr["body"], head)
    gh(f"repos/{repo}/statuses/{head}", "-f", f"state={state}", "-f", f"context={KONTEXT}", "-f", f"description={TEXT[state]}")
    print(f"{KONTEXT} für {head[:7]}: {state}")


if __name__ == "__main__":
    main()
