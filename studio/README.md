# Studio de conținut (MVP)

```bash
python3 -m venv .venv && .venv/bin/pip install -r studio/requirements.txt
export ANTHROPIC_API_KEY=...        # pentru descrieri
cd studio && ../.venv/bin/python test_studio.py   # self-check pe date sintetice
```

Pune în `studio/input/` câte **un** fișier din fiecare:

| fișier | ce e |
|---|---|
| `*.mp3/.wav/.m4a/.flac` | piesa |
| `*.lrc` sau `*.txt` | versurile (`.lrc` cu `[mm:ss.xx]` dă sincron real în clipul UGC) |
| `*.mp4/.mov` | video brut (orice format, se decupează 9:16) |
| `*.jpg/.png` | coperta |
| `postari.txt` | 3-5 postări vechi ale artistului, separate de o linie `---` |

Apoi `./studio.sh` din rădăcina repo-ului (sau `cd studio && ../.venv/bin/python run.py`) → `studio/output/<piesă>/`:
`hook.wav`, `hook_sped_up.wav`, `hook_slowed_reverb.wav`, `canvas.mp4`, `ugc.mp4`, `slide_N.jpg`, `descrieri.md/json`.

Fiecare etapă merge și singură: `hook.py`, `variants.py`, `canvas.py`, `carousel.py`, `ugc.py`, `captions.py` (vezi docstring-ul din capul fișierului).

Link YouTube: `./studio.sh "LINK"` (descarcă în `input/`, piesa veche se mută în `input/vechi/`).
Refren ales manual: `./studio.sh --start 1:43`.

Video: barele negre/albe arse în imagine se scot automat, crop-ul 9:16 se centrează pe fața artistului
(YuNet, `models/`), upscale Lanczos + sharpen. Audio: toate fișierele `hook*.wav` la -14 LUFS, vârf max -1 dBFS.

Calibrare hook: completează `refrene.txt` (unde începe refrenul în 3-4 piese), rulează `python calibrate.py`
și pune în `hook.py` greutățile `W_ENERGY, W_ONSET, W_REPEAT` pe care le recomandă.
