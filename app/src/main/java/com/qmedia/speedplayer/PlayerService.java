package com.qmedia.speedplayer;

import android.app.*;
import android.content.*;
import android.media.*;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.net.Uri;
import android.os.*;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Plays the files of one folder. All player state lives on the main thread;
 * only folder scans and deletions run on the background executor.
 */
public final class PlayerService extends Service {
    /** Speed limits and step, in tenths: 0.6x .. 1.8x by 0.1. */
    public static final int MIN_SPEED = 6, MAX_SPEED = 18, NORMAL_SPEED = 10;
    private static final String CHANNEL = "playback";
    private static final int NOTIFICATION = 1;
    private static final int SKIP_MS = 10_000, SAVE_EVERY_MS = 2_000, IDLE_STOP_MS = 60_000;

    /** Immutable view of the player for the screen. */
    public static final class State {
        public String folder = "", title = "", status = "";
        public boolean hasFolder, playing, busy;
        public int position, duration, index = -1, speed = NORMAL_SPEED, tracksVersion;
        public List<Track> tracks = Collections.emptyList();
    }
    public interface Listener { void changed(State state); }
    public final class LocalBinder extends Binder { PlayerService service() { return PlayerService.this; } }

    private final IBinder binder = new LocalBinder();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private Store store;
    private Library library;
    private AudioManager audio;
    private AudioFocusRequest focus;
    private AudioAttributes attributes;
    private MediaSession session;
    private Listener listener;
    private boolean bound;

    private MediaPlayer player;
    private boolean prepared;
    /** The user wants sound: start as soon as the current file is prepared. */
    private boolean wantPlay;
    private boolean resumeAfterFocus;
    private List<Track> tracks = new ArrayList<>();
    private List<Track> tracksView = Collections.emptyList();
    private int tracksVersion;
    private int index = -1;
    private String folder = "";
    private int speed = NORMAL_SPEED;
    private String status = "";
    private boolean busy;
    /** A delete is running: the current file must not be opened again. */
    private boolean deleting;
    private int scanGeneration;
    private int failures;
    private long lastSave;
    private boolean ticking;

    private final BroadcastReceiver noisy = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) { if (isPlaying()) pause(); }
    };

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            boolean playing = isPlaying();
            if (listener == null && !playing) { ticking = false; return; }
            if (playing && SystemClock.elapsedRealtime() - lastSave >= SAVE_EVERY_MS) savePosition();
            publish(false);
            main.postDelayed(this, 500);
        }
    };

    private final Runnable idleStop = () -> { if (!bound && !isPlaying() && !wantPlay) shutdown(); };

    // ------------------------------------------------------------------ lifecycle

    @Override public void onCreate() {
        super.onCreate();
        store = new Store(this);
        library = new Library(getContentResolver());
        speed = clampSpeed(store.speed());
        audio = getSystemService(AudioManager.class);
        attributes = new AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build();
        focus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(attributes)
            .setOnAudioFocusChangeListener(this::focusChanged, main)
            .build();
        registerReceiver(noisy, new IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY));

        getSystemService(NotificationManager.class).createNotificationChannel(
            new NotificationChannel(CHANNEL, "Playback", NotificationManager.IMPORTANCE_LOW));
        session = new MediaSession(this, "SpeedPlayer");
        session.setCallback(new MediaSession.Callback() {
            @Override public void onPlay() { play(); }
            @Override public void onPause() { pause(); }
            @Override public void onStop() { stop(); }
            @Override public void onSkipToNext() { next(); }
            @Override public void onSkipToPrevious() { previous(); }
            @Override public void onFastForward() { skip(SKIP_MS); }
            @Override public void onRewind() { skip(-SKIP_MS); }
            @Override public void onSeekTo(long ms) { seekTo((int) ms); }
        });
        session.setActive(true);
        startForeground(NOTIFICATION, notification());

        folder = store.folder();
        if (!folder.isEmpty()) scan(true);
        else status = "Tap OPEN to choose a folder with audio files";
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if ("toggle".equals(action)) toggle();
        else if ("next".equals(action)) next();
        else if ("previous".equals(action)) previous();
        else if ("close".equals(action)) { pause(); if (!bound) shutdown(); }
        return START_NOT_STICKY;
    }

    @Override public IBinder onBind(Intent intent) { bound = true; main.removeCallbacks(idleStop); return binder; }
    @Override public void onRebind(Intent intent) { bound = true; main.removeCallbacks(idleStop); }
    @Override public boolean onUnbind(Intent intent) {
        bound = false;
        savePosition();
        main.removeCallbacks(idleStop);
        main.postDelayed(idleStop, IDLE_STOP_MS);
        return true;
    }

    @Override public void onTaskRemoved(Intent rootIntent) {
        savePosition();
        if (!isPlaying()) shutdown();
        super.onTaskRemoved(rootIntent);
    }

    @Override public void onDestroy() {
        savePosition();
        main.removeCallbacksAndMessages(null);
        scanGeneration++;
        releasePlayer();
        audio.abandonAudioFocusRequest(focus);
        try { unregisterReceiver(noisy); } catch (IllegalArgumentException ignored) { }
        session.release();
        io.shutdown();
        listener = null;
        super.onDestroy();
    }

    private void shutdown() {
        savePosition();
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }

    public void listen(Listener value) {
        listener = value;
        if (value != null) { publish(false); ensureTick(); }
    }

    // ------------------------------------------------------------------ folder

    /** A folder picked by the user: remember it and start at its last file and position. */
    public void openFolder(String tree) {
        savePosition();
        String old = folder;
        if (!old.isEmpty() && !old.equals(tree)) {
            try {
                getContentResolver().releasePersistableUriPermission(Uri.parse(old),
                    Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            } catch (Exception ignored) { /* the grant was already gone */ }
        }
        pauseQuietly();
        releasePlayer();
        folder = tree;
        store.folder(tree);
        setTracks(new ArrayList<>());
        index = -1;
        scan(false);
    }

    /** Re-read the current folder. */
    public void rescan() { if (!folder.isEmpty() && !busy && !deleting) { savePosition(); scan(isPlaying() || wantPlay); } }

    private void scan(boolean keepPlaying) {
        final int generation = ++scanGeneration;
        final String tree = folder;
        final String keepUri = index >= 0 && index < tracks.size() ? tracks.get(index).uri : store.current(tree);
        busy = true;
        status = "Reading folder…";
        publish(true);
        io.execute(() -> {
            List<Track> found = null;
            String error = null;
            try { found = library.scan(Uri.parse(tree)); }
            catch (Exception e) { error = message(e); }
            final List<Track> result = found;
            final String problem = error;
            main.post(() -> {
                if (generation != scanGeneration) return;
                busy = false;
                if (result == null) {
                    status = "Cannot read the folder (" + problem + "). Tap OPEN to choose it again.";
                    publish(true);
                    return;
                }
                boolean sameFile = index >= 0 && index < tracks.size() && player != null;
                setTracks(result);
                failures = 0;
                if (result.isEmpty()) {
                    releasePlayer();
                    index = -1;
                    status = "No audio files in this folder";
                    publish(true);
                    return;
                }
                int at = indexOf(keepUri);
                if (sameFile && at >= 0) {            // the playing file is still there: keep it going
                    index = at;
                    status = result.size() + " audio files";
                    publish(true);
                    return;
                }
                int saved = at >= 0 ? store.position(result.get(at).uri) : 0;
                status = result.size() + " audio files" + (saved > 0 ? " · resuming at " + time(saved) : "");
                load(at >= 0 ? at : 0, keepPlaying);
            });
        });
    }

    private void setTracks(List<Track> list) {
        tracks = list;
        tracksView = Collections.unmodifiableList(new ArrayList<>(list));
        tracksVersion++;
    }

    private int indexOf(String uri) {
        if (uri == null || uri.isEmpty()) return -1;
        for (int i = 0; i < tracks.size(); i++) if (tracks.get(i).uri.equals(uri)) return i;
        return -1;
    }

    // ------------------------------------------------------------------ player

    private void load(int i, boolean autoplay) {
        releasePlayer();
        if (i < 0 || i >= tracks.size()) { index = -1; wantPlay = false; publish(true); return; }
        index = i;
        final Track track = tracks.get(i);
        store.current(folder, track.uri);
        wantPlay = autoplay;
        final MediaPlayer p = new MediaPlayer();
        player = p;
        p.setAudioAttributes(attributes);
        p.setWakeMode(this, PowerManager.PARTIAL_WAKE_LOCK);
        p.setOnPreparedListener(mp -> {
            if (player != mp) return;
            prepared = true;
            failures = 0;
            int saved = store.position(track.uri), duration = mp.getDuration();
            if (saved > 0 && (duration <= 0 || saved < duration - 1000)) mp.seekTo(saved, MediaPlayer.SEEK_CLOSEST);
            if (wantPlay) startPlayback(); else publish(true);
        });
        p.setOnCompletionListener(mp -> {
            if (player != mp) return;
            store.position(track.uri, 0);
            if (index + 1 < tracks.size()) {
                load(index + 1, true);
            } else {
                wantPlay = false;
                audio.abandonAudioFocusRequest(focus);
                status = "Finished the last file in the folder";
                publish(true);
            }
        });
        p.setOnErrorListener((mp, what, extra) -> {
            if (player == mp) cannotPlay(track);
            return true;
        });
        try {
            p.setDataSource(this, track.uri());
            p.prepareAsync();
        } catch (Exception e) {
            cannotPlay(track);
            return;
        }
        publish(true);
    }

    /** Skip a file that cannot be played, without looping forever over a folder of broken files. */
    private void cannotPlay(Track track) {
        boolean keepGoing = wantPlay;
        releasePlayer();
        failures++;
        status = "Cannot play " + track.name;
        if (keepGoing && failures < tracks.size() && index + 1 < tracks.size()) {
            // Posted, not called: a long run of broken files must not grow the stack.
            final int version = tracksVersion, from = index;
            wantPlay = true;
            status = "Skipped (cannot play): " + track.name;
            main.post(() -> { if (tracksVersion == version && index == from && player == null && wantPlay) load(from + 1, true); });
        } else {
            wantPlay = false;
        }
        publish(true);
    }

    private void releasePlayer() {
        if (player != null) {
            MediaPlayer p = player;
            player = null;
            try { p.release(); } catch (Exception ignored) { }
        }
        prepared = false;
    }

    private void startPlayback() {
        if (player == null || !prepared) { wantPlay = true; return; }
        if (audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            wantPlay = false;
            status = "Another app is using the audio";
            publish(true);
            return;
        }
        wantPlay = true;
        resumeAfterFocus = false;
        player.setVolume(1f, 1f);
        // After preparing, a non-zero speed in setPlaybackParams also starts playback.
        if (!applySpeed()) status = "This file cannot change speed; playing at 1.0×";
        if (!player.isPlaying()) player.start();
        lastSave = SystemClock.elapsedRealtime();
        ensureTick();
        publish(true);
    }

    /** Set the speed on the prepared player, keeping the pitch. */
    private boolean applySpeed() {
        try {
            player.setPlaybackParams(new PlaybackParams().allowDefaults().setSpeed(speed / 10f).setPitch(1f));
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    public boolean isPlaying() {
        try { return player != null && prepared && player.isPlaying(); }
        catch (IllegalStateException e) { return false; }
    }

    /** Pause without abandoning audio focus or changing the status line. */
    private void pauseQuietly() {
        wantPlay = false;
        resumeAfterFocus = false;
        if (isPlaying()) player.pause();
        savePosition();
    }

    private void savePosition() {
        lastSave = SystemClock.elapsedRealtime();
        if (player == null || !prepared || index < 0 || index >= tracks.size()) return;
        try { store.position(tracks.get(index).uri, player.getCurrentPosition()); }
        catch (IllegalStateException ignored) { }
    }

    private void focusChanged(int change) {
        switch (change) {
            case AudioManager.AUDIOFOCUS_GAIN:
                if (player != null) player.setVolume(1f, 1f);
                if (resumeAfterFocus) { resumeAfterFocus = false; startPlayback(); }
                break;
            case AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK:
                if (player != null) player.setVolume(0.2f, 0.2f);
                break;
            case AudioManager.AUDIOFOCUS_LOSS_TRANSIENT:
                if (isPlaying()) { pauseQuietly(); resumeAfterFocus = true; publish(true); }
                break;
            default:
                pause();
        }
    }

    // ------------------------------------------------------------------ commands from the screen

    public void play() {
        if (deleting) return;
        if (tracks.isEmpty()) { status = folder.isEmpty() ? "Tap OPEN to choose a folder" : "No audio files to play"; publish(true); return; }
        if (player == null) load(index < 0 ? 0 : index, true);
        else startPlayback();
    }

    public void pause() {
        pauseQuietly();
        audio.abandonAudioFocusRequest(focus);
        publish(true);
    }

    public void toggle() { if (isPlaying() || wantPlay) pause(); else play(); }

    /** Stop: pause and go back to the start of the file. */
    public void stop() {
        pauseQuietly();
        audio.abandonAudioFocusRequest(focus);
        if (player != null && prepared) {
            player.seekTo(0);
            if (index >= 0) store.position(tracks.get(index).uri, 0);
            status = "Stopped";
        }
        publish(true);
    }

    public void seekTo(int ms) {
        if (deleting || player == null || !prepared) return;
        int duration = player.getDuration();
        ms = Math.max(0, duration > 0 ? Math.min(ms, duration - 200) : ms);
        player.seekTo(ms, MediaPlayer.SEEK_CLOSEST);
        if (index >= 0) store.position(tracks.get(index).uri, ms);
        publish(true);
    }

    public void skip(int deltaMs) {
        if (player == null || !prepared) return;
        seekTo(player.getCurrentPosition() + deltaMs);
    }

    public void next() {
        if (deleting) return;
        if (index + 1 >= tracks.size()) { status = "This is the last file"; publish(true); return; }
        boolean playing = isPlaying() || wantPlay;
        savePosition();
        load(index + 1, playing);
    }

    /** Back to the start of this file; when already near the start, to the previous file. */
    public void previous() {
        if (deleting) return;
        if (player != null && prepared && player.getCurrentPosition() > 5000) { seekTo(0); return; }
        if (index <= 0) { seekTo(0); return; }
        boolean playing = isPlaying() || wantPlay;
        savePosition();
        load(index - 1, playing);
    }

    public void select(int i) {
        if (deleting || i < 0 || i >= tracks.size()) return;
        if (i == index && player != null) { if (!isPlaying()) play(); return; }
        savePosition();
        load(i, true);
    }

    public void changeSpeed(int deltaTenths) { setSpeed(speed + deltaTenths); }

    public void setSpeed(int tenths) {
        speed = clampSpeed(tenths);
        store.speed(speed);
        // Only a playing player gets the new speed now: setting it on a paused one would start it.
        if (isPlaying() && !applySpeed()) status = "This file cannot change speed";
        publish(true);
    }

    /** Permanently delete the current file, then continue with the next one. */
    public void deleteCurrent() {
        if (busy) return;
        if (index < 0 || index >= tracks.size()) { status = "No file to delete"; publish(true); return; }
        final Track track = tracks.get(index);
        final int at = index;
        final boolean resume = isPlaying() || wantPlay;
        savePosition();
        releasePlayer();             // close the file before deleting it
        busy = true;
        deleting = true;
        status = "Deleting " + track.name + "…";
        publish(true);
        final int generation = scanGeneration;
        io.execute(() -> {
            String error = null;
            try { library.delete(track.uri()); }
            catch (Exception e) { error = message(e); }
            final String problem = error;
            main.post(() -> {
                busy = false;
                deleting = false;
                if (generation != scanGeneration) { publish(true); return; }   // another folder was opened meanwhile
                if (problem != null) {
                    load(at, resume);
                    status = "Cannot delete " + track.name + ": " + problem;
                    publish(true);
                    return;
                }
                store.forget(track.uri);
                List<Track> rest = new ArrayList<>(tracks);
                rest.remove(at);
                setTracks(rest);
                if (rest.isEmpty()) {
                    index = -1;
                    wantPlay = false;
                    audio.abandonAudioFocusRequest(focus);
                    store.current(folder, "");
                    status = "Deleted " + track.name + " · no audio files left";
                    publish(true);
                    return;
                }
                load(at < rest.size() ? at : 0, resume);
                status = "Deleted " + track.name;
                publish(true);
            });
        });
    }

    // ------------------------------------------------------------------ state out

    private void ensureTick() {
        if (ticking) return;
        ticking = true;
        main.post(tick);
    }

    private State state() {
        State s = new State();
        s.hasFolder = !folder.isEmpty();
        s.folder = s.hasFolder ? Library.label(folder) : "No folder";
        s.tracks = tracksView;
        s.tracksVersion = tracksVersion;
        s.index = index;
        s.title = index >= 0 && index < tracks.size() ? tracks.get(index).name
            : s.hasFolder ? "" : "No folder open";
        s.status = status;
        s.busy = busy;
        s.speed = speed;
        s.playing = isPlaying();
        if (player != null && prepared) {
            try { s.position = player.getCurrentPosition(); s.duration = player.getDuration(); }
            catch (IllegalStateException ignored) { }
        } else if (index >= 0 && index < tracks.size()) {
            s.position = store.position(tracks.get(index).uri);
        }
        return s;
    }

    /** Push the state to the screen; full = also refresh the notification and media session. */
    private void publish(boolean full) {
        State s = state();
        Listener l = listener;
        if (l != null) l.changed(s);
        if (!full) return;
        session.setPlaybackState(new PlaybackState.Builder()
            .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_PLAY_PAUSE
                | PlaybackState.ACTION_STOP | PlaybackState.ACTION_SKIP_TO_NEXT | PlaybackState.ACTION_SKIP_TO_PREVIOUS
                | PlaybackState.ACTION_SEEK_TO | PlaybackState.ACTION_FAST_FORWARD | PlaybackState.ACTION_REWIND)
            .setState(s.playing ? PlaybackState.STATE_PLAYING : PlaybackState.STATE_PAUSED,
                s.position, s.playing ? speed / 10f : 0f)
            .build());
        session.setMetadata(new MediaMetadata.Builder()
            .putString(MediaMetadata.METADATA_KEY_TITLE, s.title)
            .putString(MediaMetadata.METADATA_KEY_ALBUM, s.folder)
            .putLong(MediaMetadata.METADATA_KEY_DURATION, s.duration)
            .build());
        getSystemService(NotificationManager.class).notify(NOTIFICATION, notification());
    }

    private Notification notification() {
        boolean playing = isPlaying();
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
            PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        String title = index >= 0 && index < tracks.size() ? tracks.get(index).name : getString(R.string.app_name);
        Notification.Builder b = new Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_ring)
            .setContentTitle(title)
            .setContentText(speedText(speed) + (folder.isEmpty() ? "" : " · " + Library.label(folder)))
            .setContentIntent(open)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setOngoing(playing)
            .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken()).setShowActionsInCompactView(0, 1, 2));
        b.addAction(action(R.drawable.ic_previous, "Previous", "previous", 0));
        b.addAction(playing ? action(R.drawable.ic_pause, "Pause", "toggle", 1) : action(R.drawable.ic_play, "Play", "toggle", 1));
        b.addAction(action(R.drawable.ic_next, "Next", "next", 2));
        b.addAction(action(R.drawable.ic_close, "Close", "close", 3));
        return b.build();
    }

    private Notification.Action action(int icon, String label, String command, int request) {
        PendingIntent intent = PendingIntent.getService(this, request,
            new Intent(this, PlayerService.class).setAction(command),
            PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        return new Notification.Action.Builder(android.graphics.drawable.Icon.createWithResource(this, icon), label, intent).build();
    }

    // ------------------------------------------------------------------ helpers

    static int clampSpeed(int tenths) { return Math.max(MIN_SPEED, Math.min(MAX_SPEED, tenths)); }

    static String speedText(int tenths) { return (tenths / 10) + "." + (tenths % 10) + "×"; }

    static String time(int ms) {
        int s = Math.max(0, ms / 1000), h = s / 3600, m = (s / 60) % 60, sec = s % 60;
        return h > 0 ? String.format(Locale.US, "%d:%02d:%02d", h, m, sec) : String.format(Locale.US, "%d:%02d", m, sec);
    }

    private static String message(Exception e) {
        String m = e.getMessage();
        return m == null || m.isEmpty() ? e.getClass().getSimpleName() : m;
    }
}
