package app.manholecard.alert;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class GeoTest {
    @Test
    public void distanceTokyoToOsakaStations() {
        assertEquals(403_000, Geo.distance(35.681236, 139.767125, 34.702485, 135.495951), 3_000);
    }

    @Test
    public void alertsOnceInsideRadiusAndRearmsFarOutside() {
        assertTrue(Geo.shouldAlert(299, 300, false));
        assertFalse(Geo.shouldAlert(301, 300, false));
        assertFalse(Geo.shouldAlert(100, 300, true));
        assertFalse(Geo.shouldRearm(500, 300));
        assertTrue(Geo.shouldRearm(601, 300));
    }

    @Test
    public void checksMoreOftenWhenClose() {
        assertTrue(Geo.intervalMillis(100) < Geo.intervalMillis(3_000));
        assertTrue(Geo.intervalMillis(3_000) < Geo.intervalMillis(50_000));
    }
}
