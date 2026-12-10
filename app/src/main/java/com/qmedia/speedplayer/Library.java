package com.qmedia.speedplayer;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import java.io.IOException;
import java.util.*;

/** Reads and deletes audio files in a folder granted through the system folder picker. */
final class Library {
    private static final Set<String> AUDIO = new HashSet<>(Arrays.asList(
        "mp3", "m4a", "m4b", "aac", "ogg", "oga", "opus", "flac", "wav", "amr", "3gp", "mka", "mid", "midi"));
    private static final int MAX_DEPTH = 12;
    private final ContentResolver resolver;

    Library(ContentResolver resolver) { this.resolver = resolver; }

    /** All audio files below the folder, sub-folders included, in natural order ("2" before "10"). */
    List<Track> scan(Uri tree) throws IOException {
        List<Track> tracks = new ArrayList<>();
        walk(tree, DocumentsContract.getTreeDocumentId(tree), "", tracks, 0);
        tracks.sort((a, b) -> natural(a.path, b.path));
        return tracks;
    }

    private void walk(Uri tree, String documentId, String prefix, List<Track> out, int depth) throws IOException {
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, documentId);
        List<String[]> folders = new ArrayList<>();
        try (Cursor c = resolver.query(children, new String[]{
                Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE}, null, null, null)) {
            if (c == null) throw new IOException("the folder cannot be read");
            while (c.moveToNext()) {
                String id = c.getString(0), name = c.getString(1), mime = c.getString(2);
                if (name == null || name.startsWith(".")) continue;
                if (Document.MIME_TYPE_DIR.equals(mime)) folders.add(new String[]{id, name});
                else if (isAudio(name, mime))
                    out.add(new Track(DocumentsContract.buildDocumentUriUsingTree(tree, id).toString(), name, prefix + name));
            }
        }
        if (depth < MAX_DEPTH) for (String[] f : folders) walk(tree, f[0], prefix + f[1] + "/", out, depth + 1);
    }

    private static boolean isAudio(String name, String mime) {
        int dot = name.lastIndexOf('.');
        if (dot >= 0 && AUDIO.contains(name.substring(dot + 1).toLowerCase(Locale.ROOT))) return true;
        return mime != null && mime.startsWith("audio/");
    }

    /** Permanently delete one file. */
    void delete(Uri uri) throws IOException {
        try {
            if (!DocumentsContract.deleteDocument(resolver, uri)) throw new IOException("the storage refused");
        } catch (SecurityException | UnsupportedOperationException | IllegalArgumentException e) {
            throw new IOException("no permission to delete here. Tap OPEN and choose the folder again", e);
        }
    }

    /** "primary:Audiobooks/Hobbit" becomes "Audiobooks/Hobbit"; SD cards keep their volume name. */
    static String label(String tree) {
        String id;
        try { id = Uri.decode(DocumentsContract.getTreeDocumentId(Uri.parse(tree))); }
        catch (Exception e) { return tree; }
        if (id.startsWith("primary:")) return id.length() > 8 ? id.substring(8) : "Internal storage";
        return id;
    }

    /** Compare text with embedded numbers by value, ignoring case. */
    static int natural(String a, String b) {
        int i = 0, j = 0, na = a.length(), nb = b.length();
        while (i < na && j < nb) {
            char ca = a.charAt(i), cb = b.charAt(j);
            if (Character.isDigit(ca) && Character.isDigit(cb)) {
                int si = i, sj = j;
                while (i < na && Character.isDigit(a.charAt(i))) i++;
                while (j < nb && Character.isDigit(b.charAt(j))) j++;
                String da = trimZeros(a.substring(si, i)), db = trimZeros(b.substring(sj, j));
                if (da.length() != db.length()) return da.length() - db.length();
                int c = da.compareTo(db);
                if (c != 0) return c;
            } else {
                int c = Character.compare(Character.toLowerCase(ca), Character.toLowerCase(cb));
                if (c != 0) return c;
                i++; j++;
            }
        }
        return (na - i) - (nb - j);
    }

    private static String trimZeros(String digits) {
        int k = 0;
        while (k < digits.length() - 1 && digits.charAt(k) == '0') k++;
        return digits.substring(k);
    }
}
