"""Etapa 4: descrieri în stilul artistului. Uz: python captions.py versuri.txt postari.txt
postari.txt: 3-5 postări vechi, separate de o linie cu ---"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import anthropic
from pydantic import BaseModel

MODEL = "claude-opus-5-5"

SYSTEM = """Ești social media managerul unui artist. Scrii EXACT în vocea lui, copiind din postările lui vechi:
limba și amestecul de limbi, slang-ul, majusculele/minusculele, lungimea frazelor, punctuația, emoji-urile
(aceleași, la fel de des) și felul în care folosește hashtag-urile. Nu inventa detalii despre piesă
care nu reies din versuri. Nu pune hashtag-uri în textele descrierilor; ele merg separat."""


class Captions(BaseModel):
    tiktok: str  # scurtă, un rând
    instagram: str  # medie, 2-4 rânduri
    youtube: str  # descriptivă, un paragraf sau două
    hashtags: list[str]


def write_captions(lyrics, posts):
    examples = "\n\n".join(f"<postare>\n{p.strip()}\n</postare>" for p in posts.split("\n---\n") if p.strip())
    prompt = (f"Postări vechi ale artistului:\n{examples}\n\nVersurile piesei noi:\n<versuri>\n{lyrics}\n</versuri>\n\n"
              "Scrie 3 descrieri pentru piesa nouă: scurtă pentru TikTok, medie pentru Instagram, descriptivă "
              "pentru YouTube, plus 8-15 hashtag-uri relevante (cu #).")
    if not os.environ.get("ANTHROPIC_API_KEY") and shutil.which("claude"):
        return via_claude_code(prompt)
    resp = anthropic.Anthropic().beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",  # dacă modelul refuză, API-ul reîncearcă automat pe un model de rezervă
        output_config={"effort": "medium"},
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_format=Captions,
    )
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        raise RuntimeError(f"LLM-ul nu a returnat descrieri (stop_reason={resp.stop_reason})")
    return resp.parsed_output


def via_claude_code(prompt):
    """Ocol fără credite API: folosește CLI-ul Claude Code (abonamentul tău).
    shortcut: merge doar pe mașina unde ești logat în Claude Code; pe server treci la cheie API."""
    out = subprocess.run(
        ["claude", "-p", "--model", MODEL, "--output-format", "json", "--tools", "",
         "--setting-sources", "",  # fără hook-urile/pluginurile tale, să nu intre în text
         "--system-prompt", SYSTEM, "--json-schema", json.dumps(Captions.model_json_schema())],
        input=prompt, capture_output=True, text=True, timeout=180,
    )
    data = json.loads(out.stdout or "{}")
    if out.returncode or data.get("is_error") or not data.get("structured_output"):
        raise RuntimeError(f"claude -p a eșuat: {data.get('result') or out.stderr[:300]}")
    return Captions.model_validate(data["structured_output"])


def to_markdown(c: Captions):
    return (f"## TikTok\n{c.tiktok}\n\n## Instagram\n{c.instagram}\n\n## YouTube\n{c.youtube}\n\n"
            f"## Hashtag-uri\n{' '.join(c.hashtags)}\n")


if __name__ == "__main__":
    c = write_captions(Path(sys.argv[1]).read_text(encoding="utf-8"), Path(sys.argv[2]).read_text(encoding="utf-8"))
    print(json.dumps(c.model_dump(), ensure_ascii=False, indent=2))
