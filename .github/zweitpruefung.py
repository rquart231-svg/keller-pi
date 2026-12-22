"""Liest den Vermerk der Zweitprüfung aus der PR-Beschreibung und setzt den Commit-Status „Zweitprüfung“.

  Zweitprüfung: bestanden @<Commit>          -> success (nur für genau diesen Commit)
  Zweitprüfung: nicht bestanden @<Commit>    -> failure
  sonst (offen, fehlt, anderer Commit, mehrere Vermerke, Zusätze in der Zeile,
  „nicht bestanden“ irgendwo im Text)       -> pending
Beschreibung und Commit werden frisch von GitHub geholt, nicht aus dem Ereignis: Der jüngste Stand zählt."""
import json
import os
import re
import subprocess
import unicodedata

KONTEXT = "Zweitprüfung"
TEXT = {"success": "Bestanden für diesen Commit", "failure": "Nicht bestanden, siehe PR-Beschreibung",
        "pending": "Steht für diesen Commit noch aus"}


def status(body, head):
    raw = unicodedata.normalize("NFC", body or "").lower()
    alles = re.sub(r"[*_`~]", "", raw)                              # Hervorhebungen zählen nicht
    # Ein Nein zählt überall, auch in Kommentaren oder anders geschrieben.
    if any(head.startswith(sha) for sha in re.findall(r"nicht\s+bestanden\W*@\W*([0-9a-f]{7,40})\b", alles)):
        return "failure"
    if re.search(r"nicht\s+bestanden|zweitprüfung\W*(offen|durchgefallen|ausstehend)", alles):
        return "pending"
    # Ein Ja zählt nur als einziger Vermerk, sichtbar und allein in seiner Zeile.
    if len(re.findall(r"zweitprüfung\s*:", alles)) != 1:
        return "pending"
    sichtbar = re.sub(r"<!--.*?(-->|\Z)|^\s*(```|~~~).*?(^\s*\2|\Z)", "", raw, flags=re.S | re.M)
    ja = re.search(r"^[*_]*zweitprüfung:[*_ ]*bestanden *@([0-9a-f]{7,40})[*_]*\.?\s*$", sichtbar, re.M)
    return "success" if ja and head.startswith(ja[1]) else "pending"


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
