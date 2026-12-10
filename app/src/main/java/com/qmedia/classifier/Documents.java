package com.qmedia.classifier;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.*;
import java.util.*;

final class Documents {
    private final ContentResolver resolver;
    private static final Set<String> AUDIO = new HashSet<>(Arrays.asList("mp3","wav","ogg","opus","flac","m4a","aac","wma"));
    Documents(ContentResolver resolver) { this.resolver = resolver; }
    Uri root(Uri tree) {
        if ("file".equals(tree.getScheme())) return tree;
        // A child document URI already identifies the destination within its grant.
        if (tree.getPathSegments().contains("document")) return tree;
        return DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree));
    }
    String name(Uri uri) throws IOException {
        if ("file".equals(uri.getScheme())) return new File(uri.getPath()).getName();
        try (Cursor c = resolver.query(uri, new String[]{DocumentsContract.Document.COLUMN_DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) return c.getString(0);
        }
        throw new IOException("Folder is unavailable. Use OPEN to grant access again.");
    }
    /** Document id of a folder URI, or null for file URIs and foreign providers. */
    static String documentId(Uri uri) {
        try { return DocumentsContract.getDocumentId(uri); } catch (Exception e) { return null; }
    }
    /** Scan audio below folder, skipping tmp_trash, classify and the folder whose document id is excluded. */
    List<Track> scan(Uri folder, String excluded) throws IOException {
        List<Track> tracks = new ArrayList<>();
        Set<String> visited = new HashSet<>();
        if (excluded != null) visited.add(excluded);
        walk(folder, tracks, visited);
        tracks.sort(Comparator.comparing(t -> t.name.toLowerCase(Locale.ROOT)));
        return tracks;
    }
    private void walk(Uri folder, List<Track> tracks, Set<String> visited) throws IOException {
        if (!visited.add(DocumentsContract.getDocumentId(folder))) return;
        for (Entry e : children(folder)) {
            if (e.name.startsWith(".")) continue;
            if (e.directory) {
                if (!e.name.equalsIgnoreCase("tmp_trash") && !e.name.equalsIgnoreCase("classify")) walk(e.uri, tracks, visited);
            } else {
                int dot = e.name.lastIndexOf('.');
                if (dot >= 0 && AUDIO.contains(e.name.substring(dot+1).toLowerCase(Locale.ROOT)))
                    tracks.add(new Track(e.uri.toString(), folder.toString(), e.name));
            }
        }
    }
    static final class Entry {
        final Uri uri; final String name; final boolean directory;
        Entry(Uri uri, String name, boolean directory) { this.uri=uri; this.name=name; this.directory=directory; }
    }
    List<Entry> children(Uri folder) throws IOException {
        List<Entry> entries = new ArrayList<>();
        if ("file".equals(folder.getScheme())) {
            File[] files = new File(folder.getPath()).listFiles();
            if (files == null) throw new IOException("Cannot read folder. Check the SD card and folder access.");
            for (File file : files) entries.add(new Entry(Uri.fromFile(file), file.getName(), file.isDirectory()));
            return entries;
        }
        Uri query = DocumentsContract.buildChildDocumentsUriUsingTree(folder, DocumentsContract.getDocumentId(folder));
        try (Cursor c = resolver.query(query, new String[]{DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                DocumentsContract.Document.COLUMN_DISPLAY_NAME, DocumentsContract.Document.COLUMN_MIME_TYPE}, null, null, null)) {
            if (c == null) throw new IOException("Cannot read folder");
            while (c.moveToNext()) entries.add(new Entry(DocumentsContract.buildDocumentUriUsingTree(folder,c.getString(0)),
                    c.getString(1), DocumentsContract.Document.MIME_TYPE_DIR.equals(c.getString(2))));
        }
        return entries;
    }
    Uri directory(Uri parent, String name) throws IOException {
        if ("file".equals(parent.getScheme())) {
            File folder = new File(parent.getPath(), name);
            if (!folder.isDirectory() && !folder.mkdir()) throw new IOException("Cannot create folder: " + folder);
            return Uri.fromFile(folder);
        }
        for (Entry e : children(parent)) if (e.name.equals(name)) {
            if (!e.directory) throw new IOException("A file blocks folder: " + name);
            return e.uri;
        }
        Uri uri = DocumentsContract.createDocument(resolver,parent,DocumentsContract.Document.MIME_TYPE_DIR,name);
        if (uri == null) throw new IOException("Cannot create folder: " + name);
        return uri;
    }
    Uri move(Track source, Uri target) throws IOException {
        Set<String> existing = new HashSet<>();
        for (Entry e : children(target)) existing.add(e.name);
        String name = source.name;
        int dot = name.lastIndexOf('.');
        String stem = dot > 0 ? name.substring(0,dot) : name;
        String suffix = dot > 0 ? name.substring(dot) : "";
        int n = 1;
        while (existing.contains(name)) name = stem + " (" + n++ + ")" + suffix;
        // Prefer provider-native move for fast local operations without copying.
        if (!"file".equals(target.getScheme()) && name.equals(name(source.uri())) && Objects.equals(source.uri().getAuthority(), target.getAuthority())) {
            try {
                Uri moved = DocumentsContract.moveDocument(resolver,source.uri(),Uri.parse(source.parent),target);
                // The provider builds the result on the source's tree grant; when the target is under
                // another grant (classify folder outside the music folder) that URI is unreadable.
                if (moved != null) return DocumentsContract.isTreeUri(target)
                        ? DocumentsContract.buildDocumentUriUsingTree(target, DocumentsContract.getDocumentId(moved)) : moved;
            } catch (UnsupportedOperationException | IllegalArgumentException | SecurityException ignored) {
                // Providers without move support use the checked copy/delete fallback.
            }
        }
        String mime = resolver.getType(source.uri());
        Uri created;
        if ("file".equals(target.getScheme())) {
            File file = new File(target.getPath(), name);
            if (!file.createNewFile()) throw new IOException("Destination already exists: " + name);
            created = Uri.fromFile(file);
        } else created = DocumentsContract.createDocument(resolver,target,mime == null ? "application/octet-stream" : mime,name);
        if (created == null) throw new IOException("Cannot create destination file");
        try {
            try (InputStream in = resolver.openInputStream(source.uri()); OutputStream out = "file".equals(created.getScheme()) ? new FileOutputStream(new File(created.getPath())) : resolver.openOutputStream(created,"w")) {
                if (in == null || out == null) throw new IOException("Cannot open file streams");
                copy(in,out);
            }
            if (!DocumentsContract.deleteDocument(resolver,source.uri())) throw new IOException("Cannot remove source file");
        } catch (Exception error) {
            try { delete(created); } catch (Exception ignored) { }
            throw new IOException("Move failed: " + error.getMessage(),error);
        }
        return created;
    }
    /** Find a direct child by name, ignoring case; null when absent. */
    Uri child(Uri folder, String name) throws IOException {
        for (Entry e : children(folder)) if (!e.directory && e.name.equalsIgnoreCase(name)) return e.uri;
        return null;
    }
    byte[] read(Uri uri, int limit) throws IOException {
        try (InputStream in = resolver.openInputStream(uri)) {
            if (in == null) throw new IOException("Cannot open file");
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[16384]; int length;
            while (out.size() < limit && (length = in.read(buffer, 0, Math.min(buffer.length, limit - out.size()))) != -1) out.write(buffer, 0, length);
            return out.toByteArray();
        }
    }
    /** Decode text with a BOM, else strict UTF-8, else GBK (common for Chinese lyric files). */
    static String text(byte[] data) {
        if (data.length >= 3 && (data[0]&0xff)==0xEF && (data[1]&0xff)==0xBB && (data[2]&0xff)==0xBF) return new String(data,3,data.length-3,StandardCharsets.UTF_8);
        if (data.length >= 2 && (data[0]&0xff)==0xFF && (data[1]&0xff)==0xFE) return new String(data,2,data.length-2,StandardCharsets.UTF_16LE);
        if (data.length >= 2 && (data[0]&0xff)==0xFE && (data[1]&0xff)==0xFF) return new String(data,2,data.length-2,StandardCharsets.UTF_16BE);
        try {
            return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data)).toString();
        } catch (CharacterCodingException notUtf8) {
            try { return new String(data, Charset.forName("GBK")); } catch (Exception e) { return new String(data, StandardCharsets.ISO_8859_1); }
        }
    }
    /** Append one line to folder/name, creating the text file when needed. */
    void appendLine(Uri folder, String name, String line) throws IOException {
        byte[] add = (line + "\n").getBytes(StandardCharsets.UTF_8);
        if ("file".equals(folder.getScheme())) {
            try (OutputStream out = new FileOutputStream(new File(folder.getPath(), name), true)) { out.write(add); }
            return;
        }
        Uri file = child(folder, name);
        byte[] old = new byte[0];
        if (file == null) file = DocumentsContract.createDocument(resolver, folder, "text/plain", name);
        else old = read(file, Integer.MAX_VALUE);
        if (file == null) throw new IOException("Cannot create " + name);
        // Rewrite instead of "wa": append mode is not supported by every document provider.
        try (OutputStream out = resolver.openOutputStream(file, "wt")) {
            if (out == null) throw new IOException("Cannot write " + name);
            out.write(old); out.write(add);
        }
    }
    void delete(Uri uri) throws IOException {
        if ("file".equals(uri.getScheme())) {
            if (!new File(uri.getPath()).delete()) throw new IOException("Cannot delete file");
            return;
        }
        if (!DocumentsContract.deleteDocument(resolver,uri)) throw new IOException("Cannot delete retained file");
    }
    void cache(Track source, File file) throws IOException {
        try (InputStream in = resolver.openInputStream(source.uri()); OutputStream out = new FileOutputStream(file)) {
            if (in == null) throw new IOException("Track unavailable");
            copy(in,out);
        }
    }
    static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buffer = new byte[65536]; int length;
        while ((length=in.read(buffer)) != -1) out.write(buffer,0,length);
    }
}
