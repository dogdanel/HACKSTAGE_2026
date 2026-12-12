"""Compune scenele Studio (02, 03) din ce a produs studio/run.py -> filmare/02.mp4, filmare/03.mp4 (cu muzica piesei).
Uz: python scene_studio.py <folderul din studio/output/<piesa>> <piesa.mp3>"""
import json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
F = os.path.join(HERE, "filmare")
GOLD, MUTED = "0xb7a985", "0xc4c4c4"


def run(*a, cwd):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True, cwd=cwd)


def main(out, song):
    work = os.path.join(F, "studio-lucru"); os.makedirs(work, exist_ok=True)
    shutil.copy("C:/Windows/Fonts/arialbd.ttf", os.path.join(work, "b.ttf"))   # drawtext cu nume simplu: caile Windows cu ':' il incurca
    hook = json.load(open(os.path.join(out, "hook.json")))
    s, L = hook["start"], hook["length"]
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", song],
                                 capture_output=True, text=True, check=True).stdout)
    x0, x1 = 160 + int(1600 * s / total), 160 + int(1600 * (s + L) / total)
    mm = lambda t: f"{int(t // 60)}\\:{int(t % 60):02d}"
    txt = lambda t, x, y, size, col: f"drawtext=fontfile=b.ttf:text='{t}':x={x}:y={y}:fontsize={size}:fontcolor={col}"
    # 02a: toata piesa ca forma de unda, fereastra hook-ului aurie; se aude hook-ul
    run("-ss", str(s), "-t", "9", "-i", song, "-f", "lavfi", "-i", "color=c=0x0f0f0f:s=1920x1080:r=30:d=9",
        "-i", song, "-filter_complex",
        "[2:a]aformat=channel_layouts=mono,showwavespic=s=1600x360:colors=0x5a5a5a[w];"
        f"[1:v][w]overlay=160:420,drawbox=x={x0}:y=400:w={x1 - x0}:h=400:color={GOLD}@0.35:t=fill,"
        f"drawbox=x={x0}:y=400:w={x1 - x0}:h=400:color={GOLD}:t=4,"
        + txt("HOOK GĂSIT AUTOMAT", 160, 180, 84, "white") + ","
        + txt(f"{mm(s)} - {mm(s + L)} · {hook['tempo']:.0f} BPM · tăiat pe bătaie", 160, 290, 44, GOLD) + ","
        + txt("Habar n-ai tu · Nicole Cherry feat. Grasu XXL", 160, 860, 36, MUTED) + "[v];"
        "[0:a]afade=t=in:d=0.5,aresample=48000[a]",
        "-map", "[v]", "-map", "[a]", "-t", "9", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "02a.mp4", cwd=work)
    # 02b: clipul UGC vertical, pe fundalul lui estompat, cu sunetul lui
    ugc = os.path.join(out, "ugc.mp4")
    run("-i", ugc, "-filter_complex",
        "[0:v]split[a][b];[a]scale=1920:-2,crop=1920:1080,boxblur=30,eq=brightness=-0.25[bg];[b]scale=-2:1000[fg];"
        "[bg][fg]overlay=(W-w)/2:40," + txt("CLIP UGC 9\\:16", 80, 80, 52, "white") + ","
        + txt("pentru TikTok și Reels", 80, 150, 36, GOLD) + "[v];[0:a]aresample=48000[a]",
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "02b.mp4", cwd=work)
    with open(os.path.join(work, "l2.txt"), "w") as f:
        f.write("file '02a.mp4'\nfile '02b.mp4'\n")
    run("-f", "concat", "-i", "l2.txt", "-c", "copy", os.path.join(F, "02.mp4"), cwd=work)
    # 03: Canvas in stanga, lista variantelor in dreapta; se aud sped up apoi slowed reverb
    canvas = os.path.join(out, "canvas.mp4")
    items = ["hook_sped_up.wav", "hook_slowed_reverb.wav", "canvas.mp4 · bucla de 8 s", "ugc.mp4 · clipul vertical", "toate la -14 LUFS"]
    lines = ",".join(txt(t.replace(":", "\\:"), 780, 380 + i * 84, 46, "white" if i < 4 else GOLD) for i, t in enumerate(items))
    run("-stream_loop", "2", "-i", canvas, "-i", os.path.join(out, "hook_sped_up.wav"), "-i", os.path.join(out, "hook_slowed_reverb.wav"),
        "-f", "lavfi", "-i", "color=c=0x0f0f0f:s=1920x1080:r=30:d=16", "-filter_complex",
        "[0:v]scale=-2:960,fps=30[c];[3:v][c]overlay=120:60," + txt("DIN ACELAȘI HOOK", 780, 200, 72, "white") + "," + lines + "[v];"
        "[1:a]atrim=0:7.5,afade=t=out:st=7:d=0.5[x];[2:a]atrim=0:8.5,afade=t=in:d=0.4[y];[x][y]concat=n=2:v=0:a=1,aresample=48000[a]",
        "-map", "[v]", "-map", "[a]", "-t", "16", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac",
        os.path.join(F, "03.mp4"), cwd=work)
    print("gata: filmare/02.mp4, filmare/03.mp4")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
