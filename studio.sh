#!/bin/bash
# Uz: ./studio.sh                 -> procesează ce e în studio/input/
#     ./studio.sh LINK_YOUTUBE    -> descarcă piesa și o procesează
#     ./studio.sh --start 1:43    -> tu alegi unde începe refrenul
set -e
cd "$(dirname "$(realpath "$0")")/studio"  # realpath: merge și apelat prin link-ul `studio` din PATH
if [ ! -x ../.venv/bin/python ]; then
  echo "Prima rulare: instalez dependențele (durează câteva minute)..."
  python3 -m venv ../.venv
  ../.venv/bin/pip install -q -r requirements.txt
fi
../.venv/bin/python run.py "$@"
case " $* " in *" -h "*|*" --help "*) exit 0 ;; esac
out="$(ls -td output/*/ | head -1)"
open "$out"
# Prezintă hook-ul: clipul vertical dacă există, altfel doar audio.
if [ -f "$out/ugc.mp4" ]; then open "$out/ugc.mp4"; else open "$out/hook.wav"; fi
