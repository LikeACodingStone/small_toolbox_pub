package com.qmedia.weblink;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Checks and shortens web addresses. No Android classes, so it can be unit tested. */
final class Urls {
    private static final Pattern ADDRESS =
            Pattern.compile("(?:(https?)://)?([^\\s/?#@:]+)(:\\d{1,5})?([/?#]\\S*)?", Pattern.CASE_INSENSITIVE);
    /** Second-level parts of addresses such as nhk.or.jp and bbc.co.uk. */
    private static final Pattern GENERIC = Pattern.compile("co|or|ne|ac|go|com|org|net|gov|edu");
    private static final Pattern IP = Pattern.compile("[\\d.]+");

    private Urls() {}

    /** The full http(s) address for what was typed, or null when it is not a web address. */
    static String normalize(String typed) {
        Matcher m = ADDRESS.matcher(typed.trim());
        if (!m.matches()) return null;
        String host = m.group(2);
        // Without http:// in front, a single word is more likely a mistake than a computer name.
        if (m.group(1) == null && !host.contains(".") && !host.equalsIgnoreCase("localhost")) return null;
        if (host.startsWith(".") || host.endsWith(".") || host.contains("..")) return null;
        String scheme = m.group(1) == null ? "https" : m.group(1).toLowerCase(Locale.ROOT);
        String port = m.group(3) == null ? "" : m.group(3);
        String rest = m.group(4) == null ? "" : m.group(4);
        return scheme + "://" + host.toLowerCase(Locale.ROOT) + port + rest;
    }

    /** The short form shown in the list: no scheme, "www." or path. */
    static String host(String url) {
        return url.trim().replaceFirst("(?i)^[a-z]+://", "").replaceFirst("(?i)^www\\.", "").split("[/?#]", 2)[0];
    }

    /** A name for the link taken from its address: "https://www.nhk.or.jp/news" gives "Nhk". */
    static String guessName(String url) {
        String host = host(url).split(":", 2)[0];
        if (host.isEmpty() || IP.matcher(host).matches()) return host;
        String[] parts = host.split("\\.");
        int last = parts.length - 1;
        if (last > 0) last--;
        if (last > 0 && GENERIC.matcher(parts[last].toLowerCase(Locale.ROOT)).matches()) last--;
        if (last < 0 || parts[last].isEmpty()) return "";
        String word = parts[last];
        int first = word.offsetByCodePoints(0, 1);
        return word.substring(0, first).toUpperCase(Locale.ROOT) + word.substring(first);
    }
}
