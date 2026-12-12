"""Montajul prezentarii: filmare/*.mp4 + voce/NN.wav -> prezentare.mp4 (1080p, subtitrari arse).
Uz: python montaj.py
Fiecare scena = clipurile ei puse cap la cap, taiate sau oprite pe ultimul cadru cat tine vocea (+ o pauza scurta)."""
import os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
F, V, T = (os.path.join(HERE, d) for d in ("filmare", "voce", "montaj"))
# scena de voce -> filmarile ei (filmare/<nume>.mp4), in ordine; "nume:5" = doar primele 5 s
SCENES = {"01": ["00:5", "01"], "02": ["02"], "03": ["03"], "04": ["04"], "05": ["05"], "06": ["06"], "07": ["07"], "08": ["08"]}
PAUSE = 0.6
NORM = ""   # filtru pe voce; v2 il aduce la volumul obisnuit pentru video
FINAL = "prezentare.mp4"
if "v2" in os.sys.argv[1:]:   # prezentarea de 2 minute: vocea ElevenLabs din v2/voce, cadrele filmare/v2-*.mp4
    V, T = os.path.join(HERE, "v2", "voce"), os.path.join(HERE, "v2", "montaj")
    SCENES = {"01": ["v2-titlu:5", "v2-panou"], "02": ["v2-arh"], "03": ["v2-scan:12", "v2-amprenta"],
              "04": ["v2-dif:9", "v2-live"], "05": ["v2-studio", "v2-fp"], "06": ["v2-final"]}
    NORM, FINAL = "loudnorm=I=-16:TP=-1.5:LRA=11,", "prezentare-2min.mp4"


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                capture_output=True, text=True, check=True).stdout)


def has_audio(p):
    return bool(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", p],
                               capture_output=True, text=True).stdout.strip())


def chunks(text, limit=64):
    """Bucati de subtitrare: propozitii, iar cele lungi taiate la virgula."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+", text):
        while len(s) > limit:
            cut = max((m.end() for m in re.finditer(r",\s", s[:limit + 1])), default=0) or s.rfind(" ", 0, limit)
            out.append(s[:cut].strip(" ,")); s = s[cut:].strip()
        if s:
            out.append(s)
    return out


def ass_time(t):
    return "%d:%02d:%05.2f" % (t // 3600, t % 3600 // 60, t % 60)


def subtitles(text, total, path):
    parts = chunks(text)
    w = [len(p) + 8 for p in parts]            # +8: pauza dintre propozitii conteaza si ea
    t, lines = 0.0, []
    for p, x in zip(parts, w):
        d = total * x / sum(w)
        lines.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + d)},S,,0,0,0,,{p}")
        t += d
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
            "Style: S,Arial,46,&H00FFFFFF,&H00000000,&H99000000,1,3,14,0,2,160,160,60\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    open(path, "w", encoding="utf-8").write(head + "\n".join(lines) + "\n")


def scene(n, clips):
    voice = os.path.join(V, n + ".wav")
    total = dur(voice) + PAUSE
    srcs = [os.path.join(F, c.split(":")[0] + ".mp4") for c in clips]
    cut = [c.split(":")[1] if ":" in c else None for c in clips]
    subtitles(open(os.path.join(V, n + ".txt"), encoding="utf-8").read(), dur(voice), os.path.join(T, n + ".ass"))
    ins = sum((["-i", s] for s in srcs), [])
    trims = "".join(f"[{i}:v]" + (f"trim=0:{c},setpts=PTS-STARTPTS" if c else "null") + f"[s{i}];" for i, c in enumerate(cut))
    cat = trims + "".join(f"[s{i}]" for i in range(len(srcs))) + f"concat=n={len(srcs)}:v=1:a=0[c];"
    # tpad: daca filmarea e mai scurta decat vocea, ramane pe ultimul cadru; -t taie ce e in plus
    vf = cat + f"[c]fps=30,scale=1920:1080,setsar=1,tpad=stop_mode=clone:stop_duration={total:.2f},subtitles={n}.ass[v]"
    out = os.path.join(T, n + ".mp4")
    k = len(srcs)
    if all(has_audio(x) for x in srcs):   # muzica filmarii ramane, incet, sub voce
        au = "".join(f"[{i}:a]" for i in range(k)) + f"concat=n={k}:v=0:a=1,aresample=48000,volume=0.22,apad[m];" \
             f"[{k}:a]aresample=48000,apad[vo];[m][vo]amix=inputs=2:duration=longest:normalize=0[a]"
    else:
        au = f"[{k}:a]{NORM}apad,aresample=48000[a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-i", voice, "-filter_complex",
                    vf + ";" + au, "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
                    "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", out],
                   check=True, cwd=T)   # cwd: filtrul subtitles primeste un nume simplu (caile Windows cu ':' il incurca)
    return out


def main():
    os.makedirs(T, exist_ok=True)
    parts = [scene(n, c) for n, c in SCENES.items() if all(os.path.exists(os.path.join(F, x.split(":")[0] + ".mp4")) for x in c)
             or print("sar scena", n, "(lipseste filmarea)")]
    lst = os.path.join(T, "list.txt")
    open(lst, "w", encoding="utf-8").write("".join(f"file '{p.replace(os.sep, '/')}'\n" for p in parts))
    final = os.path.join(HERE, FINAL)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    "-movflags", "+faststart", final], check=True)
    print(final, round(dur(final), 1), "s")


if __name__ == "__main__":
    assert chunks("Unu, doi trei. " + "a" * 30 + ", " + "b" * 40 + ".") == ["Unu, doi trei.", "a" * 30, "b" * 40 + "."]
    main()
