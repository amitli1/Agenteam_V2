import time

from project_code.app_config.settings import app_settings
from project_code.ground.mainGround import MainGround, run_ground
import json
import requests
import threading
import socket


def wait_for_port(host, port, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def send_drone_status_to_ground(drone_role, lat, lon):
    status_url = f"http://{app_settings.general.ground_ip}:{app_settings.general.ground_port}/status"
    quad_data = {
        "lat": lat,
        "lon": lon,
        "alt": 15,
        "body_orientation_deg": {"yaw": 210},
    }
    payload = {
        "drone_role": drone_role,
        "last_quad_msg": json.dumps(quad_data),
    }
    response = requests.post(status_url, json=payload)
    print(response.status_code, response.text)

if __name__ == "__main__":
    mainGround = run_ground()
    if mainGround.start_ground():
        wait_for_port(app_settings.general.ground_ip, app_settings.general.ground_port)

    TEST_1 = False
    TEST_2 = True

    if TEST_1:
        send_drone_status_to_ground(drone_role='master', lat=32.8503198, lon=35.2737397)
        mainGround.handle_user_text('Hey buddy, go to building number one.')
        send_drone_status_to_ground(drone_role='master', lat=32.8501401, lon=35.2737397)


        mainGround.handle_user_text('Hey buddy, surround the building and tell me what you see.')
        mainGround.handle_user_text('Hey buddy, look for people and weapons.')

    if TEST_2:
        send_drone_status_to_ground(drone_role='master', lat=32.8503198, lon=35.2737397)
        send_drone_status_to_ground(drone_role='slave', lat=32.8503198, lon=35.2737397)
        mainGround.handle_user_text('Hey team, go to junction number 1')
        mainGround.handle_user_text('Hey team, hold the junction.')


    mainGround.flask_groundthread.join()