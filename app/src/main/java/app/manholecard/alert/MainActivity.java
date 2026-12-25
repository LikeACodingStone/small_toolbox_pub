package app.manholecard.alert;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.function.IntConsumer;

public class MainActivity extends Activity implements LocationListener {
    private static final int MAX_ROWS = 100;

    private final List<Spot> shown = new ArrayList<>();
    private ArrayAdapter<Spot> adapter;
    private Prefs prefs;
    private Set<String> collected;
    private Location here;
    private LocationManager locations;
    private Button toggle;
    private EditText search;
    private CheckBox hideCollected;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = new Prefs(this);
        locations = getSystemService(LocationManager.class);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setFitsSystemWindows(true);
        int pad = (int) (12 * getResources().getDisplayMetrics().density);
        root.setPadding(pad, pad, pad, pad);

        toggle = new Button(this);
        toggle.setOnClickListener(v -> toggle());
        root.addView(toggle);

        addRadiusChoice(root, R.string.radius_exact, prefs.radius(), prefs::setRadius);
        addRadiusChoice(root, R.string.radius_approximate,
                prefs.approximateRadius(), prefs::setApproximateRadius);

        search = new EditText(this);
        search.setHint(R.string.search);
        search.setSingleLine();
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void afterTextChanged(Editable s) { refresh(); }
        });
        root.addView(search);

        hideCollected = new CheckBox(this);
        hideCollected.setText(R.string.hide_collected);
        hideCollected.setOnCheckedChangeListener((v, on) -> refresh());
        root.addView(hideCollected);

        ListView list = new ListView(this);
        adapter = new ArrayAdapter<Spot>(this, android.R.layout.simple_list_item_2,
                android.R.id.text1, shown) {
            @Override
            public View getView(int position, View reuse, ViewGroup parent) {
                View row = reuse != null ? reuse : getLayoutInflater()
                        .inflate(android.R.layout.simple_list_item_2, parent, false);
                Spot s = shown.get(position);
                String title = (collected.contains(s.card) ? "✓ " : "") + s.town + "  " + s.series;
                if (here != null) title += "  ·  " + Geo.format(distance(s));
                ((TextView) row.findViewById(android.R.id.text1)).setText(title);
                ((TextView) row.findViewById(android.R.id.text2)).setText(s.place);
                return row;
            }
        };
        list.setAdapter(adapter);
        list.setOnItemClickListener((p, v, position, id) -> detail(shown.get(position)));
        root.addView(list, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));

        TextView source = new TextView(this);
        source.setText(R.string.source);
        source.setTextSize(11);
        root.addView(source);
        setContentView(root);

        openFrom(getIntent());
    }

    private void addRadiusChoice(LinearLayout root, int title, int current, IntConsumer save) {
        TextView label = new TextView(this);
        label.setText(title);
        root.addView(label);
        RadioGroup group = new RadioGroup(this);
        group.setOrientation(RadioGroup.HORIZONTAL);
        for (int metres : new int[]{300, 500, 1000, 2000}) {
            RadioButton b = new RadioButton(this);
            b.setId(View.generateViewId());
            b.setText(Geo.format(metres));
            group.addView(b);
            b.setChecked(current == metres);
            b.setOnClickListener(v -> save.accept(metres));
        }
        root.addView(group);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        openFrom(intent);
    }

    private void openFrom(Intent intent) {
        String id = intent.getStringExtra(AlertService.EXTRA_SPOT);
        if (id == null) return;
        collected = prefs.collected();
        Spot s = Spot.byId(this, id);
        if (s != null) detail(s);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (hasLocation()) watch(); else requestNeeded();
        label(AlertService.running);
        refresh();
    }

    @Override
    protected void onPause() {
        super.onPause();
        locations.removeUpdates(this);
    }

    private boolean granted(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasLocation() {
        return granted(Manifest.permission.ACCESS_FINE_LOCATION);
    }

    private boolean hasNotifications() {
        return Build.VERSION.SDK_INT < 33 || granted(Manifest.permission.POST_NOTIFICATIONS);
    }

    private boolean asked;

    private void requestNeeded() {
        if (asked) return; // avoid looping on a denial
        asked = true;
        List<String> wanted = new ArrayList<>();
        wanted.add(Manifest.permission.ACCESS_FINE_LOCATION);
        wanted.add(Manifest.permission.ACCESS_COARSE_LOCATION);
        if (Build.VERSION.SDK_INT >= 33) wanted.add(Manifest.permission.POST_NOTIFICATIONS);
        requestPermissions(wanted.toArray(new String[0]), 1);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        if (hasLocation()) watch();
    }

    @SuppressLint("MissingPermission")
    private void watch() {
        for (String provider : new String[]{LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER}) {
            if (!locations.getAllProviders().contains(provider)) continue;
            Location last = locations.getLastKnownLocation(provider);
            if (last != null && (here == null || last.getTime() > here.getTime())) here = last;
            locations.requestLocationUpdates(provider, 5_000, 20, this);
        }
    }

    private void toggle() {
        Intent service = new Intent(this, AlertService.class);
        if (AlertService.running) {
            stopService(service);
            label(false);
            return;
        }
        if (!hasLocation() || !hasNotifications()) {
            Toast.makeText(this, hasLocation() ? R.string.need_notification : R.string.need_location,
                    Toast.LENGTH_LONG).show();
            asked = false;
            requestNeeded();
            return;
        }
        startForegroundService(service);
        label(true);
    }

    private void label(boolean on) {
        toggle.setText(on ? R.string.stop : R.string.start);
    }

    private double distance(Spot s) {
        return Geo.distance(here.getLatitude(), here.getLongitude(), s.lat, s.lon);
    }

    private void refresh() {
        if (adapter == null) return;
        collected = prefs.collected();
        String q = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        List<Spot> matches = new ArrayList<>();
        for (Spot s : Spot.all(this)) {
            if (hideCollected.isChecked() && collected.contains(s.card)) continue;
            if (!q.isEmpty() && !(s.town + " " + s.place + " " + s.address)
                    .toLowerCase(Locale.ROOT).contains(q)) continue;
            matches.add(s);
        }
        if (here != null) matches.sort((a, b) -> Double.compare(distance(a), distance(b)));
        shown.clear();
        shown.addAll(matches.subList(0, Math.min(MAX_ROWS, matches.size())));
        adapter.notifyDataSetChanged();
    }

    private void detail(Spot s) {
        boolean have = prefs.collected().contains(s.card);
        String text = s.detail + "\n\n" + s.hours
                + (s.approximate ? "\n\n(" + getString(R.string.approx) + ")" : "");
        AlertDialog.Builder dialog = new AlertDialog.Builder(this)
                .setTitle(s.town + "  " + s.series + (have ? "  ✓ " + getString(R.string.collected) : ""))
                .setMessage(text)
                .setPositiveButton(have ? R.string.unmark_collected : R.string.mark_collected, (d, w) -> {
                    prefs.setCollected(s.card, !have);
                    refresh();
                })
                // Search the address in the map app: it is more precise than our looked-up point.
                .setNeutralButton(R.string.open_map, (d, w) ->
                        view("geo:" + s.lat + "," + s.lon + "?q=" + Uri.encode(s.address)));
        if (s.stockUrl.startsWith("http")) {
            dialog.setNegativeButton(R.string.open_stock, (d, w) -> view(s.stockUrl));
        }
        dialog.show();
    }

    private void view(String uri) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(uri)));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, uri, Toast.LENGTH_LONG).show();
        }
    }

    @Override
    public void onLocationChanged(Location location) {
        boolean moved = here == null || here.distanceTo(location) > 20;
        here = location;
        if (moved) refresh();
    }

    @Override public void onProviderDisabled(String provider) {}
    @Override public void onProviderEnabled(String provider) {}
    @Override public void onStatusChanged(String provider, int status, Bundle extras) {}
}
