import logging

from project_code.app_config.settings import app_settings
from project_code.llm.llm_mission_planner import MissionPlannerAgent
from project_code.db.database_manager import DatabaseManager
import json

from project_code.utils.utils import log_boxed
import matplotlib.pyplot as plt
import numpy as np
import math

def log_plan_list(team_member_label, plan_list):
    """
    Log a plan_list (list of waypoint dicts) using log_boxed.
    """
    lines = []
    for idx, wp in enumerate(plan_list):
        lines.append(f"[{idx}] {wp}")
    log_boxed(f"Plan List - {team_member_label}", lines)


def _meters_to_deg(lat_ref, d_north_m, d_east_m):
    """Convert a meter offset to a (d_lat, d_lon) degree offset at a given latitude."""
    d_lat = d_north_m / 111_320.0
    d_lon = d_east_m / (111_320.0 * math.cos(math.radians(lat_ref)))
    return d_lat, d_lon


def plot_result(building_location, plan_list, margin_m=30.0):
    """
    building_location: dict with at least {'lat', 'lon'} (building centroid/single point)
                        or optionally {'geometry': "[lat lon, lat lon, ...]"} for a polygon.
    plan_list: list of dicts {'lat', 'lon', 'alt', 'yaw'}
    margin_m: extra radius (meters) shown around the structure, for visibility.
    """
    fig, ax = plt.subplots(figsize=(8, 8))

    # 1. Plot closed structure of building_location in green (lat, lon only)
    geometry = building_location.get("geometry") if isinstance(building_location, dict) else None
    pts = []
    if geometry:
        s = geometry.strip()[1:-1]
        for item in s.split(","):
            item = item.strip()
            if not item:
                continue
            parts = item.split()
            if len(parts) != 2:
                parts = item.split(",")
            if len(parts) != 2:
                continue
            lat, lon = float(parts[0]), float(parts[1])
            pts.append((lat, lon))
        if pts and pts[0] != pts[-1]:
            pts.append(pts[0])  # close the polygon
        lats, lons = zip(*pts)
        ax.plot(lons, lats, color="green", linewidth=2, marker="o")
        ax.fill(lons, lats, color="green", alpha=0.15)
    else:
        # Fallback: only a single point is available
        lat, lon = building_location["lat"], building_location["lon"]
        pts = [(lat, lon)]
        ax.plot(lon, lat, color="green", marker="s", markersize=10, label="building")

    # 2. Plot arrows for each waypoint in plan_list (lat, lon, yaw only), in red
    arrow_len = 0.00005  # degrees, tune to your map scale
    for wp in plan_list:
        lat, lon, yaw = wp["lat"], wp["lon"], wp.get("yaw")
        if yaw is None:
            continue
        yaw_rad = np.radians(yaw)
        dx = arrow_len * np.sin(yaw_rad)  # east component
        dy = arrow_len * np.cos(yaw_rad)  # north component
        ax.annotate(
            "",
            xy=(lon + dx, lat + dy),
            xytext=(lon, lat),
            arrowprops=dict(arrowstyle="->", color="red", linewidth=2),
        )
        pts.append((lat, lon))

    # 3. Set axis limits = bounding box of structure (+ waypoints) + margin_m radius
    lats_all = [p[0] for p in pts]
    lons_all = [p[1] for p in pts]
    lat_ref = sum(lats_all) / len(lats_all)

    d_lat_margin, d_lon_margin = _meters_to_deg(lat_ref, margin_m, margin_m)

    lat_min, lat_max = min(lats_all) - d_lat_margin, max(lats_all) + d_lat_margin
    lon_min, lon_max = min(lons_all) - d_lon_margin, max(lons_all) + d_lon_margin

    ax.set_xlim(lon_min, lon_max)
    ax.set_ylim(lat_min, lat_max)

    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.set_title("Surround Plan")
    ax.set_aspect("equal", adjustable="datalim")
    ax.grid(True)
    plt.show()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",)


    logger            = logging.getLogger(__name__)
    llmMissionPlanner = MissionPlannerAgent()
    databaseManager   = DatabaseManager()

    df_buildings      = databaseManager.get_db()
    row               = df_buildings[(df_buildings.entity_type == 'building') & (df_buildings.entity_number == 1)]
    building_location = databaseManager.get_location(entity_type='building', entity_number=1)
    building_location['geometry'] = row.geometry.values[0]


    df                = DatabaseManager().get_db()
    df                = df[df['entity_type'] == 'building']
    master_drone_location = {'lat': df.lat.values[0],
                             'lon': df.lon.values[0],
                             'alt': 17,
                             'yaw': df.master_yaw.values[0]}

    result = llmMissionPlanner.get_way_points(text_command='surround building',
                                               team_member='buddy',
                                               master_drone_location=master_drone_location,
                                               slave_drone_location=None,
                                               database_manager=databaseManager,
                                               ALT_DEFAULT=app_settings.flightPath.default_drone_altitude,
                                               SPATIAL_DISTANCE=app_settings.flightPath.spatial_distance,
                                               DELTA_ALT_SLAVE_DRONE=app_settings.flightPath.slave_drone_altitude_offset,
                                               last_destination='building 1')

    plan_list = result['plan']['buddy']
    log_plan_list('buddy', plan_list)

    plot_result(building_location, plan_list)
