package app.manholecard.alert;

/** Plain Java helpers, kept free of Android classes so they can be unit tested. */
final class Geo {
    private Geo() {}

    /** Great-circle distance in metres. */
    static double distance(double lat1, double lon1, double lat2, double lon2) {
        double p1 = Math.toRadians(lat1), p2 = Math.toRadians(lat2);
        double dp = p2 - p1, dl = Math.toRadians(lon2 - lon1);
        double a = Math.sin(dp / 2) * Math.sin(dp / 2)
                + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) * Math.sin(dl / 2);
        return 2 * 6371000 * Math.asin(Math.min(1, Math.sqrt(a)));
    }

    static String format(double metres) {
        return metres < 1000 ? Math.round(metres / 10) * 10 + " m"
                : String.format(java.util.Locale.ROOT, "%.1f km", metres / 1000);
    }

    /** How long to wait between GPS fixes, given how far the nearest alert edge is. */
    static long intervalMillis(double metresToEdge) {
        if (metresToEdge < 1000) return 5_000;
        if (metresToEdge < 5000) return 20_000;
        return 60_000; // 60 s covers about 5 km even on a Shinkansen
    }

    /** Alert on entering the radius; re-arm only well outside it so GPS jitter cannot repeat it. */
    static boolean shouldAlert(double metres, int radius, boolean alreadyAlerted) {
        return !alreadyAlerted && metres <= radius;
    }

    static boolean shouldRearm(double metres, int radius) {
        return metres > radius * 2;
    }
}
