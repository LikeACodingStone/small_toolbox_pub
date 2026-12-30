package com.qmedia.weblink;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.widget.RemoteViews;

/** Home screen widget: a scrolling, resizable grid of all links. */
public class LinkWidget extends AppWidgetProvider {
    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) {
            RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget);
            // The data makes the intent different for each widget; extras alone would not.
            Intent service = new Intent(context, WidgetService.class).setData(Uri.parse("widget:" + id));
            views.setRemoteAdapter(R.id.links, service);
            views.setEmptyView(R.id.links, R.id.empty);

            // Each item adds its link id to this intent, so it has to be mutable. It names its target class.
            int mutable = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S ? PendingIntent.FLAG_MUTABLE : 0;
            views.setPendingIntentTemplate(R.id.links, PendingIntent.getActivity(context, 0,
                    new Intent(context, OpenActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                    PendingIntent.FLAG_UPDATE_CURRENT | mutable));
            views.setOnClickPendingIntent(R.id.empty, PendingIntent.getActivity(context, 1,
                    new Intent(context, ConfigActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
            manager.updateAppWidget(id, views);
        }
    }

    /** Reloads the links in every widget. */
    static void refresh(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        // Null on devices without widget support.
        if (manager == null) return;
        int[] ids = manager.getAppWidgetIds(new ComponentName(context, LinkWidget.class));
        manager.notifyAppWidgetViewDataChanged(ids, R.id.links);
    }
}
