import math

R_EARTH = 6371000.0  # Earth radius in meters
# How far (as a multiple of the master/slave separation) the shared "target
# object" is placed. Must stay finite/nearby (not "at infinity") so the
# master's and slave's lines of sight actually cross within view, instead of
# becoming near-parallel rays that only meet infinitely far away.
TARGET_DISTANCE_FACTOR = 3.0
MIN_TARGET_DISTANCE_M = 15.0

class YawCalulcation:

    def __init__(self):
        None


    def _destination_point(self, lat, lon, bearing_deg, distance_m):
        """Return (lat, lon) that is `distance_m` meters away from (lat, lon)
        along `bearing_deg` (0 = north, 90 = east)."""
        lat_rad = math.radians(lat)
        lon_rad = math.radians(lon)
        bearing_rad = math.radians(bearing_deg)
        ang_dist = distance_m / R_EARTH

        new_lat_rad = math.asin(
            math.sin(lat_rad) * math.cos(ang_dist)
            + math.cos(lat_rad) * math.sin(ang_dist) * math.cos(bearing_rad)
        )
        new_lon_rad = lon_rad + math.atan2(
            math.sin(bearing_rad) * math.sin(ang_dist) * math.cos(lat_rad),
            math.cos(ang_dist) - math.sin(lat_rad) * math.sin(new_lat_rad),
        )

        return math.degrees(new_lat_rad), math.degrees(new_lon_rad)

    def _bearing(self, lat1, lon1, lat2, lon2):
        """Initial bearing in degrees (0-360) from point 1 to point 2."""
        lat1_rad, lat2_rad = math.radians(lat1), math.radians(lat2)
        d_lon = math.radians(lon2 - lon1)

        x = math.sin(d_lon) * math.cos(lat2_rad)
        y = (math.cos(lat1_rad) * math.sin(lat2_rad)
             - math.sin(lat1_rad) * math.cos(lat2_rad) * math.cos(d_lon))

        bearing = math.degrees(math.atan2(x, y))
        return (bearing + 360.0) % 360.0

    def _distance_m(self, lat1, lon1, lat2, lon2):
        """Great-circle distance in meters between two lat/lon points (haversine)."""
        lat1_rad, lat2_rad = math.radians(lat1), math.radians(lat2)
        d_lat = math.radians(lat2 - lat1)
        d_lon = math.radians(lon2 - lon1)

        a = (math.sin(d_lat / 2) ** 2
             + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(d_lon / 2) ** 2)
        return 2 * R_EARTH * math.asin(math.sqrt(a))



    def calc_slave_yaw(self, master, slave):
        """Return the yaw the slave needs so it looks at the same object the
        master is looking at. The target object is placed a finite, sensible
        distance ahead of the master (scaled to the master/slave separation)
        so that the master's and slave's lines of sight actually cross at that
        object, rather than being near-parallel rays that meet only at
        infinity."""
        if master.get('yaw') is None:
            return None

        separation_m = self._distance_m(master['lat'], master['lon'], slave['lat'], slave['lon'])
        target_distance_m = max(separation_m * TARGET_DISTANCE_FACTOR, MIN_TARGET_DISTANCE_M)

        # Project the shared "target object" ahead of the master, along its yaw.
        target_lat, target_lon = self._destination_point(
            master['lat'], master['lon'], master['yaw'], target_distance_m
        )

        # Slave's new yaw is the bearing from the slave to that same target.
        return self._bearing(slave['lat'], slave['lon'], target_lat, target_lon)

