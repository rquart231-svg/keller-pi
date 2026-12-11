#!/bin/sh
# Symbol-Teilschrift fuer das Dashboard bauen: Noto Color Emoji (SIL OFL 1.1) laden und auf die im Dashboard genutzten Symbole zuschneiden
set -e
mkdir -p /tmp/emo && cd /tmp/emo
[ -s NotoColorEmoji.ttf ] || curl -sSfL -o NotoColorEmoji.ttf https://raw.githubusercontent.com/googlefonts/noto-emoji/main/2D/fonts/NotoColorEmoji.ttf
ls -l NotoColorEmoji.ttf
# genutzte Zeichen aus allen Web-Dateien sammeln (Symbole ab U+2300 und Emoji-Block)
python3 - <<'PY' > cps.txt
import re, glob
pat = re.compile(r"[⌀-⯿\U0001F000-\U0001FAFF]")
s = set()
for f in glob.glob("/home/pi/keller-pi/web/static/*.js") + glob.glob("/home/pi/keller-pi/web/static/*.html") + glob.glob("/home/pi/keller-pi/web/*.py") + glob.glob("/home/pi/keller-pi/config/*.yaml"):
    s.update(pat.findall(open(f, encoding="utf-8").read()))
s.add("️")
print(",".join(f"U+{ord(c):04X}" for c in sorted(s)))
PY
wc -c cps.txt
export U=$(cat cps.txt); docker run --rm -e U -v /tmp/emo:/w -w /w python:3.12-slim sh -c "pip install -q --disable-pip-version-check fonttools >/dev/null 2>&1 && pyftsubset NotoColorEmoji.ttf --unicodes=\$U --output-file=kp-emoji.ttf --no-hinting --layout-features='*' && python -c \"from fontTools.ttLib import TTFont; f=TTFont('kp-emoji.ttf'); print(sorted(f.keys()))\""
cp kp-emoji.ttf ~/keller-pi/web/static/kp-emoji.ttf && ls -l ~/keller-pi/web/static/kp-emoji.ttf
echo "Danach in web/static/index.html die unicode-range (Inhalt von /tmp/emo/cps.txt) und ?v= der Schrift anpassen."
