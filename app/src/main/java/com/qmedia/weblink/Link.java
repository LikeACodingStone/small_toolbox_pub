package com.qmedia.weblink;

import org.json.JSONException;
import org.json.JSONObject;

/** One saved web link. */
final class Link {
    /** 0 for a link that has not been saved yet. */
    long id;
    String name = "";
    String url = "";
    int color;
    /** An id from {@link Icons}, or empty to show the first letter of the name. */
    String icon = "";

    JSONObject toJson() throws JSONException {
        return new JSONObject().put("id", id).put("name", name).put("url", url).put("color", color).put("icon", icon);
    }

    static Link fromJson(JSONObject json) throws JSONException {
        Link link = new Link();
        link.id = json.getLong("id");
        link.name = json.getString("name");
        link.url = json.getString("url");
        link.color = json.getInt("color");
        link.icon = json.optString("icon");
        return link;
    }
}
