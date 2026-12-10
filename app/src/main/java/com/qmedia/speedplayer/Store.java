package com.qmedia.speedplayer;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * Everything that survives closing the app: the open folder, the speed, the
 * current file per folder and the playback position of every started file.
 */
final class Store {
    private final SharedPreferences settings, positions;

    Store(Context context) {
        settings = context.getSharedPreferences("settings", Context.MODE_PRIVATE);
        positions = context.getSharedPreferences("positions", Context.MODE_PRIVATE);
    }

    String folder() { return settings.getString("folder", ""); }
    void folder(String tree) { settings.edit().putString("folder", tree).apply(); }

    /** Speed in tenths: 10 = normal. */
    int speed() { return settings.getInt("speed", 10); }
    void speed(int tenths) { settings.edit().putInt("speed", tenths).apply(); }

    String current(String folder) { return settings.getString("current:" + folder, ""); }
    void current(String folder, String uri) { settings.edit().putString("current:" + folder, uri).apply(); }

    int position(String uri) { return positions.getInt(uri, 0); }
    void position(String uri, int ms) {
        if (ms <= 0) positions.edit().remove(uri).apply();
        else positions.edit().putInt(uri, ms).apply();
    }
    void forget(String uri) { positions.edit().remove(uri).apply(); }
}
