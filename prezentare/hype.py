"""Varianta energica a prezentarii (stil reclama strigata, taieturi rapide): -> prezentare-hype.mp4
Uz: python hype.py            (cere filmare/*.mp4 facute de filmeaza.mjs si scene_studio.py, plus Piper)
Fiecare BATAIE = o replica de voce + 1-4 cadre care impart durata replicii.
Cadre: ("card", "TEXT", stil) sau ("clip", fisier, start_s, (cx, cy) unde loveste zoom-ul, zoom_final).
Vocea: hype/knox/NN.mp3 (Higgsfield, ElevenLabs v4, vocea Knox, cu [shouting]) daca exista, altfel Piper."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
F, W = os.path.join(HERE, "filmare"), os.path.join(HERE, "hype")
PIPER = os.environ.get("PIPER_DIR", os.path.join(HERE, "..", "..", "tools", "piper"))
STUDIO = os.path.join(F, "studio-lucru")
MUSIC = os.environ.get("HYPE_MUSIC", "")   # hook_sped_up.wav din studio/output (muzica de sub voce); gol = fara
FPS = 30
# stiluri de card: fundal, text
ST = {"n": ("0x0f0f0f", "white"), "g": ("0xb7a985", "0x0f0f0f"), "a": ("white", "0x0f0f0f"), "r": ("0xe5566f", "white")}

BEATS = [
    ("Ești artist?", [("card", "EȘTI\nARTIST?", "n")]),
    ("Ai scos o piesă nouă?", [("card", "AI SCOS\nO PIESĂ?", "g")]),
    ("Și acum? Clipuri! Radio! Fani!", [("card", "ȘI ACUM?", "a"), ("card", "CLIPURI!", "n"), ("card", "RADIO!", "g"), ("card", "FANI!", "r")]),
    ("Stai liniștit. Ai nevoie de Hub pentru Artiști!", [("card", "HUB\nPENTRU\nARTIȘTI", "a")]),
    ("Studio! Îi dai piesa. Găsește singur hook-ul!", [("card", "STUDIO!", "g"), ("clip", "studio-lucru/02a.mp4", 0.5, (0.85, 0.5), 1.6)]),
    ("Cincisprezece secunde. Tăiate pe bătaie. Gata de TikTok!", [("clip", "studio-lucru/02b.mp4", 1.0, (0.5, 0.4), 1.25), ("clip", "studio-lucru/02b.mp4", 8.0, (0.5, 0.5), 1.4)]),
    ("Sped up! Slowed! Canvas! Dintr-o singură comandă!", [("card", "SPED UP!", "r"), ("card", "SLOWED!", "n"), ("clip", "03.mp4", 0.5, (0.15, 0.5), 1.3)]),
    ("Amprenta! Aproape nouă sute de radiouri. Ascultate non stop!", [("card", "AMPRENTA!", "g"), ("card", "≈ 900\nRADIOURI", "n"), ("clip", "04.mp4", 1.0, (0.7, 0.45), 1.5)]),
    ("Plus zece televiziuni muzicale!", [("card", "+10 TV!", "r")]),
    ("Piesa ta intră în eter? O prindem! Cu tot cu secunda!", [("clip", "04.mp4", 2.5, (0.1, 0.3), 1.7), ("clip", "04.mp4", 9.0, (0.88, 0.3), 1.6)]),
    ("Uite harta! Unde s-a auzit! Toată România!", [("clip", "04.mp4", 16.0, (0.86, 0.6), 1.9)]),
    ("Și un telefon vechi devine senzor!", [("card", "TELEFON VECHI\n=\nSENZOR", "a"), ("clip", "06.mp4", 3.0, (0.62, 0.28), 2.2)]),
    ("Ascultă sala. Douăsprezece secunde. Recunoaște piesa. Bum!", [("clip", "06.mp4", 10.0, (0.88, 0.62), 2.0), ("card", "BUM!", "r")]),
    ("Fan Pulse! O sută șaizeci și nouă de comentarii, citite în câteva secunde!", [("card", "FAN\nPULSE!", "g"), ("clip", "07.mp4", 4.5, (0.25, 0.45), 1.5)]),
    ("Ce iubesc fanii? Ce critică? Afli tot!", [("clip", "07.mp4", 6.0, (0.7, 0.5), 1.7)]),
    ("Clipuri! Difuzări! Fani! Pentru aceeași piesă!", [("card", "CLIPURI!", "n"), ("card", "DIFUZĂRI!", "g"), ("card", "FANI!", "r"), ("clip", "08.mp4", 5.0, (0.5, 0.5), 1.15)]),
    ("Hub pentru Artiști. Muzica ta, peste tot!", [("card", "HUB PENTRU\nARTIȘTI", "g")]),
]


def ff(*a, cwd=None):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True, cwd=cwd)


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True, check=True).stdout)


def voice(i, text):
    """Piper mai rapid, apoi putin mai sus si mai apasat (Piper nu poate striga: asta e maximul lui)."""
    raw, out = os.path.join(W, f"v{i:02d}_raw.wav"), os.path.join(W, "voce", f"{i:02d}.wav")
    if "--pastreaza-vocea" in sys.argv and os.path.exists(out):
        return out
    hf = os.path.join(W, "knox", f"{i:02d}.mp3")   # vocea Higgsfield (ElevenLabs v4, Knox, [shouting]), daca exista
    if os.path.exists(hf):
        ff("-i", hf, "-af", "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,"
           "areverse,highpass=f=90,acompressor=threshold=-24dB:ratio=6:attack=3:release=60:makeup=4,asoftclip=type=tanh:threshold=0.8,"
           "aecho=0.8:0.35:30:0.12,aresample=48000,loudnorm=I=-11:TP=-1:LRA=5", out)
        return out
    subprocess.run([os.path.join(PIPER, "piper", "piper.exe"), "-m", os.path.join(PIPER, "voices", "ro_RO-mihai-medium.onnx"),
                    "-f", raw, "--length_scale", "0.86", "--sentence_silence", "0.12"],
                   input=text.encode("utf-8"), check=True, capture_output=True)
    ff("-i", raw, "-af", "asetrate=22050*1.07,aresample=48000,acompressor=threshold=-20dB:ratio=4:attack=5:release=80,"
       "aecho=0.8:0.4:35:0.18,loudnorm=I=-14:TP=-1.5", out)
    return out


def card(text, style, d, out, shake):
    bg, fg = ST[style]
    lines = text.split("\n")
    size = int(min(280, 1500 / (0.5 * max(len(l) for l in lines)), 760 / len(lines)))
    tf = os.path.join(W, "t.txt"); open(tf, "w", encoding="utf-8", newline="\n").write(text)   # fara \r: drawtext l-ar lua drept rand nou
    z = "1.0+0.12*on/%d" % max(1, int(d * FPS))            # lovitura de zoom pe toata durata
    jit = ",crop=1920:1080:x='40+28*sin(n*2.3)':y='22+18*cos(n*1.9)'" if shake else ",scale=1920:1080"
    ff("-f", "lavfi", "-i", f"color=c={bg}:s=2000x1125:r={FPS}:d={d:.3f}", "-vf",
       f"drawtext=fontfile=impact.ttf:textfile=t.txt:fontsize={size}:fontcolor={fg}:text_align=C:x=(w-tw)/2:y=(h-th)/2:line_spacing={size // 10},"
       f"zoompan=z='{z}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=2000x1125:fps={FPS}{jit},"
       "fade=t=in:st=0:d=0.08:color=white,format=yuv420p", "-t", f"{d:.3f}", "-c:v", "libx264", "-crf", "18", out, cwd=W)


def clip(src, start, focus, zmax, d, out):
    cx, cy = focus
    n = max(1, int(d * FPS))
    ff("-ss", f"{start}", "-t", f"{d:.3f}", "-i", os.path.join(F, src), "-vf",
       f"fps={FPS},scale=1920:1080,zoompan=z='1+({zmax}-1)*min(1,(on/{n})*1.6)':x='(iw-iw/zoom)*{cx}':y='(ih-ih/zoom)*{cy}':d=1:s=1920x1080:fps={FPS},"
       "fade=t=in:st=0:d=0.06:color=white,format=yuv420p", "-an", "-t", f"{d:.3f}", "-c:v", "libx264", "-crf", "18", out)


def boom(path):
    """Bubuitura scurta generata (fara drepturi de autor): ton care coboara + zgomot."""
    ff("-f", "lavfi", "-i", "aevalsrc='0.9*sin(2*PI*(45+140*exp(-18*t))*t)*exp(-7*t)+0.25*(random(0)-0.5)*exp(-30*t)':s=48000:d=0.6",
       "-af", "pan=stereo|c0=c0|c1=c0", path)


def main():
    os.makedirs(os.path.join(W, "voce"), exist_ok=True)
    shutil_font = os.path.join(W, "impact.ttf")
    if not os.path.exists(shutil_font):
        import shutil; shutil.copy("C:/Windows/Fonts/impact.ttf", shutil_font)
    segs, vparts, t = [], [], 0.0
    for i, (text, shots) in enumerate(BEATS):
        v = voice(i, text)
        L = dur(v) + 0.12
        each = L / len(shots)
        for j, s in enumerate(shots):
            out = os.path.join(W, f"s{i:02d}_{j}.mp4")
            if s[0] == "card":
                card(s[1], s[2], each, out, shake=s[2] in "rg")
            else:
                clip(s[1], s[2], s[3], s[4], each, out)
            segs.append(out)
        vparts.append((v, L))
        t += L
    lst = os.path.join(W, "segs.txt")
    open(lst, "w", encoding="utf-8").write("".join(f"file '{p.replace(os.sep, '/')}'\n" for p in segs))
    ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", os.path.join(W, "video.mp4"))
    # vocea + o bubuitura la fiecare replica, pe aceeasi axa de timp
    b = os.path.join(W, "boom.wav"); boom(b)
    ins, flt, k = [], [], 0
    pos = 0.0
    for v, L in vparts:
        ins += ["-i", v, "-i", b]
        ms = int(pos * 1000)
        flt.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{k}];"
                   f"[{k + 1}:a]volume=0.55,adelay={ms}|{ms}[b{k}]")
        k += 2; pos += L
    mix = "".join(f"[v{i}][b{i}]" for i in range(0, k, 2))
    graph = ";".join(flt) + f";{mix}amix=inputs={k}:normalize=0:duration=longest,atrim=0:{pos:.3f}[fg]"
    if MUSIC:
        ins += ["-stream_loop", "-1", "-i", MUSIC]
        graph += (f";[{k}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{pos:.3f},volume=0.5[m0];"
                  "[fg]asplit[fg1][key];[m0][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=250[md];"
                  "[fg1][md]amix=inputs=2:normalize=0,alimiter=limit=0.95[a]")
    else:
        graph += ";[fg]alimiter=limit=0.95[a]"
    ff(*ins, "-filter_complex", graph, "-map", "[a]", "-c:a", "pcm_s16le", os.path.join(W, "audio.wav"))
    final = os.path.join(HERE, "prezentare-hype.mp4")
    ff("-i", os.path.join(W, "video.mp4"), "-i", os.path.join(W, "audio.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
       "-shortest", "-movflags", "+faststart", final)
    print(final, round(dur(final), 1), "s,", len(segs), "cadre")


if __name__ == "__main__":
    assert all(s[0] in ("card", "clip") and (s[0] == "clip" or s[2] in ST) for _, sh in BEATS for s in sh)   # self-check lista
    main()
