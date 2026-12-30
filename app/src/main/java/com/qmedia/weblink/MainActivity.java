package com.qmedia.weblink;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.GridView;
import android.widget.ImageView;
import android.widget.TextView;

import java.util.List;

/** Home: every link as a tile, one tap opens it. */
public class MainActivity extends Activity {
    private GridView grid;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_main);
        grid = findViewById(R.id.links);
        grid.setEmptyView(findViewById(R.id.empty));
        findViewById(R.id.config).setOnClickListener(v -> startActivity(new Intent(this, ConfigActivity.class)));
    }

    @Override
    protected void onStart() {
        super.onStart();
        int position = grid.getFirstVisiblePosition();
        grid.setAdapter(new LinkAdapter(Store.load(this)));
        grid.setSelection(position);
    }

    private final class LinkAdapter extends BaseAdapter {
        private final List<Link> links;

        LinkAdapter(List<Link> links) {
            this.links = links;
        }

        @Override
        public int getCount() {
            return links.size();
        }

        @Override
        public Link getItem(int position) {
            return links.get(position);
        }

        @Override
        public long getItemId(int position) {
            return links.get(position).id;
        }

        @Override
        public View getView(int position, View view, ViewGroup parent) {
            if (view == null) view = getLayoutInflater().inflate(R.layout.item_link, parent, false);
            Link link = getItem(position);
            view.<ImageView>findViewById(R.id.tile).setImageBitmap(Tiles.draw(MainActivity.this, link, 56));
            view.<TextView>findViewById(R.id.name).setText(link.name);
            view.setOnClickListener(v -> Browser.open(MainActivity.this, link));
            return view;
        }
    }
}
