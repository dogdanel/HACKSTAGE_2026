package ro.hackstage.amprenta;

import android.Manifest;
import android.app.Activity;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInstaller;
import android.net.Uri;
import android.provider.Settings;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * Telefonul de la stand: la fiecare 30 s asculta 12 s cu microfonul si trimite sunetul la laptop (monitor.py),
 * care recunoaste piesa si o pune in panou ca "<loc> · Live". Ecranul ramane aprins cat ruleaza:
 * pe Android 9+ microfonul nu poate fi folosit din fundal fara serviciu in prim-plan.
 */
public class MainActivity extends Activity {
    static final int EVERY_MS = 30_000, LISTEN_S = 12, UPDATE_EVERY = 10;   // verific versiunea la 10 ascultari (~5 min)
    static final String ACTION_UPDATE = "ro.hackstage.amprenta.UPDATE";
    static final int[] RATES = {44100, 22050, 16000, 11025};   // doar 44,1 kHz e garantat pe toate telefoanele
    static final int GOLD = Color.rgb(183, 169, 133), GROUND = Color.rgb(15, 15, 15), SURFACE = Color.rgb(38, 38, 38);

    EditText server, place, token;
    Button toggle;
    TextView state, log;
    SharedPreferences prefs;
    volatile boolean running;
    int source;
    Thread worker;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        // dupa restart aplicatia porneste singura: apare peste ecranul de blocare si aprinde ecranul
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true); }
        else getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        prefs = getSharedPreferences("amprenta", MODE_PRIVATE);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(20), dp(24), dp(20), dp(20));
        col.setBackgroundColor(GROUND);

        TextView title = text("AMPRENTA LIVE", 26, Color.WHITE);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        col.addView(title);
        col.addView(text("Ascult " + LISTEN_S + " s la fiecare " + EVERY_MS / 1000 + " s și trimit la panou.", 14, Color.LTGRAY));

        server = field(col, "Adresele laptopului, despărțite prin spațiu (cablu și Wi-Fi)", prefs.getString("server", "http://127.0.0.1:8040"), InputType.TYPE_TEXT_VARIATION_URI);
        place = field(col, "Locul", prefs.getString("place", "Romexpo"), InputType.TYPE_CLASS_TEXT);
        token = field(col, "Cheia (afișată de monitor.py la pornire)", prefs.getString("token", ""), InputType.TYPE_CLASS_TEXT);

        toggle = new Button(this);
        toggle.setText("Pornește");
        toggle.setTextSize(18);
        toggle.setTextColor(Color.rgb(25, 25, 25));
        toggle.setBackgroundColor(GOLD);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, dp(56));
        lp.topMargin = dp(20);
        col.addView(toggle, lp);
        toggle.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { if (running) stop(); else start(); }
        });

        state = text("Oprit.", 18, Color.WHITE);
        state.setPadding(0, dp(20), 0, dp(8));
        col.addView(state);
        log = text("", 14, Color.LTGRAY);
        col.addView(log);

        TextView ver = text("versiunea " + myVersion(), 12, Color.GRAY);
        ver.setPadding(0, dp(24), 0, 0);
        col.addView(ver);

        ScrollView sv = new ScrollView(this);
        sv.setBackgroundColor(GROUND);
        sv.addView(col);
        setContentView(sv);

        BroadcastReceiver r = new BroadcastReceiver() {
            public void onReceive(Context ctx, Intent i) { onInstallStatus(i); }
        };
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(r, new IntentFilter(ACTION_UPDATE), Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(r, new IntentFilter(ACTION_UPDATE));
        // dupa o actualizare (sau daca Android a inchis aplicatia) reiau ascultarea singur
        if (prefs.getBoolean("running", false)) start();
    }

    void start() {
        if (Build.VERSION.SDK_INT >= 23 && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
            return;
        }
        prefs.edit().putString("server", server.getText().toString().trim())
                .putString("place", place.getText().toString().trim())
                .putString("token", token.getText().toString().trim()).apply();
        running = true;
        prefs.edit().putBoolean("running", true).apply();
        toggle.setText("Oprește");
        worker = new Thread(new Runnable() { public void run() { loop(); } });
        worker.start();
    }

    void stop() {
        running = false;
        prefs.edit().putBoolean("running", false).apply();
        if (worker != null) worker.interrupt();
        toggle.setText("Pornește");
        show("Oprit.", null);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        if (res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED) start();
        else show("Fără acces la microfon nu pot asculta.", null);
    }

    @Override
    protected void onDestroy() {
        running = false;
        super.onDestroy();
    }

    void loop() {
        for (int round = 0; running; round++) {
            long t0 = System.currentTimeMillis();
            if (round % UPDATE_EVERY == 0) {
                try { checkUpdate(); } catch (Exception e) { /* laptopul fara APK sau ocupat: reincerc peste 5 min */ }
            }
            try {
                show("Ascult…", null);
                byte[] wav = record();
                show("Trimit…", null);
                show(null, describe(send(wav)));
            } catch (InterruptedException e) {
                return;
            } catch (Exception e) {
                show(null, "eroare: " + e.getMessage());
            }
            long wait = EVERY_MS - (System.currentTimeMillis() - t0);
            if (running) show("Următoarea ascultare în " + Math.max(0, wait / 1000) + " s.", null);
            try { if (wait > 0) Thread.sleep(wait); } catch (InterruptedException e) { return; }
        }
    }

    /** LISTEN_S secunde de la microfon, ca WAV mono 16 bit. */
    byte[] record() throws Exception {
        AudioRecord ar = null;
        int rate = 0;
        // UNPROCESSED = sunetul brut, fara filtrul de voce (unele telefoane, ex. MIUI, taie muzica in VOICE_RECOGNITION)
        android.media.AudioManager am = (android.media.AudioManager) getSystemService(AUDIO_SERVICE);
        boolean raw = Build.VERSION.SDK_INT >= 24
                && "true".equals(am.getProperty(android.media.AudioManager.PROPERTY_SUPPORT_AUDIO_SOURCE_UNPROCESSED));
        int[] sources = raw ? new int[]{MediaRecorder.AudioSource.UNPROCESSED, MediaRecorder.AudioSource.VOICE_RECOGNITION}
                : new int[]{MediaRecorder.AudioSource.VOICE_RECOGNITION, MediaRecorder.AudioSource.MIC};
        search:
        for (int src : sources) {
            for (int r : RATES) {
                int min = AudioRecord.getMinBufferSize(r, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
                if (min <= 0) continue;
                ar = new AudioRecord(src, r, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(min, r * 2));
                if (ar.getState() == AudioRecord.STATE_INITIALIZED) { rate = r; source = src; break search; }
                ar.release();
                ar = null;
            }
        }
        if (ar == null) throw new Exception("microfonul nu pornește");
        byte[] pcm = new byte[rate * 2 * LISTEN_S];
        try {
            ar.startRecording();
            int got = 0;
            while (got < pcm.length && running) {
                int n = ar.read(pcm, got, Math.min(4096, pcm.length - got));
                if (n < 0) throw new Exception("citire microfon: " + n);
                got += n;
            }
            if (!running) throw new InterruptedException();
        } finally {
            ar.stop();
            ar.release();
        }
        return wav(pcm, rate);
    }

    static byte[] wav(byte[] pcm, int rate) {
        ByteArrayOutputStream o = new ByteArrayOutputStream(44 + pcm.length);
        o.write('R'); o.write('I'); o.write('F'); o.write('F'); le32(o, 36 + pcm.length);
        o.write('W'); o.write('A'); o.write('V'); o.write('E');
        o.write('f'); o.write('m'); o.write('t'); o.write(' '); le32(o, 16);
        le16(o, 1); le16(o, 1); le32(o, rate); le32(o, rate * 2); le16(o, 2); le16(o, 16);
        o.write('d'); o.write('a'); o.write('t'); o.write('a'); le32(o, pcm.length);
        o.write(pcm, 0, pcm.length);
        return o.toByteArray();
    }

    static void le16(ByteArrayOutputStream o, int v) { o.write(v & 255); o.write((v >> 8) & 255); }
    static void le32(ByteArrayOutputStream o, int v) { le16(o, v & 0xffff); le16(o, (v >> 16) & 0xffff); }

    /** Adresele din camp (despartite prin spatiu), cu ultima care a mers prima: cablu si Wi-Fi fara reconfigurare. */
    volatile String good = "";

    HttpURLConnection request(String path, byte[] body) throws Exception {
        java.util.List<String> bases = new java.util.ArrayList<String>();
        if (good.length() > 0) bases.add(good);
        for (String b : prefs.getString("server", "").trim().split("[\\s,;]+"))
            if (b.length() > 0 && !bases.contains(b.replaceAll("/+$", ""))) bases.add(b.replaceAll("/+$", ""));
        Exception last = new Exception("nicio adresă de laptop");
        for (String base : bases) {
            HttpURLConnection c = (HttpURLConnection) new URL(base + path).openConnection();
            try {
                c.setConnectTimeout(5_000);
                c.setReadTimeout(60_000);
                if (body != null) {
                    c.setDoOutput(true);
                    c.setRequestMethod("POST");
                    c.setRequestProperty("Content-Type", "audio/wav");
                    c.setRequestProperty("X-Token", prefs.getString("token", ""));
                    c.setFixedLengthStreamingMode(body.length);
                    OutputStream out = c.getOutputStream();
                    out.write(body);
                    out.close();
                }
                c.getResponseCode();
                good = base;
                return c;
            } catch (java.io.IOException e) {   // adresa nu raspunde (ex. cablul scos): incerc urmatoarea
                c.disconnect();
                last = new Exception(base + ": " + e.getMessage());
            }
        }
        throw last;
    }

    static byte[] read(HttpURLConnection c) throws Exception {
        InputStream in = c.getInputStream();
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        for (int n; (n = in.read(buf)) > 0; ) body.write(buf, 0, n);
        return body.toByteArray();
    }

    JSONObject send(byte[] wav) throws Exception {
        HttpURLConnection c = request("/api/listen?loc=" + URLEncoder.encode(prefs.getString("place", ""), "UTF-8"), wav);
        try {
            int code = c.getResponseCode();
            if (code == 403) throw new Exception("cheia nu e bună (vezi ce afișează monitor.py)");
            if (code != 200) throw new Exception("serverul a răspuns " + code);
            return new JSONObject(new String(read(c), "UTF-8"));
        } finally {
            c.disconnect();
        }
    }

    int myVersion() {
        try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionCode; } catch (Exception e) { return 0; }
    }

    byte[] get(String path) throws Exception {
        HttpURLConnection c = request(path, null);
        try {
            if (c.getResponseCode() != 200) throw new Exception("serverul a răspuns " + c.getResponseCode());
            return read(c);
        } finally {
            c.disconnect();
        }
    }

    /** Daca laptopul are o versiune mai noua a aplicatiei, o descarca si deschide instalarea (omul apasa „Instalează"). */
    void checkUpdate() throws Exception {
        int latest = new JSONObject(new String(get("/app/version"), "UTF-8")).getInt("code");
        if (latest <= myVersion()) return;
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            show(null, "versiune nouă: permite instalarea din această aplicație, apoi revino");
            startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName()))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return;
        }
        show(null, "versiune nouă (" + latest + "), o descarc");
        byte[] apk = get("/app/amprenta-live.apk");
        if (Build.VERSION.SDK_INT < 24) {   // Android vechi: instalatorul citeste direct fisierul
            File f = new File(getExternalCacheDir(), "update.apk");
            FileOutputStream o = new FileOutputStream(f);
            o.write(apk);
            o.close();
            startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(Uri.fromFile(f), "application/vnd.android.package-archive")
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return;
        }
        PackageInstaller pi = getPackageManager().getPackageInstaller();
        int id = pi.createSession(new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL));
        PackageInstaller.Session s = pi.openSession(id);
        try {
            OutputStream o = s.openWrite("apk", 0, apk.length);
            o.write(apk);
            s.fsync(o);
            o.close();
            int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            s.commit(PendingIntent.getBroadcast(this, id, new Intent(ACTION_UPDATE).setPackage(getPackageName()), flags).getIntentSender());
        } finally {
            s.close();
        }
    }

    void onInstallStatus(Intent i) {
        int st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, -99);
        if (st == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = i.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm != null) startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } else if (st != PackageInstaller.STATUS_SUCCESS) {
            show(null, "actualizarea n-a mers: " + i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
        }
    }

    static String describe(JSONObject r) throws Exception {
        if (!r.optBoolean("ok")) return "serverul n-a putut citi mostra: " + r.optString("error");
        JSONObject s = r.optJSONObject("song");
        if (s == null) return "nicio piesă de-a noastră";
        int off = (int) r.optDouble("offset_s", 0);
        return s.getString("title") + " · " + s.getString("artist")
                + String.format(Locale.ROOT, " (la %d:%02d, scor %d)", off / 60, off % 60, r.optInt("score"));
    }

    /** Starea de sus si, separat, istoricul (cel mai nou primul, maximum 30 de linii). */
    void show(final String now, final String entry) {
        final String time = new SimpleDateFormat("HH:mm:ss", Locale.ROOT).format(new Date());
        runOnUiThread(new Runnable() {
            public void run() {
                if (now != null) state.setText(now);
                if (entry != null) {
                    String all = time + "  " + entry + "\n" + log.getText();
                    String[] lines = all.split("\n");
                    StringBuilder sb = new StringBuilder();
                    for (int i = 0; i < Math.min(30, lines.length); i++) sb.append(lines[i]).append('\n');
                    log.setText(sb.toString());
                }
            }
        });
    }

    TextView text(String s, int sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        return t;
    }

    EditText field(LinearLayout col, String label, String value, int type) {
        TextView l = text(label, 13, Color.GRAY);
        l.setPadding(0, dp(16), 0, dp(4));
        col.addView(l);
        EditText e = new EditText(this);
        e.setText(value);
        e.setSingleLine(true);
        e.setInputType(type);
        e.setTextColor(Color.WHITE);
        e.setBackgroundColor(SURFACE);
        e.setPadding(dp(12), dp(10), dp(12), dp(10));
        e.setGravity(Gravity.CENTER_VERTICAL);
        col.addView(e);
        return e;
    }

    int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density + 0.5f); }
}
