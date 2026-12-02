import math
import matplotlib.pyplot as plt

from project_code.utils.yaw_calulcation import R_EARTH, TARGET_DISTANCE_FACTOR, YawCalulcation, MIN_TARGET_DISTANCE_M


def plot_drones(master, slave):
    """Plot master (green) and slave (red) on a local east/north (meter)
    plane so compass yaw angles are rendered correctly, with an arrow
    showing each drone's yaw direction."""

    fig, ax = plt.subplots(figsize=(10, 8))

    drones = [
        (master, 'green', 'Master'),
        (slave, 'red', 'Slave')
    ]

    # Use master as the local-tangent-plane reference so lon/lat degrees
    # can be converted to meters (east/north), keeping angles undistorted.
    ref_lat_rad = math.radians(master['lat'])
    ref_lat, ref_lon = master['lat'], master['lon']

    def to_local_xy(lat, lon):
        east  = R_EARTH * math.cos(ref_lat_rad) * math.radians(lon - ref_lon)
        north = R_EARTH * math.radians(lat - ref_lat)
        return east, north

    positions = {id(drone): to_local_xy(drone['lat'], drone['lon']) for drone, _, _ in drones}

    # Scale the arrow length relative to the distance between the drones,
    # with a floor so it stays visible even if they are at the same spot.
    # Use the same scale as calc_slave_yaw's target distance (plus a little
    # extra) so the rendered arrows are long enough to actually reach past
    # the shared target and visibly cross each other.
    (mx, my), (sx, sy) = positions[id(master)], positions[id(slave)]
    separation = math.hypot(sx - mx, sy - my)
    arrow_len = max(separation * (TARGET_DISTANCE_FACTOR + 1.0), MIN_TARGET_DISTANCE_M * 1.3)

    all_x, all_y = [], []

    for drone, color, label in drones:
        x, y = positions[id(drone)]
        all_x.append(x)
        all_y.append(y)
        ax.scatter(x, y, color=color, s=120, zorder=3, label=label)
        ax.annotate(label, (x, y), textcoords="offset points", xytext=(8, 8), color=color)

        yaw = drone.get('yaw')
        if yaw is not None:
            yaw_rad = math.radians(yaw)
            dx = math.sin(yaw_rad) * arrow_len  # east component
            dy = math.cos(yaw_rad) * arrow_len  # north component
            ax.annotate(
                '', xy=(x + dx, y + dy), xytext=(x, y),
                arrowprops=dict(arrowstyle='-|>', color=color, lw=2.5, mutation_scale=20),
                annotation_clip=False,
                zorder=4,
            )
            all_x.append(x + dx)
            all_y.append(y + dy)

    # Make sure autoscale/limits account for the arrow tips too.
    pad = max(arrow_len * 0.3, 1.0)
    ax.set_xlim(min(all_x) - pad, max(all_x) + pad)
    ax.set_ylim(min(all_y) - pad, max(all_y) + pad)

    ax.set_xlabel('Local East (m)')
    ax.set_ylabel('Local North (m)')
    ax.set_aspect('equal', adjustable='box')
    ax.legend()
    ax.grid(True)

    plt.tight_layout()
    plt.show()
if __name__ == "__main__":
    #= junction,1,32.8498713,35.2735984,15,284.52,nan,"[32.8498713,35.2735984]"
    #master = {'lat': 32.8498713, 'lon': 35.2735984, 'alt': 17.0, 'yaw': 284.0}
    #slave = {'lat': 32.8498713, 'lon': 35.27370532974228, 'alt': 27.0, 'yaw': 1.0}
    #280

    # building,1,32.8501401,35.2737397,15,231.7,nan,"[32.8501401 35.2737397, 32.85027 35.2733504, 32.8498088 35.2731941, 32.8497353 35.2736173]"
    # master = {'lat': 32.8498713, 'lon': 35.2735984, 'alt': 231.0, 'yaw': 284.0}
    # slave = {'lat': 32.8498713, 'lon': 35.27370532974228, 'alt': 27.0, 'yaw': 1.0}
    # 280

    #master = {'lat': 32.8498713, 'lon': 35.2735984, 'alt': 17.0, 'yaw': 45}
    #slave = {'lat': 32.8498713, 'lon': 35.27370532974228, 'alt': 27.0, 'yaw': -45}

    # master = {'lat': 32.8498713, 'lon': 35.2735984, 'alt': 17.0, 'yaw': None}
    # slave = {'lat': 32.8498713, 'lon': 35.27370532974228, 'alt': 27.0, 'yaw': None}

    # junction, 1, 29.9157222, 34.8424534, 0, 90, 180, "[29.9157222, 34.8424534]"
    master = {'lat': 29.9156818, 'lon': 34.8418619, 'alt': 17.0, 'yaw': 127.56560194017436}
    slave =  {'lat': 29.9156818, 'lon': 34.84196554009459, 'alt': 27.0, 'yaw': 65.44839542222752}

    yawCalulcation = YawCalulcation()
    new_slave_yaw = yawCalulcation.calc_slave_yaw(master, slave)
    print(new_slave_yaw)
    slave['yaw'] = new_slave_yaw
    plot_drones(master, slave)