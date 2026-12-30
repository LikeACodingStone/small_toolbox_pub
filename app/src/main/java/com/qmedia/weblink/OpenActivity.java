package com.qmedia.weblink;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Toast;

/** Opens the link that was tapped in the widget, without showing the app. */
public class OpenActivity extends Activity {
    static final String EXTRA_ID = "id";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Link link = Store.find(this, getIntent().getLongExtra(EXTRA_ID, 0));
        if (link != null) {
            Browser.open(this, link);
        } else {
            Toast.makeText(this, R.string.link_gone, Toast.LENGTH_SHORT).show();
        }
        finish();
    }
}
