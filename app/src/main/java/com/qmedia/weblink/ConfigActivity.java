package com.qmedia.weblink;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;

/** The config screen: add, change and reorder the links. */
public class ConfigActivity extends Activity {
    private static final int EDIT = 1;
    private static final String DELETED = "deleted";
    private static final String DELETED_INDEX = "deletedIndex";

    private LinearLayout rows;
    /** The link that Undo brings back, or null. */
    private Link deleted;
    private int deletedIndex;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_config);
        rows = findViewById(R.id.rows);
        rows.setClipToOutline(true);
        findViewById(R.id.back).setOnClickListener(v -> finish());
        findViewById(R.id.add).setOnClickListener(v -> edit(0));
        findViewById(R.id.undo).setOnClickListener(v -> {
            Store.insert(this, deletedIndex, deleted);
            offerUndo(null, 0);
            render();
        });
        if (state != null) readDeleted(state);
    }

    @Override
    protected void onStart() {
        super.onStart();
        render();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (deleted != null) writeDeleted(state, deleted, deletedIndex);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == EDIT && result == RESULT_OK && data != null) readDeleted(data.getExtras());
    }

    /** What EditActivity returns after deleting a link. */
    static Intent deletedResult(Link link, int index) {
        Bundle extras = new Bundle();
        writeDeleted(extras, link, index);
        return new Intent().putExtras(extras);
    }

    private static void writeDeleted(Bundle bundle, Link link, int index) {
        try {
            bundle.putString(DELETED, link.toJson().toString());
            bundle.putInt(DELETED_INDEX, index);
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    private void readDeleted(Bundle bundle) {
        String json = bundle == null ? null : bundle.getString(DELETED);
        if (json == null) return;
        try {
            offerUndo(Link.fromJson(new JSONObject(json)), bundle.getInt(DELETED_INDEX));
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    private void offerUndo(Link link, int index) {
        deleted = link;
        deletedIndex = index;
        findViewById(R.id.undo_bar).setVisibility(link == null ? View.GONE : View.VISIBLE);
        if (link != null) this.<TextView>findViewById(R.id.undo_text).setText(getString(R.string.deleted, link.name));
    }

    private void edit(long id) {
        offerUndo(null, 0);
        startActivityForResult(new Intent(this, EditActivity.class).putExtra(EditActivity.EXTRA_ID, id), EDIT);
    }

    private void move(int from, int to) {
        offerUndo(null, 0);
        Store.move(this, from, to);
        render();
    }

    private void render() {
        List<Link> links = Store.load(this);
        while (rows.getChildCount() > links.size()) rows.removeViewAt(rows.getChildCount() - 1);
        while (rows.getChildCount() < links.size()) getLayoutInflater().inflate(R.layout.item_row, rows);
        for (int i = 0; i < links.size(); i++) {
            Link link = links.get(i);
            View row = rows.getChildAt(i);
            int index = i;
            row.findViewById(R.id.divider).setVisibility(i == 0 ? View.GONE : View.VISIBLE);
            row.<ImageView>findViewById(R.id.tile).setImageBitmap(Tiles.draw(this, link, 40));
            row.<TextView>findViewById(R.id.name).setText(link.name);
            row.<TextView>findViewById(R.id.host).setText(Urls.host(link.url));
            row.findViewById(R.id.edit).setOnClickListener(v -> edit(link.id));
            View up = row.findViewById(R.id.up);
            up.setEnabled(i > 0);
            up.setContentDescription(getString(R.string.move_up, link.name));
            up.setOnClickListener(v -> move(index, index - 1));
            View down = row.findViewById(R.id.down);
            down.setEnabled(i < links.size() - 1);
            down.setContentDescription(getString(R.string.move_down, link.name));
            down.setOnClickListener(v -> move(index, index + 1));
        }
    }
}
