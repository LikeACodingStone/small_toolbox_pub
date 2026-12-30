package com.qmedia.weblink;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.widget.Toast;

/** Opens a link in the phone's browser, or in the app that handles that site. */
final class Browser {
    private Browser() {}

    static void open(Activity activity, Link link) {
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(link.url))
                    .addCategory(Intent.CATEGORY_BROWSABLE)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(activity, R.string.no_browser, Toast.LENGTH_LONG).show();
        }
    }
}
