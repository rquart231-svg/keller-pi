"""Prüft den Vermerk "Zweitprüfung: bestanden @<Commit>" in der PR-Beschreibung (Umgebung: BODY, HEAD)."""
import os
import re
import sys


def ok(body, head):
    marks = re.findall(r"^\W*Zweitprüfung:\W*bestanden\W*@([0-9a-f]{7,40})\b", body or "", re.M)
    return any(head.startswith(m) for m in marks)


if __name__ == "__main__":
    if ok(os.environ.get("BODY"), os.environ["HEAD"]):
        print("Zweitprüfung für diesen Stand liegt vor.")
    else:
        sys.exit(f"Keine bestandene Zweitprüfung für {os.environ['HEAD'][:7]} in der PR-Beschreibung (siehe CLAUDE.md).")
