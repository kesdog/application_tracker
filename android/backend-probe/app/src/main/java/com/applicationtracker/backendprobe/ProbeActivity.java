package com.applicationtracker.backendprobe;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.widget.TextView;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Device-only smoke test: no tracker records, credentials, or network access. */
public final class ProbeActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        TextView status = new TextView(this);
        status.setPadding(32, 32, 32, 32);
        setContentView(status);
        try {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
            String result = Python.getInstance().getModule("tracker_probe").callAttr("run").toString();
            status.setText(result);
            Log.i("TrackerBackendProbe", result);
        } catch (RuntimeException error) {
            status.setText("Backend dependency check failed. See device log.");
            Log.e("TrackerBackendProbe", "Backend dependency check failed", error);
        }
    }
}
