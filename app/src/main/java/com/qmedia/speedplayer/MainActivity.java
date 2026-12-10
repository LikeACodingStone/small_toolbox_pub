package com.qmedia.speedplayer;

import android.app.Activity;
import android.content.*;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.IBinder;
import android.provider.DocumentsContract;
import android.view.*;
import android.widget.*;
import java.util.*;

public final class MainActivity extends Activity implements PlayerService.Listener {
    private static final int PICK_FOLDER = 1;

    private PlayerService service;
    private boolean bound;
    private String pendingFolder;
    private Store store;

    private TextView folder, title, count, elapsed, remaining, duration, speed, status;
    private SeekBar seek;
    private ImageButton play, slower, faster;
    private Button delete;
    private ListView list;
    private final Adapter adapter = new Adapter();
    private boolean dragging;
    private int shownVersion = -1, shownIndex = -2;
    private String currentFolder = "";

    private final ServiceConnection connection = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName name, IBinder binder) {
            service = ((PlayerService.LocalBinder) binder).service();
            if (pendingFolder != null) { service.openFolder(pendingFolder); pendingFolder = null; }
            service.listen(MainActivity.this);
        }
        @Override public void onServiceDisconnected(ComponentName name) { service = null; }
    };

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        setContentView(R.layout.activity_main);
        store = new Store(this);
        ((ImageView) findViewById(R.id.icon)).setImageDrawable(getApplicationInfo().loadIcon(getPackageManager()));
        folder = findViewById(R.id.folder);
        title = findViewById(R.id.title);
        count = findViewById(R.id.count);
        elapsed = findViewById(R.id.elapsed);
        remaining = findViewById(R.id.remaining);
        duration = findViewById(R.id.duration);
        speed = findViewById(R.id.speed);
        status = findViewById(R.id.status);
        seek = findViewById(R.id.seek);
        play = findViewById(R.id.play);
        slower = findViewById(R.id.slower);
        faster = findViewById(R.id.faster);
        delete = findViewById(R.id.delete);
        list = findViewById(R.id.list);
        list.setAdapter(adapter);

        Button open = findViewById(R.id.open);
        open.setOnClickListener(v -> pickFolder());
        open.setOnLongClickListener(v -> {
            if (service != null) { service.rescan(); toast("Reading the folder again"); }
            return true;
        });
        play.setOnClickListener(v -> { if (service != null) service.toggle(); });
        findViewById(R.id.stop).setOnClickListener(v -> { if (service != null) service.stop(); });
        findViewById(R.id.previous).setOnClickListener(v -> { if (service != null) service.previous(); });
        findViewById(R.id.next).setOnClickListener(v -> { if (service != null) service.next(); });
        findViewById(R.id.rewind).setOnClickListener(v -> { if (service != null) service.skip(-10_000); });
        findViewById(R.id.forward).setOnClickListener(v -> { if (service != null) service.skip(10_000); });
        slower.setOnClickListener(v -> { if (service != null) service.changeSpeed(-1); });
        faster.setOnClickListener(v -> { if (service != null) service.changeSpeed(1); });
        findViewById(R.id.speed_box).setOnClickListener(v -> { if (service != null) service.setSpeed(PlayerService.NORMAL_SPEED); });
        delete.setOnClickListener(v -> { if (service != null) service.deleteCurrent(); });
        list.setOnItemClickListener((parent, view, position, id) -> { if (service != null) service.select(position); });
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar bar, int value, boolean fromUser) {
                if (fromUser) elapsed.setText(PlayerService.time(value));
            }
            @Override public void onStartTrackingTouch(SeekBar bar) { dragging = true; }
            @Override public void onStopTrackingTouch(SeekBar bar) {
                dragging = false;
                if (service != null) service.seekTo(bar.getProgress());
            }
        });
    }

    @Override protected void onStart() {
        super.onStart();
        Intent intent = new Intent(this, PlayerService.class);
        startForegroundService(intent);
        bound = bindService(intent, connection, BIND_AUTO_CREATE);
    }

    @Override protected void onStop() {
        if (service != null) service.listen(null);
        if (bound) { unbindService(connection); bound = false; }
        service = null;
        super.onStop();
    }

    private void pickFolder() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION | Intent.FLAG_GRANT_PREFIX_URI_PERMISSION);
        String last = store.folder();
        if (!last.isEmpty()) {
            try {
                Uri tree = Uri.parse(last);
                i.putExtra(DocumentsContract.EXTRA_INITIAL_URI,
                    DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree)));
            } catch (Exception ignored) { /* start wherever the picker likes */ }
        }
        try { startActivityForResult(i, PICK_FOLDER); }
        catch (ActivityNotFoundException e) { toast("No folder picker on this phone"); }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK_FOLDER || result != RESULT_OK || data == null || data.getData() == null) return;
        Uri tree = data.getData();
        int flags = data.getFlags() & (Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        try {
            getContentResolver().takePersistableUriPermission(tree, flags);
        } catch (SecurityException e) {
            toast("The folder could not be opened permanently");
        }
        if ((flags & Intent.FLAG_GRANT_WRITE_URI_PERMISSION) == 0) toast("Read-only folder: files cannot be deleted");
        if (service != null) service.openFolder(tree.toString());
        else pendingFolder = tree.toString();   // the service connects after onStart
    }

    // ------------------------------------------------------------------ rendering

    @Override public void changed(PlayerService.State s) {
        folder.setText(s.hasFolder ? s.folder : "Tap OPEN to choose a folder");
        title.setText(s.title);
        boolean hasTrack = s.index >= 0 && s.index < s.tracks.size();
        if (hasTrack) {
            String sub = s.tracks.get(s.index).folder();
            count.setText("File " + (s.index + 1) + " of " + s.tracks.size() + (sub.isEmpty() ? "" : " · " + sub));
        } else {
            count.setText(s.tracks.isEmpty() ? "" : s.tracks.size() + " files");
        }

        seek.setMax(Math.max(0, s.duration));
        seek.setEnabled(s.duration > 0);
        if (!dragging) {
            seek.setProgress(Math.min(s.position, Math.max(0, s.duration)));
            elapsed.setText(PlayerService.time(s.position));
        }
        duration.setText(s.duration > 0 ? PlayerService.time(s.duration) : "0:00");
        if (s.duration > 0) {
            int left = Math.max(0, s.duration - s.position) * 10 / s.speed;
            remaining.setText("−" + PlayerService.time(left) + (s.speed == PlayerService.NORMAL_SPEED ? " left" : " left at " + PlayerService.speedText(s.speed)));
        } else {
            remaining.setText("");
        }

        speed.setText(PlayerService.speedText(s.speed));
        setEnabled(slower, s.speed > PlayerService.MIN_SPEED);
        setEnabled(faster, s.speed < PlayerService.MAX_SPEED);

        play.setImageResource(s.playing ? R.drawable.ic_pause : R.drawable.ic_play);
        play.setContentDescription(s.playing ? "Pause" : "Play");
        delete.setEnabled(hasTrack && !s.busy);
        delete.setAlpha(delete.isEnabled() ? 1f : 0.4f);
        status.setText(s.status);

        boolean listChanged = s.tracksVersion != shownVersion || !s.folder.equals(currentFolder);
        if (listChanged || s.index != shownIndex) {
            adapter.update(s.tracks, s.index);
            if (s.index >= 0 && (listChanged || s.index < list.getFirstVisiblePosition() || s.index > list.getLastVisiblePosition()))
                list.setSelection(Math.max(0, s.index - 2));
            shownVersion = s.tracksVersion;
            shownIndex = s.index;
            currentFolder = s.folder;
        }
    }

    private static void setEnabled(View v, boolean enabled) {
        v.setEnabled(enabled);
        v.setAlpha(enabled ? 1f : 0.35f);
    }

    private void toast(String text) { Toast.makeText(this, text, Toast.LENGTH_SHORT).show(); }

    /** The file list; the current file is gold and shows where it was left. */
    private final class Adapter extends BaseAdapter {
        private List<Track> tracks = Collections.emptyList();
        private int current = -1;

        void update(List<Track> value, int index) { tracks = value; current = index; notifyDataSetChanged(); }

        @Override public int getCount() { return tracks.size(); }
        @Override public Object getItem(int position) { return tracks.get(position); }
        @Override public long getItemId(int position) { return position; }

        @Override public View getView(int position, View view, ViewGroup parent) {
            TextView row = (TextView) view;
            if (row == null) {
                row = new TextView(MainActivity.this);
                int pad = (int) (12 * getResources().getDisplayMetrics().density);
                row.setPadding(pad / 2, pad, pad / 2, pad);
                row.setTextSize(15);
                row.setMaxLines(2);
                row.setEllipsize(android.text.TextUtils.TruncateAt.MIDDLE);
            }
            Track t = tracks.get(position);
            boolean isCurrent = position == current;
            int saved = store.position(t.uri);
            row.setText((isCurrent ? "▶ " : "") + t.path + (saved > 0 && !isCurrent ? "   · " + PlayerService.time(saved) : ""));
            row.setTextColor(getColor(isCurrent ? R.color.gold : R.color.ink));
            row.setTypeface(null, isCurrent ? Typeface.BOLD : Typeface.NORMAL);
            return row;
        }
    }
}
