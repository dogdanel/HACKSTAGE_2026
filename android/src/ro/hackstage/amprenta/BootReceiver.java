package ro.hackstage.amprenta;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Dupa restartul telefonului redeschide aplicatia, daca ascultarea era pornita cand s-a oprit telefonul. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent i) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())) return;
        if (!ctx.getSharedPreferences("amprenta", Context.MODE_PRIVATE).getBoolean("running", false)) return;
        // pe Android 10+ pornirea unei ferestre din fundal cere permisiunea „afisare peste alte aplicatii"
        ctx.startActivity(new Intent(ctx, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }
}
