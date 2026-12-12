"""Unde se aude un post: coordonatele din radio-browser, altfel orasul din nume sau judetul (state).
Posturile fara loc (retele nationale, doar online) raman fara punct pe harta."""
import re, unicodedata

# shortcut: coordonate aproximative (centrul orasului, ~1 km), suficiente pentru un punct pe harta tarii
ORASE = {
    "bucuresti": (44.43, 26.10), "bucharest": (44.43, 26.10), "cluj": (46.77, 23.59), "timisoara": (45.75, 21.23),
    "iasi": (47.16, 27.59), "constanta": (44.18, 28.63), "craiova": (44.32, 23.80), "brasov": (45.66, 25.61),
    "galati": (45.44, 28.05), "ploiesti": (44.94, 26.02), "oradea": (47.07, 21.92), "braila": (45.27, 27.96),
    "arad": (46.18, 21.31), "pitesti": (44.86, 24.87), "sibiu": (45.79, 24.15), "bacau": (46.57, 26.91),
    "targu mures": (46.54, 24.56), "baia mare": (47.66, 23.58), "buzau": (45.15, 26.82), "botosani": (47.75, 26.67),
    "satu mare": (47.79, 22.89), "ramnicu valcea": (45.10, 24.37), "valcea": (45.10, 24.37),
    "drobeta": (44.63, 22.66), "turnu severin": (44.63, 22.66), "suceava": (47.65, 26.26), "piatra neamt": (46.93, 26.37),
    "targu jiu": (45.04, 23.27), "targoviste": (44.93, 25.46), "focsani": (45.70, 27.18), "bistrita": (47.13, 24.49),
    "resita": (45.30, 21.89), "tulcea": (45.18, 28.80), "slatina": (44.43, 24.37), "calarasi": (44.20, 27.33),
    "alba iulia": (46.07, 23.57), "giurgiu": (43.90, 25.97), "deva": (45.88, 22.90), "hunedoara": (45.75, 22.90),
    "zalau": (47.19, 23.06), "sfantu gheorghe": (45.86, 25.79), "barlad": (46.23, 27.67), "vaslui": (46.64, 27.73),
    "alexandria": (43.97, 25.33), "slobozia": (44.56, 27.36), "miercurea ciuc": (46.36, 25.80), "onesti": (46.25, 26.76),
    "pascani": (47.25, 26.72), "sighet": (47.93, 23.89), "medias": (46.16, 24.35), "turda": (46.57, 23.78),
    "odorheiu secuiesc": (46.30, 25.30), "mangalia": (43.82, 28.58), "petrosani": (45.41, 23.37), "fagaras": (45.84, 24.97),
}
JUDETE = {
    "mures": "targu mures", "harghita": "miercurea ciuc", "timis": "timisoara", "covasna": "sfantu gheorghe",
    "vrancea": "focsani", "bihor": "oradea", "neamt": "piatra neamt", "prahova": "ploiesti", "ilfov": "bucuresti",
    "salaj": "zalau", "olt": "slatina", "dolj": "craiova", "gorj": "targu jiu", "arges": "pitesti", "maramures": "baia mare",
    "dambovita": "targoviste", "bistrita-nasaud": "bistrita", "caras-severin": "resita", "mehedinti": "drobeta",
    "teleorman": "alexandria", "ialomita": "slobozia", "alba": "alba iulia",
}
# locurile unde asculta un telefon (aplicatia android/), cheia = numele trimis de telefon, fara diacritice, litere mici
LOCATII = {"romexpo": (44.4767, 26.0712)}
CENTRU_TARA = (45.94, 24.97)   # radio-browser pune aici posturile la care stie doar tara
_RE = [(re.compile(r"\b" + re.escape(k) + r"\b"), k) for k in sorted(ORASE, key=len, reverse=True)]


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[-_]", " ", s)


def locate(st):
    """st = intrarea radio-browser. Intoarce (lat, lon) sau None."""
    lat, lon = st.get("geo_lat"), st.get("geo_long")
    if lat and lon and 43.5 < lat < 48.4 and 20.2 < lon < 29.8 and (round(lat, 2), round(lon, 2)) != CENTRU_TARA:
        return (lat, lon)
    for text in (st.get("name"), st.get("state")):
        t = _norm(text)
        for rx, k in _RE:
            if rx.search(t):
                return ORASE[k]
    j = _norm(st.get("state")).replace(" ", "-").strip("-")
    return ORASE[JUDETE[j]] if j in JUDETE else None


if __name__ == "__main__":
    assert locate({"name": "Radio Târgu Jiu"}) == ORASE["targu jiu"]
    assert locate({"name": "Napoca Fm", "state": "Cluj"}) == ORASE["cluj"]
    assert locate({"name": "X", "state": "Mureș"}) == ORASE["targu mures"]
    assert locate({"name": "Paradise Radio"}) is None          # "arad" nu se prinde in mijlocul cuvantului
    assert locate({"name": "Kiss", "geo_lat": 45.94, "geo_long": 24.97}) is None
    assert locate({"name": "Y", "geo_lat": 46.77, "geo_long": 23.59}) == (46.77, 23.59)
    print("ok")
