import json

from project_code.air import air_share_fields
from project_code.air.air_share_fields import quad_last_status_data
from project_code.air.quad_manager import QuadManager
from project_code.app_config.settings import app_settings, log_app_settings
import logging
from flask import Flask, jsonify, request
import threading
import time
import requests

from project_code.utils.logger_utils import init_logger
from project_code.utils.utils import log_boxed, _flatten_for_log, log_version, get_running_ip
from project_code.vision.vision_manager import VisionManager

init_logger(jetson_type="air")
logging.getLogger("werkzeug").setLevel(logging.ERROR)

app      = Flask(__name__)
log_name = init_logger(jetson_type="air")

class MainAir:

    def __init__(self):

        # --- quad
        logging.info(f'run_as_master: {app_settings.general.run_as_master}')
        quad_port          = app_settings.general.master_quad_port if app_settings.general.run_as_master else app_settings.general.slave_quad_port
        self.quadManager   = QuadManager(quad_port, self.send_text_to_user)
        self.quad_port     = quad_port

        # ground rest api:
        app.add_url_rule("/ground_command", view_func=self.on_ground_command, methods=["POST"], )
        app.add_url_rule("/handle_message_from_master_drone", view_func=self.handle_message_from_master_drone, methods=["POST"], )


        # --- vision
        self.visionManager = VisionManager(self.on_hold_objects, self.send_text_to_user)
        self.visionManager.start_collect_vision_telemetry()

        # --- main air logic
        self._logic_thread = threading.Thread(
            target=self.main_air_logic,
            daemon=True,  # thread dies when main program exits
        )
        self._logic_thread.start()
        self.drone_role = "master" if app_settings.general.run_as_master else "slave"
        logging.info(f'Drone role: {self.drone_role}')

        self.log_name = log_name
        logging.info(f'Log name: {self.log_name}')

        self.send_log_name = False
        self.send_log_name = self.send_log_name_to_ground()

    def send_log_name_to_ground(self):
        try:
            address = f"http://{app_settings.general.ground_ip}:{app_settings.general.ground_port}/air_log_name"
            response = requests.post(address, json={"drone_role": self.drone_role, "log_name": self.log_name})
            logging.info(f"Sent log file name: {self.log_name} to ground, response: {response.status_code}")
            return True
        except Exception as e:
            logging.error(f'Error while sending log file name to ground: {e}')
        return False

    def send_text_to_user(self, text_to_user):

        res = False
        try:
            address    = f"http://{app_settings.general.ground_ip}:{app_settings.general.ground_port}/text_to_user"
            drone_role = "Master" if app_settings.general.run_as_master else "Slave"
            response   = requests.post(f"{address}", json={"drone_role": drone_role, "text_to_user": text_to_user})
            logging.info(f"[port: {self.quad_port}] Send text: {text_to_user} to ground, response: {response.status_code}")
            res = True
        except Exception as e:
            logging.error(f'Error while sending: {text_to_user} to ground. error: {e}')
            res = False
        return res



    def on_hold_objects(self, hold_status):
        if app_settings.general.run_as_master:
            None
        try:
            if len(hold_status['msg']) > 0:
                hold_msg = f'Hold status: {hold_status}'
                log_boxed(hold_msg)
        except Exception as e:
            logging.error(f'Error while sending hold status to ground: {e}')

    def handle_message_from_master_drone(self):
        payload = request.get_json(silent=True)
        logging.info(f"Received request for message from master drone: {payload}")
        return "OK", 200

    def start_air(self):
        air_port = app_settings.general.master_air_port if app_settings.general.run_as_master else app_settings.general.slave_air_port
        logging.info(f'Start air on port: {air_port}')
        app.run(host="0.0.0.0", port=air_port, debug=False)

    def main_air_logic(self):

        print_err = False
        last_sent_msg_id = None

        while True:
            time.sleep(1)  # check every second

            if self.send_log_name is False:
                self.send_log_name = self.send_log_name_to_ground()

            with air_share_fields.quad_last_status_data_lock:
                current_msg_id = air_share_fields.quad_last_status_msg_id
                last_quad_msg = json.dumps(dict(quad_last_status_data))

            if last_quad_msg == '{}':
                continue

            if current_msg_id == last_sent_msg_id:
                continue  # no new message since last send

            try:
                ground_url = f"http://{app_settings.general.ground_ip}:{app_settings.general.ground_port}/status"
                r = requests.post(ground_url, json={"drone_role": self.drone_role, "last_quad_msg": last_quad_msg})
                r.raise_for_status()
                last_sent_msg_id = current_msg_id
                if print_err is True:
                    logging.info(f'Resume sending status to ground')
                print_err = False

            except Exception as e:
                if print_err is False:
                    logging.error(f'Got exception while sending status to ground: {e}')
                print_err = True

    def start_tracking(self):
        try:
            address = f"http://{get_running_ip()}:{app_settings.general.tracking_module_port}/start_tracking"
            response = requests.post(address)
            if response.status_code != 200:
                logging.error(f'start_tracking failed, status: {response.status_code}, body: {response.text}')
            return response.status_code == 200
        except Exception as e:
            logging.error(f'Error while sending start_tracking: {e}')
            return False


    def stop_tracking(self):
        try:
            address = f"http://{get_running_ip()}:{app_settings.general.tracking_module_port}/stop_tracking"
            response = requests.post(address)
            if response.status_code != 200:
                logging.error(f'stop_tracking failed, status: {response.status_code}, body: {response.text}')
            return response.status_code == 200
        except Exception as e:
            logging.error(f'Error while sending stop_tracking: {e}')
            return False

    def start_tracking_after_lock(self, timeout=15, max_wait=None):
        start = time.time()
        while True:
            locked = self.visionManager.wait_for_lock(timeout=timeout)
            if locked:
                logging.info('Agent locked, sending start_tracking')
                res = self.start_tracking()
                self.send_text_to_user("Tracking started" if res else "Error while starting tracking after lock")
                return
            if max_wait is not None and (time.time() - start) > max_wait:
                logging.error('Gave up waiting for lock')
                self.send_text_to_user("Failed to lock on target, tracking not started")
                return
            logging.info('Still waiting for lock...')

    def on_ground_command(self):
        start_time = time.time()
        data       = request.get_json(silent=True)

        if data['command'] != 'update_vision_params':
            log_boxed("Ground Command Received", _flatten_for_log(data))
        else:
            log_boxed("Ground Command Received", [f"json_params: ."])

        if data['command'] == 'plan':
            plan_list = data['plan_list']
            start_quad_time = time.time()
            res             = self.quadManager.fly_to_wp(plan_list)
            end_quad_time   = time.time()
            logging.info(f'Handling plan command took : {(end_quad_time - start_quad_time):.2f} seconds')
            if res:
                self.send_text_to_user("OK Flying to the destination")
            else:
                return jsonify({"error": "error while sending wp to quad manager"}), 400

        elif data['command'] == 'update_vision_params':
            payload_img = data['json_file']
            logging.info(f'Update vision params (from ground station json file')
            self.visionManager.open_video_window(payload_img)

        elif data['command'] == 'home':
            res = self.quadManager.call_back_home()
            if res:
                self.send_text_to_user("OK Flying to the destination")
            else:
                return jsonify({"error": "error while sending wp to quad manager"}), 400

        elif data['command'] == 'vision':
            vision_command    =  data['vision_command']['vision_command']
            vision_cmd_action = data['vision_command']['vision_cmd_action']
            objects_to_focus  = data['vision_command']['objects_to_focus']

            res = self.visionManager.handle_vision_command(vision_command, vision_cmd_action, objects_to_focus)
            if res is False:
                return jsonify({"error": "error while handling vision command"}), 400

        elif data['command'] == 'follow':
            start_follow = data['start_follow']
            if start_follow:
                #logging.info(f'Start following object - waiting for lock in background thread')
                logging.info(f'Start following object')
                res = self.start_tracking()
                if res is False:
                    return jsonify({"error": "error while sending Start following message"}), 400

                # threading.Thread(
                #     target=self.start_tracking_after_lock,
                #     kwargs={"timeout": 10, "max_wait": 120},
                #     daemon=True,
                # ).start()
            else:
                logging.info(f'Stop following object')
                res = self.stop_tracking()
                if res is False:
                    return jsonify({"error": "error while sending Stop following message"}), 400

        end_time = time.time()
        logging.info(f'Process on_ground_command (successfully) took : {(end_time - start_time):.2f} seconds')
        return "OK", 200



if __name__ == "__main__":

    log_version()
    log_app_settings()
    mainAir = MainAir()
    mainAir.start_air()

