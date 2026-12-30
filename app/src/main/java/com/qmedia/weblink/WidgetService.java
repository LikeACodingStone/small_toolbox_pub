package com.qmedia.weblink;

import android.content.Context;
import android.content.Intent;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;

import java.util.ArrayList;
import java.util.List;

/** Supplies the links to the widget's grid. */
public class WidgetService extends RemoteViewsService {
    @Override
    public RemoteViewsFactory onGetViewFactory(Intent intent) {
        return new Factory(getApplicationContext());
    }

    private static final class Factory implements RemoteViewsFactory {
        private final Context context;
        private List<Link> links = new ArrayList<>();

        Factory(Context context) {
            this.context = context;
        }

        @Override
        public void onCreate() {}

        @Override
        public void onDataSetChanged() {
            links = Store.load(context);
        }

        @Override
        public void onDestroy() {}

        @Override
        public int getCount() {
            return links.size();
        }

        @Override
        public RemoteViews getViewAt(int position) {
            RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_item);
            // The list may have become shorter since getCount().
            if (position >= links.size()) return views;
            Link link = links.get(position);
            views.setImageViewBitmap(R.id.tile, Tiles.draw(context, link, 48));
            views.setTextViewText(R.id.name, link.name);
            views.setOnClickFillInIntent(R.id.item, new Intent().putExtra(OpenActivity.EXTRA_ID, link.id));
            return views;
        }

        @Override
        public RemoteViews getLoadingView() {
            return null;
        }

        @Override
        public int getViewTypeCount() {
            return 1;
        }

        @Override
        public long getItemId(int position) {
            return position < links.size() ? links.get(position).id : 0;
        }

        @Override
        public boolean hasStableIds() {
            return true;
        }
    }
}
