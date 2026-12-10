package com.qmedia.speedplayer;

import android.net.Uri;

/** One audio file: its document URI, display name and path below the opened folder. */
final class Track {
    final String uri, name, path;
    Track(String uri, String name, String path) { this.uri = uri; this.name = name; this.path = path; }
    Uri uri() { return Uri.parse(uri); }
    /** Sub-folder part of the path ("" for files directly in the opened folder). */
    String folder() { int slash = path.lastIndexOf('/'); return slash < 0 ? "" : path.substring(0, slash); }
}
