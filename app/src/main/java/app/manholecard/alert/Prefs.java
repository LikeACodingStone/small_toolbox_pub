package app.manholecard.alert;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.HashSet;
import java.util.Set;

final class Prefs {
    private final SharedPreferences p;

    Prefs(Context context) {
        p = context.getSharedPreferences("prefs", Context.MODE_PRIVATE);
    }

    int radius() { return p.getInt("radius", 500); }

    void setRadius(int metres) { p.edit().putInt("radius", metres).apply(); }

    int approximateRadius() { return p.getInt("approximateRadius", 500); }

    void setApproximateRadius(int metres) { p.edit().putInt("approximateRadius", metres).apply(); }

    Set<String> collected() { return new HashSet<>(p.getStringSet("collected", new HashSet<>())); }

    void setCollected(String card, boolean value) {
        Set<String> set = collected();
        if (value) set.add(card); else set.remove(card);
        p.edit().putStringSet("collected", set).apply();
    }
}
