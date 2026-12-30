package com.qmedia.weblink;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONException;

import java.util.ArrayList;
import java.util.List;

/** The saved links, in display order. Every change also refreshes the widgets. */
final class Store {
    private static final String LINKS = "links";

    private Store() {}

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences("weblink", Context.MODE_PRIVATE);
    }

    static List<Link> load(Context context) {
        List<Link> links = new ArrayList<>();
        try {
            JSONArray array = new JSONArray(prefs(context).getString(LINKS, "[]"));
            for (int i = 0; i < array.length(); i++) links.add(Link.fromJson(array.getJSONObject(i)));
        } catch (JSONException e) {
            Log.e("Weblink", "Could not read the saved links", e);
        }
        return links;
    }

    private static void save(Context context, List<Link> links) {
        JSONArray array = new JSONArray();
        try {
            for (Link link : links) array.put(link.toJson());
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
        prefs(context).edit().putString(LINKS, array.toString()).apply();
        LinkWidget.refresh(context);
    }

    static Link find(Context context, long id) {
        for (Link link : load(context)) if (link.id == id) return link;
        return null;
    }

    /** Replaces the link with the same id, or adds a new one at the end. */
    static void put(Context context, Link link) {
        List<Link> links = load(context);
        long highest = 0;
        for (int i = 0; i < links.size(); i++) {
            highest = Math.max(highest, links.get(i).id);
            if (links.get(i).id == link.id) {
                links.set(i, link);
                save(context, links);
                return;
            }
        }
        // Time based, so that a widget that is not refreshed yet never opens a newer link with a reused id.
        if (link.id == 0) link.id = Math.max(highest + 1, System.currentTimeMillis());
        links.add(link);
        save(context, links);
    }

    /** Puts a deleted link back where it was. */
    static void insert(Context context, int index, Link link) {
        List<Link> links = load(context);
        links.add(Math.min(index, links.size()), link);
        save(context, links);
    }

    /** Removes a link and returns the place it had, or -1 when it does not exist. */
    static int remove(Context context, long id) {
        List<Link> links = load(context);
        for (int i = 0; i < links.size(); i++) {
            if (links.get(i).id == id) {
                links.remove(i);
                save(context, links);
                return i;
            }
        }
        return -1;
    }

    static void move(Context context, int from, int to) {
        List<Link> links = load(context);
        if (from < 0 || to < 0 || from >= links.size() || to >= links.size()) return;
        links.add(to, links.remove(from));
        save(context, links);
    }
}
