package com.qmedia.weblink;

import android.app.Activity;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.View;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Lets the user pick one of the built-in icons. */
public class IconActivity extends Activity {
    /** The chosen icon id, in both directions. Empty means the first letter. */
    static final String EXTRA_ICON = "icon";

    private LinearLayout groups;
    private String current;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_icon);
        groups = findViewById(R.id.groups);
        current = getIntent().getStringExtra(EXTRA_ICON);
        findViewById(R.id.back).setOnClickListener(v -> finish());
        findViewById(R.id.letter).setOnClickListener(v -> choose(""));
    }

    @Override
    protected void onPostCreate(Bundle state) {
        super.onPostCreate(state);
        EditText search = findViewById(R.id.search);
        search.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {}

            @Override
            public void afterTextChanged(Editable text) {
                show(text.toString());
            }
        });
        show(search.getText().toString());
    }

    private void choose(String icon) {
        setResult(RESULT_OK, new Intent().putExtra(EXTRA_ICON, icon));
        finish();
    }

    private void show(String query) {
        String word = query.trim().toLowerCase(Locale.ROOT);
        groups.removeAllViews();
        for (Icons.Group group : Icons.GROUPS) {
            List<Icons.Icon> found = new ArrayList<>();
            for (Icons.Icon icon : group.icons) {
                String text = icon.id.replace('_', ' ') + " " + icon.label + " " + group.name;
                if (text.toLowerCase(Locale.ROOT).contains(word)) found.add(icon);
            }
            if (!found.isEmpty()) addGroup(group.name, found);
        }
        findViewById(R.id.none).setVisibility(groups.getChildCount() == 0 ? View.VISIBLE : View.GONE);
    }

    private void addGroup(String title, List<Icons.Icon> icons) {
        TextView heading = new TextView(this, null, 0, R.style.Label);
        heading.setText(title);
        heading.setTextColor(getColor(R.color.muted));
        LinearLayout.LayoutParams headingParams = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        headingParams.setMargins(dp(8), dp(20), dp(8), 0);
        groups.addView(heading, headingParams);

        int columns = Math.max(4, (getResources().getConfiguration().screenWidthDp - 24) / 66);
        LinearLayout row = null;
        for (int i = 0; i < icons.size() || i % columns != 0; i++) {
            if (i % columns == 0) {
                row = new LinearLayout(this);
                LinearLayout.LayoutParams rowParams = new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT, dp(60));
                rowParams.topMargin = dp(8);
                groups.addView(row, rowParams);
            }
            // Empty views fill up the last row, so its icons keep their size.
            View cell = i < icons.size() ? iconButton(icons.get(i)) : new View(this);
            LinearLayout.LayoutParams cellParams = new LinearLayout.LayoutParams(
                    0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
            if (i % columns != 0) cellParams.setMarginStart(dp(8));
            row.addView(cell, cellParams);
        }
    }

    private ImageButton iconButton(Icons.Icon icon) {
        boolean chosen = icon.id.equals(current);
        ImageButton button = new ImageButton(this);
        button.setBackgroundResource(R.drawable.bg_icon);
        button.setPadding(0, dp(16), 0, dp(16));
        button.setScaleType(ImageView.ScaleType.FIT_CENTER);
        button.setImageResource(icon.drawable);
        button.setImageTintList(ColorStateList.valueOf(getColor(chosen ? R.color.surface : R.color.ink)));
        button.setContentDescription(icon.label);
        button.setSelected(chosen);
        button.setOnClickListener(v -> choose(icon.id));
        return button;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
