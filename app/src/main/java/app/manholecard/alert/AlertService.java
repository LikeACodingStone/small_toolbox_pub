package app.manholecard.alert;

import android.annotation.SuppressLint;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.IBinder;
import android.os.Looper;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** Keeps reading GPS with the screen off and notifies when a pickup spot is close. */
public class AlertService extends Service implements LocationListener {
    static final String ACTION_STOP = "stop";
    static final String EXTRA_SPOT = "spot";
    static boolean running;

    private static final String STATUS = "status", ALERT = "alert";
    private static final int STATUS_ID = 1;

    private final Set<String> alerted = new HashSet<>();
    private LocationManager locations;
    private NotificationManager notifications;
    private long interval;

    @Override
    public void onCreate() {
        super.onCreate();
        locations = getSystemService(LocationManager.class);
        notifications = getSystemService(NotificationManager.class);
        notifications.createNotificationChannel(new NotificationChannel(
                STATUS, getString(R.string.channel_status), NotificationManager.IMPORTANCE_LOW));
        notifications.createNotificationChannel(new NotificationChannel(
                ALERT, getString(R.string.channel_alert), NotificationManager.IMPORTANCE_HIGH));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        Notification status = status(getString(R.string.waiting));
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(STATUS_ID, status, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION);
        } else {
            startForeground(STATUS_ID, status);
        }
        running = true;
        interval = 0;
        listen(5_000);
        return START_NOT_STICKY;
    }

    @SuppressLint("MissingPermission") // MainActivity asks before starting the service
    private void listen(long millis) {
        if (millis == interval) return;
        interval = millis;
        locations.removeUpdates(this);
        try {
            locations.requestLocationUpdates(
                    LocationManager.GPS_PROVIDER, millis, 0, this, Looper.getMainLooper());
        } catch (SecurityException e) {
            stopSelf();
        }
    }

    @Override
    public void onLocationChanged(Location here) {
        Prefs prefs = new Prefs(this);
        int exactRadius = prefs.radius(), approximateRadius = prefs.approximateRadius();
        Set<String> collected = prefs.collected();
        // A card can have several desks, each with its own radius. Decide once per card,
        // using the desk that is furthest inside (or closest to) its radius.
        Map<String, Spot> closest = new HashMap<>();
        Map<String, Double> distances = new HashMap<>();
        Spot nearest = null;
        double best = Double.MAX_VALUE, edge = Double.MAX_VALUE;
        for (Spot s : Spot.all(this)) {
            if (collected.contains(s.card)) continue;
            int radius = s.radius(exactRadius, approximateRadius);
            double d = Geo.distance(here.getLatitude(), here.getLongitude(), s.lat, s.lon);
            Spot known = closest.get(s.card);
            if (known == null || d / radius
                    < distances.get(s.card) / known.radius(exactRadius, approximateRadius)) {
                distances.put(s.card, d);
                closest.put(s.card, s);
            }
            edge = Math.min(edge, d - radius);
            if (d < best) {
                best = d;
                nearest = s;
            }
        }
        for (Map.Entry<String, Spot> card : closest.entrySet()) {
            int radius = card.getValue().radius(exactRadius, approximateRadius);
            double d = distances.get(card.getKey());
            if (Geo.shouldRearm(d, radius)) alerted.remove(card.getKey());
            if (Geo.shouldAlert(d, radius, alerted.contains(card.getKey()))) {
                alerted.add(card.getKey());
                alert(card.getValue(), d);
            }
        }
        if (nearest != null) {
            notifications.notify(STATUS_ID, status(getString(
                    R.string.nearest, nearest.town, Geo.format(best))));
            listen(Geo.intervalMillis(edge));
        }
    }

    private void alert(Spot s, double metres) {
        String text = s.place + (s.approximate ? " (" + getString(R.string.approx) + ")" : "");
        Notification n = new Notification.Builder(this, ALERT)
                .setSmallIcon(R.drawable.ic_cover)
                .setContentTitle(getString(R.string.near_title, s.town, Geo.format(metres)))
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text + "\n" + s.hours))
                .setContentIntent(open(s.id))
                // Separate groups, so a tap opens this spot and not a bundle of notifications.
                .setGroup(s.card)
                .setAutoCancel(true)
                .build();
        notifications.notify(s.card.hashCode(), n);
    }

    private Notification status(String text) {
        PendingIntent stop = PendingIntent.getService(this, 0,
                new Intent(this, AlertService.class).setAction(ACTION_STOP),
                PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, STATUS)
                .setSmallIcon(R.drawable.ic_cover)
                .setContentTitle(getString(R.string.running))
                .setContentText(text)
                .setContentIntent(open(null))
                .setGroup(STATUS)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .addAction(new Notification.Action.Builder(null, getString(R.string.stop), stop).build())
                .build();
    }

    private PendingIntent open(String spotId) {
        Intent intent = new Intent(this, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        if (spotId != null) intent.putExtra(EXTRA_SPOT, spotId);
        return PendingIntent.getActivity(this, spotId == null ? 0 : spotId.hashCode(), intent,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    @Override public void onProviderDisabled(String provider) {}
    @Override public void onProviderEnabled(String provider) {}
    @Override public void onStatusChanged(String provider, int status, Bundle extras) {}

    @Override
    public void onDestroy() {
        running = false;
        locations.removeUpdates(this);
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
