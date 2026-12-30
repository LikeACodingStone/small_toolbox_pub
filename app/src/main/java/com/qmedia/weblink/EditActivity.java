package com.qmedia.weblink;

import android.app.Activity;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Adds a link, or changes or deletes an existing one. */
public class EditActivity extends Activity {
    /** The link to change, or 0 to add one. */
    static final String EXTRA_ID = "id";
    private static final int PICK_ICON = 1;

    /** Working copy. Its name and url are only filled in when saving. */
    private Link draft;
    private EditText url;
    private EditText name;
    private TextView urlHelp;
    private LinearLayout colours;
    /** True once the name was typed by hand, so the address no longer changes it. */
    private boolean named;
    private boolean fillingName;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_edit);
        url = findViewById(R.id.url);
        name = findViewById(R.id.name);
        urlHelp = findViewById(R.id.url_help);
        colours = findViewById(R.id.colours);

        draft = Store.find(this, getIntent().getLongExtra(EXTRA_ID, 0));
        if (draft == null) {
            draft = new Link();
            draft.color = Tiles.COLORS[Store.load(this).size() % Tiles.COLORS.length];
        } else {
            named = true;
            url.setText(draft.url);
            name.setText(draft.name);
            this.<TextView>findViewById(R.id.heading).setText(R.string.edit_link);
            findViewById(R.id.delete).setVisibility(View.VISIBLE);
        }
        if (state != null) {
            named = state.getBoolean("named");
            draft.color = state.getInt("color");
            draft.icon = state.getString("icon");
        } else if (draft.id == 0) {
            url.requestFocus();
        }

        addColours();
        findViewById(R.id.back).setOnClickListener(v -> finish());
        findViewById(R.id.icon).setOnClickListener(v -> {
            // Otherwise the keyboard comes back afterwards and covers the colours.
            url.clearFocus();
            name.clearFocus();
            startActivityForResult(new Intent(this, IconActivity.class)
                    .putExtra(IconActivity.EXTRA_ICON, draft.icon), PICK_ICON);
        });
        findViewById(R.id.save).setOnClickListener(v -> save());
        findViewById(R.id.delete).setOnClickListener(v -> delete());
    }

    /** Runs after the text fields got their saved text back, which must not count as typing. */
    @Override
    protected void onPostCreate(Bundle state) {
        super.onPostCreate(state);
        url.addTextChangedListener(new AfterChange() {
            @Override
            public void afterTextChanged(Editable text) {
                showUrlHelp(false);
                if (named) return;
                fillingName = true;
                name.setText(Urls.guessName(text.toString()));
                fillingName = false;
            }
        });
        name.addTextChangedListener(new AfterChange() {
            @Override
            public void afterTextChanged(Editable text) {
                if (!fillingName) named = text.length() > 0;
                showTile();
            }
        });
        showTile();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putBoolean("named", named);
        state.putInt("color", draft.color);
        state.putString("icon", draft.icon);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request != PICK_ICON || result != RESULT_OK || data == null) return;
        draft.icon = data.getStringExtra(IconActivity.EXTRA_ICON);
        showTile();
    }

    private void addColours() {
        float density = getResources().getDisplayMetrics().density;
        int size = Math.round(48 * density);
        for (int i = 0; i < Tiles.COLORS.length; i++) {
            if (i > 0) colours.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1));
            int color = Tiles.COLORS[i];
            ImageButton button = new ImageButton(this);
            button.setBackground(getDrawable(R.drawable.bg_letter).mutate());
            button.setBackgroundTintList(ColorStateList.valueOf(color));
            button.setScaleType(ImageView.ScaleType.CENTER);
            button.setContentDescription(Tiles.COLOR_NAMES[i]);
            button.setTag(color);
            button.setOnClickListener(v -> {
                draft.color = color;
                showTile();
            });
            colours.addView(button, new LinearLayout.LayoutParams(size, ViewGroup.LayoutParams.MATCH_PARENT));
        }
    }

    /** Shows the chosen icon and colour. */
    private void showTile() {
        draft.name = name.getText().toString();
        this.<ImageView>findViewById(R.id.tile).setImageBitmap(Tiles.draw(this, draft, 48));
        Icons.Icon icon = Icons.find(draft.icon);
        this.<TextView>findViewById(R.id.icon_label).setText(icon == null ? getString(R.string.first_letter) : icon.label);
        for (int i = 0; i < colours.getChildCount(); i++) {
            if (!(colours.getChildAt(i) instanceof ImageButton)) continue;
            ImageButton button = (ImageButton) colours.getChildAt(i);
            boolean chosen = button.getTag().equals(draft.color);
            button.setSelected(chosen);
            button.setImageResource(chosen ? R.drawable.ui_check : 0);
        }
    }

    private void showUrlHelp(boolean error) {
        urlHelp.setText(error ? R.string.bad_address : R.string.https_added);
        urlHelp.setTextColor(getColor(error ? R.color.danger : R.color.muted));
    }

    private void save() {
        String address = Urls.normalize(url.getText().toString());
        if (address == null) {
            showUrlHelp(true);
            url.requestFocus();
            return;
        }
        draft.url = address;
        draft.name = name.getText().toString().trim();
        if (draft.name.isEmpty()) draft.name = Urls.guessName(address);
        Store.put(this, draft);
        finish();
    }

    private void delete() {
        // Undo brings back the saved link, not the unsaved changes on this screen.
        Link saved = Store.find(this, draft.id);
        if (saved != null) setResult(RESULT_OK, ConfigActivity.deletedResult(saved, Store.remove(this, saved.id)));
        finish();
    }

    private abstract static class AfterChange implements TextWatcher {
        @Override
        public void beforeTextChanged(CharSequence text, int start, int count, int after) {}

        @Override
        public void onTextChanged(CharSequence text, int start, int before, int count) {}
    }
}
