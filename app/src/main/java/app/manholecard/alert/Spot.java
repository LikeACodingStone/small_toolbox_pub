package app.manholecard.alert;

import android.content.Context;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

final class Spot {
    String id, card, town, series, place, address, detail, hours, stockUrl;
    double lat, lon;
    boolean approximate;

    private static List<Spot> all;

    int radius(int exactRadius, int approximateRadius) {
        return approximate ? approximateRadius : exactRadius;
    }

    static synchronized List<Spot> all(Context context) {
        if (all != null) return all;
        try (InputStream in = context.getAssets().open("spots.json")) {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[65536];
            for (int n; (n = in.read(buffer)) > 0; ) bytes.write(buffer, 0, n);
            JSONArray array = new JSONArray(new String(bytes.toByteArray(), StandardCharsets.UTF_8));
            List<Spot> list = new ArrayList<>(array.length());
            for (int i = 0; i < array.length(); i++) {
                JSONObject o = array.getJSONObject(i);
                Spot s = new Spot();
                s.id = o.getString("id");
                s.card = o.getString("card");
                s.town = o.getString("town").replace("\n", " ");
                s.series = o.getString("series");
                s.place = o.getString("place");
                s.address = o.getString("address");
                s.detail = o.getString("detail");
                s.hours = o.getString("hours");
                s.stockUrl = o.getString("stockUrl");
                s.lat = o.getDouble("lat");
                s.lon = o.getDouble("lon");
                String level = o.getString("level");
                s.approximate = !level.equals("exact") && !level.equals("facility");
                list.add(s);
            }
            all = list;
        } catch (IOException | JSONException e) {
            throw new IllegalStateException("Bundled spot data is unreadable", e);
        }
        return all;
    }

    static Spot byId(Context context, String id) {
        for (Spot s : all(context)) if (s.id.equals(id)) return s;
        return null;
    }
}
