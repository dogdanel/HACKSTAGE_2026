# Amprenta pe Railway: monitorul de radio/TV, panoul (Studio, Lansare, Fani) si serverul pentru telefoane.
# Datele (baza de amprente, lansarile, lista de posturi) stau in volumul montat pe /app/amprenta/data.
FROM python:3.12-slim

# ffmpeg: capturile de radio/TV si clipurile Studio; nodejs: yt-dlp rezolva cu el provocarile JS ale YouTube
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY amprenta/requirements.txt amprenta-req.txt
COPY studio/requirements.txt studio-req.txt
RUN pip install --no-cache-dir -r amprenta-req.txt -r studio-req.txt \
    google-auth-oauthlib google-api-python-client

COPY . .

ENV PYTHONUTF8=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PARALLEL=60
WORKDIR /app/amprenta
# PORT il da Railway; AMPRENTA_TOKEN (cheia telefoanelor) si AMPRENTA_ADMIN (parola panoului) vin din Variables
# clipurile Studio stau tot in volum, ca sa nu se piarda la fiecare redeploy
CMD ["sh", "-c", "mkdir -p data/studio-output && rm -rf ../studio/output && ln -s /app/amprenta/data/studio-output ../studio/output && exec python -u monitor.py --parallel ${PARALLEL}"]
