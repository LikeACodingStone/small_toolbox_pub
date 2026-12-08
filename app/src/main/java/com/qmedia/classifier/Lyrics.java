package com.qmedia.classifier;

import android.net.Uri;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.*;

/**
 * Lyrics of one track: a sidecar "Song.lrc" / "Song.txt" beside "Song.mp3", or text embedded
 * in the audio file (ID3v2 USLT, Vorbis/FLAC/Opus LYRICS comment, MP4 ©lyr). Immutable.
 * Timed lines come from LRC timestamps; untimed lyrics scroll in proportion to playback.
 */
final class Lyrics {
    static final class Line {
        final int time; final String text;   // time in ms, -1 when untimed
        Line(int time, String text) { this.time = time; this.text = text; }
    }
    final List<Line> lines; final boolean timed; final String source;
    private Lyrics(List<Line> lines, boolean timed, String source) {
        this.lines = Collections.unmodifiableList(lines); this.timed = timed; this.source = source;
    }
    static final Lyrics NONE = new Lyrics(new ArrayList<>(), false, "");
    boolean empty() { return lines.isEmpty(); }

    /** Index of the line being sung at position ms, or -1 before the first timed line. */
    int lineAt(int ms) {
        if (!timed) return -1;
        int found = -1;
        for (int i = 0; i < lines.size() && lines.get(i).time <= ms; i++) found = i;
        return found;
    }

    private static final Pattern STAMP = Pattern.compile("\\[(\\d{1,3}):(\\d{1,2})(?:[.:](\\d{1,3}))?]");
    private static final Pattern OFFSET = Pattern.compile("\\[offset:\\s*([+-]?\\d+)]", Pattern.CASE_INSENSITIVE);
    private static final Pattern TAG = Pattern.compile("^\\[[a-zA-Z]+:.*]$");

    static Lyrics parse(String text, String source) {
        if (text == null) return NONE;
        int offset = 0;
        Matcher o = OFFSET.matcher(text);
        if (o.find()) try { offset = Integer.parseInt(o.group(1)); } catch (NumberFormatException ignored) { }
        List<Line> timedLines = new ArrayList<>(), plain = new ArrayList<>();
        for (String raw : text.replace("\r\n", "\n").replace('\r', '\n').split("\n")) {
            String line = raw.trim();
            Matcher m = STAMP.matcher(line);
            List<Integer> times = new ArrayList<>();
            int end = 0;
            while (m.find() && m.start() == end) {
                int ms = (Integer.parseInt(m.group(1)) * 60 + Integer.parseInt(m.group(2))) * 1000;
                if (m.group(3) != null) {
                    String f = m.group(3);
                    ms += Integer.parseInt(f) * (f.length() == 1 ? 100 : f.length() == 2 ? 10 : 1);
                }
                times.add(Math.max(0, ms - offset));
                end = m.end();
            }
            if (!times.isEmpty()) {
                String words = line.substring(end).trim();
                for (int t : times) timedLines.add(new Line(t, words));
            } else if (!TAG.matcher(line).matches()) plain.add(new Line(-1, line));
        }
        if (!timedLines.isEmpty()) {
            timedLines.sort(Comparator.comparingInt(l -> l.time));
            return new Lyrics(timedLines, true, source);
        }
        while (!plain.isEmpty() && plain.get(0).text.isEmpty()) plain.remove(0);
        while (!plain.isEmpty() && plain.get(plain.size() - 1).text.isEmpty()) plain.remove(plain.size() - 1);
        return plain.isEmpty() ? NONE : new Lyrics(plain, false, source);
    }

    /** Load lyrics for track; audio is the private playback cache copy of the same file. */
    static Lyrics load(Documents docs, Track track, File audio) {
        String stem = track.name.lastIndexOf('.') > 0 ? track.name.substring(0, track.name.lastIndexOf('.')) : track.name;
        for (String ext : new String[]{".lrc", ".txt"}) {
            try {
                Uri file = docs.child(Uri.parse(track.parent), stem + ext);
                if (file != null) {
                    Lyrics l = parse(Documents.text(docs.read(file, 512 * 1024)), ext.substring(1).toUpperCase(Locale.ROOT));
                    if (!l.empty()) return l;
                }
            } catch (Exception ignored) { }
        }
        try {
            String embedded = embedded(audio);
            if (embedded != null) return parse(embedded, "EMBEDDED");
        } catch (Exception ignored) { }
        return NONE;
    }

    private static final int HEAD = 4 << 20, TAIL = 2 << 20;
    static String embedded(File audio) throws IOException {
        long size = audio.length();
        byte[] head = slice(audio, 0, (int) Math.min(size, HEAD));
        String found = id3(head);
        if (found == null) found = vorbis(head);
        if (found == null) found = mp4(head);
        if (found == null && size > HEAD) {
            // MP4 metadata frequently sits after the media data at the end of the file.
            byte[] tail = slice(audio, size - Math.min(size - HEAD, TAIL), (int) Math.min(size - HEAD, TAIL));
            found = mp4(tail);
            if (found == null) found = vorbis(tail);
        }
        return found == null || found.trim().isEmpty() ? null : found;
    }
    private static byte[] slice(File file, long from, int length) throws IOException {
        byte[] data = new byte[length];
        try (RandomAccessFile f = new RandomAccessFile(file, "r")) { f.seek(from); f.readFully(data); }
        return data;
    }
    private static int u8(byte[] b, int i) { return b[i] & 0xff; }
    private static int be32(byte[] b, int i) { return u8(b,i) << 24 | u8(b,i+1) << 16 | u8(b,i+2) << 8 | u8(b,i+3); }
    private static int le32(byte[] b, int i) { return u8(b,i) | u8(b,i+1) << 8 | u8(b,i+2) << 16 | u8(b,i+3) << 24; }
    private static int syncsafe(byte[] b, int i) { return (u8(b,i) & 0x7f) << 21 | (u8(b,i+1) & 0x7f) << 14 | (u8(b,i+2) & 0x7f) << 7 | (u8(b,i+3) & 0x7f); }

    /** ID3v2.2/2.3/2.4 USLT (unsynchronised lyrics) frame. */
    static String id3(byte[] b) {
        if (b.length < 10 || b[0] != 'I' || b[1] != 'D' || b[2] != '3') return null;
        int version = u8(b, 3), end = Math.min(b.length, 10 + syncsafe(b, 6)), at = 10;
        if ((u8(b, 5) & 0x40) != 0 && version >= 3) at += version == 4 ? syncsafe(b, 10) : be32(b, 10) + 4;
        int idLength = version == 2 ? 3 : 4, header = version == 2 ? 6 : 10;
        while (at + header <= end && b[at] != 0) {
            String id = new String(b, at, idLength, StandardCharsets.ISO_8859_1);
            int size = version == 2 ? (u8(b,at+3) << 16 | u8(b,at+4) << 8 | u8(b,at+5)) : version == 4 ? syncsafe(b, at + 4) : be32(b, at + 4);
            int body = at + header;
            if (size <= 0 || body + size > end) return null;
            if (id.equals("USLT") || id.equals("ULT")) return uslt(b, body, size);
            at = body + size;
        }
        return null;
    }
    private static String uslt(byte[] b, int at, int size) {
        int encoding = u8(b, at), end = at + size, i = at + 4;   // encoding byte + 3-byte language
        boolean wide = encoding == 1 || encoding == 2;
        // Skip the content descriptor, terminated by 0x00 (or 0x00 0x00 for UTF-16).
        if (wide) { while (i + 1 < end && !(b[i] == 0 && b[i+1] == 0)) i += 2; i += 2; }
        else { while (i < end && b[i] != 0) i++; i++; }
        if (i >= end) return null;
        int length = end - i;
        switch (encoding) {
            case 1: return Documents.text(Arrays.copyOfRange(b, i, end)).replace("\u0000", "");
            case 2: return new String(b, i, length, StandardCharsets.UTF_16BE).replace("\u0000", "");
            case 3: return new String(b, i, length, StandardCharsets.UTF_8).replace("\u0000", "");
            default: return Documents.text(Arrays.copyOfRange(b, i, end)).replace("\u0000", "");
        }
    }
    /** Vorbis comment (FLAC, Ogg Vorbis, Opus): length-prefixed "LYRICS=" or "UNSYNCEDLYRICS=". */
    static String vorbis(byte[] b) {
        for (String key : new String[]{"LYRICS=", "UNSYNCEDLYRICS="}) {
            byte[] k = key.getBytes(StandardCharsets.US_ASCII);
            for (int i = 4; i + k.length <= b.length; i++) {
                if (!matches(b, i, k, true)) continue;
                int length = le32(b, i - 4);
                if (length > k.length && i + length <= b.length)
                    return new String(b, i + k.length, length - k.length, StandardCharsets.UTF_8);
            }
        }
        return null;
    }
    /** MP4/M4A "©lyr" atom holding a "data" atom with UTF-8 text. */
    static String mp4(byte[] b) {
        byte[] k = {(byte) 0xA9, 'l', 'y', 'r'};
        byte[] data = {'d', 'a', 't', 'a'};
        // ©lyr | data-atom size | "data" | type flags | locale | text
        for (int i = 4; i + 20 <= b.length; i++) {
            if (!matches(b, i, k, false) || !matches(b, i + 8, data, false)) continue;
            int length = be32(b, i + 4) - 16;
            if (length > 0 && i + 20 + length <= b.length)
                return new String(b, i + 20, length, StandardCharsets.UTF_8);
        }
        return null;
    }
    private static boolean matches(byte[] b, int at, byte[] key, boolean ignoreCase) {
        for (int j = 0; j < key.length; j++) {
            int x = b[at + j], y = key[j];
            if (ignoreCase && x >= 'a' && x <= 'z') x -= 32;
            if (x != y) return false;
        }
        return true;
    }
}
