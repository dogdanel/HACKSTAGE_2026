"""Vocea prezentarii: ia textul de la „**Voce:**” din fiecare scena din scenariu.md si il citeste cu Piper.
Uz: python voce.py            -> voce/NN.wav si voce/NN.txt (textul, pentru subtitrari)
Piper: PIPER_DIR (implicit ../../tools/piper), cu piper/piper.exe si voices/ro_RO-mihai-medium.onnx.
Pentru alta voce (ex. Higgsfield) inlocuiesti doar fisierele voce/NN.wav: montajul se potriveste singur."""
import os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PIPER = os.environ.get("PIPER_DIR", os.path.join(HERE, "..", "..", "tools", "piper"))
VOICE = os.environ.get("PIPER_VOICE", "ro_RO-mihai-medium")


def scenes(md):
    """[(NN, text)] din blocurile '## NN. ...' care au un paragraf **Voce:**."""
    out = []
    for m in re.finditer(r"^## (\d\d)\..*?\*\*Voce:\*\*\s*\n(.+?)(?=\n## |\n---|\Z)", md, re.S | re.M):
        out.append((m.group(1), " ".join(m.group(2).split())))
    return out


def main():
    md = open(os.path.join(HERE, "scenariu.md"), encoding="utf-8").read()
    os.makedirs(os.path.join(HERE, "voce"), exist_ok=True)
    want = sys.argv[1:]
    for n, text in scenes(md):
        if want and n not in want:
            continue
        wav = os.path.join(HERE, "voce", n + ".wav")
        open(os.path.join(HERE, "voce", n + ".txt"), "w", encoding="utf-8").write(text)
        subprocess.run([os.path.join(PIPER, "piper", "piper.exe"), "-m", os.path.join(PIPER, "voices", VOICE + ".onnx"),
                        "-f", wav, "--sentence_silence", "0.35", "--length_scale", "1.05"],
                       input=text.encode("utf-8"), check=True, capture_output=True)
        print(n, wav)


if __name__ == "__main__":
    assert len(scenes("## 01. A\n\n**Voce:**\nUnu doi.\n\n## 02. B\n\n**Imagine:** x\n")) == 1   # self-check: scenele fara voce se sar
    main()
