import json

from pydub import AudioSegment

from project_code.app_config.settings import app_settings, log_app_settings
from project_code.audio.audio_pipeline import AudioPipeline
from project_code.db.database_manager import DatabaseManager
from project_code.ground.monitor_collector import MonitorCollector
#from project_code.llm.drone_navigation_agent import DroneNavigationAgent
#from project_code.llm.llm_command_parser import LlmCommandParser
from project_code.llm.llm_command_parser_v2 import LlmCommandParser_V2
from project_code.llm.llm_mission_planner import MissionPlannerAgent
from project_code.llm.llm_vision_parser import VisionParser
from project_code.utils.logger_utils import init_logger
from project_code.utils.sound_player import SoundPlayerManager
from project_code.utils.utils import create_output_folder, check_models, warmup, get_running_ip, \
    prepare_audio_for_speech, is_intel, log_version, log_distances, log_boxed, change_to_acceleration_mode
import logging
import threading
import time
import requests
import numpy as np
from flask import Flask, jsonify, request
import re

from project_code.vision.vision_manager import VisionManager

init_logger(jetson_type="ground")
logging.getLogger("werkzeug").setLevel(logging.ERROR)

app = Flask(__name__)

class MainGround:

    def __init__(self):
        self.audioPipeline        = AudioPipeline(self.handle_user_text)
        #self.llmCommandParser     = LlmCommandParser()
        self.llmCommandParser_v2  = LlmCommandParser_V2()
        self.llmMissionPlanner    = MissionPlannerAgent()
        self.databaseManager      = DatabaseManager()
        #self.DroneNavigationAgent = DroneNavigationAgent()
        self.vision_parser        = VisionParser()
        self.monitorCollector     = MonitorCollector()
        self.monitorCollector.start()

        self.last_master_quad_data = None
        self.last_slave_quad_data  = None
        self.flask_groundthread    = None

        app.add_url_rule("/get_to_destination" , view_func=self.on_air_get_to_destination  , methods=["POST"], )
        app.add_url_rule("/status"             , view_func=self.on_air_status_message      , methods=["POST"],)
        app.add_url_rule("/text_to_user"       , view_func=self.on_air_text_to_user        , methods=["POST"], )
        app.add_url_rule("/air_log_name"       , view_func=self.on_air_log_name            , methods=["POST"], )
        self.status_received_event = threading.Event()

        self.master_drone_location     = None
        self.slave_drone_location      = None
        self.master_vision_params_sent = False
        self.slave_vision_params_sent  = False

        self.master_drone_url = f"http://{app_settings.general.master_air_ip}:{app_settings.general.master_air_port}/ground_command"
        self.slave_drone_url  = f"http://{app_settings.general.slave_air_ip}:{app_settings.general.slave_air_port}/ground_command"

        self.get_to_destination        = False
        self.fnc_test_callback         = None
        self.last_fly_command          = None
        self.last_vision_command       = None
        self.last_text_command         = None
        self.last_destination          = None
        self.log_master_drone_distance = False
        self.log_slave_drone_distance  = False
        self.master_air_log_name       = None
        self.slave_air_log_name        = None
        self.send_start_summary        = False

        self.vision_manager            = VisionManager(on_hold_status_callback = None,
                                                       fnc_send_text_to_user   = self.run_tts,
                                                       use_for_summery_only    = True)

    def on_air_log_name(self):
        msg        = request.get_json(silent=True)
        drone_role = msg['drone_role']
        log_name   = msg['log_name']

        if drone_role == 'master':
            self.master_air_log_name = log_name
        elif drone_role == 'slave':
            self.slave_air_log_name = log_name

        logging.info(f'Got log file name: {log_name} from {drone_role} drone')
        return "OK", 200

    def set_fnc_test_callback(self, fnc):
        self.fnc_test_callback = fnc

    def on_air_get_to_destination(self):
        air_msg = request.get_json(silent=True)

        self.get_to_destination = True
        if air_msg['drone_role'] == 'master':
            None
        else:
            None
        return "OK", 200

    def send_update_vision_params(self, drone_url, drone_role):
        try:
            with open(app_settings.vision.pointing_settings_file, "r") as f:
                json_file = json.load(f)
            r = requests.post(drone_url, json={"command": "update_vision_params", "json_file": json_file})
            r.raise_for_status()
            logging.info(f'Sent update_vision_params to {drone_role}: {drone_url}')
        except Exception as e:
            logging.error(f'Error while sending update_vision_params to {drone_url}: {e}')

    def on_air_status_message(self):
        air_status_msg = request.get_json(silent=True)

        self.monitorCollector.update_air_status_msg(air_status_msg)
        #yaw = json.loads(air_status_msg['last_quad_msg'])['yaw']
        #logging.info(f'yaw = {yaw}')

        if air_status_msg['drone_role'] == 'master':
            self.last_master_quad_data = json.loads(air_status_msg['last_quad_msg'])

            self.master_drone_location = {'lat': self.last_master_quad_data['lat'],
                                          'lon': self.last_master_quad_data['lon'],
                                          'alt': self.last_master_quad_data['alt'],
                                          'yaw': self.last_master_quad_data['body_orientation_deg']['yaw']}

            if self.log_master_drone_distance is False:
                log_distances("Master Drone Distances:", self.master_drone_location, self.databaseManager.get_db())
                log_boxed("Master Drone First Location", [f"{k}: {v}" for k, v in self.master_drone_location.items()])
                self.log_master_drone_distance = True

            if self.master_vision_params_sent is False:
                self.send_update_vision_params(self.master_drone_url, "Master")
                self.master_vision_params_sent = True



        elif air_status_msg['drone_role'] == 'slave':
            self.last_slave_quad_data = json.loads(air_status_msg['last_quad_msg'])

            self.slave_drone_location = {'lat': self.last_slave_quad_data['lat'],
                                         'lon': self.last_slave_quad_data['lon'],
                                         'alt': self.last_slave_quad_data['alt'],
                                         'yaw': self.last_slave_quad_data['body_orientation_deg']['yaw']}

            if self.log_slave_drone_distance is False:
                log_distances("Slave Drone Distances:", self.slave_drone_location, self.databaseManager.get_db())
                log_boxed("Slave Drone First Location", [f"{k}: {v}" for k, v in self.slave_drone_location.items()])
                self.log_slave_drone_distance = True

            if self.slave_vision_params_sent is False:
                self.send_update_vision_params(self.slave_drone_url, "Slave")
                self.slave_vision_params_sent = True

        else:
            logging.error(f"Got unknown drone role: {air_status_msg['drone_role']}")



        self.status_received_event.set()
        return "OK", 200

    def handle_stop_summary_text(self, text_to_user):
        try:
            logging.info(f'Send summary to TTS: {text_to_user}')
            response = requests.post(f"http://{get_running_ip()}:8002/synthesize/", json={"text": text_to_user}, timeout=(1,1))
            data     = response.json()
            if response.status_code != 200:
                return False

            prepare_audio_for_speech(data)

        except Exception as e:
            logging.error(f"Error while sending text to TTS server: {e}")
            return False
        return True

    def run_tts(self, text_to_user, drone_role=""):

        self.monitorCollector.update_text_to_user(drone_role, text_to_user)
        self.send_to_external_speakers(drone_role, text_to_user)

        if self.fnc_test_callback is not None:
            self.fnc_test_callback(text_to_user)

        if "Startup finished" in text_to_user:
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/Startup_finished.wav")
            return True

        if "OK Flying to the destination" in text_to_user:
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/OK_Flying_to_the_destination.wav")
            return True
        elif "Hold on, still flying" in text_to_user:
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/hold_on_still_flying.wav")
            return True
        elif "I have reached the destination." in text_to_user:

            logging.info(f'Put I_have_reached_the_destination.wav into the Q')
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/I_have_reached_the_destination.wav")

            if app_settings.vision.run_summery_agent_on_ground:
                if self.send_start_summary:
                    summary_text = self.vision_manager.stop_summary()
                    self.handle_stop_summary_text(summary_text)
                    self.send_start_summary = False

            return True
        elif "what should I look for ?" in text_to_user:
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/What_should_I_look_for.wav")
            return True
        elif "I dont understand please repeat command" in text_to_user:
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/I_dont_understand_please_repeat_command.wav")
            return True
        elif text_to_user.lower() == "NO_MASTER_DRONE: master drone location is not available.".lower():
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/No_master_drone.wav")
            return True
        elif text_to_user.lower() == "NO_SLAVE_DRONE: slave drone is not available.".lower():
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/No_slave_drone.wav")
            return True
        elif "DESTINATION_NOT_FOUND".lower() in text_to_user.lower():
            SoundPlayerManager().get_file_queue().put(f"{app_settings.database.audio_files}/Destination_not_found.wav")
            return True
        try:
            response = requests.post(f"http://{get_running_ip()}:8002/synthesize/", json={"text": text_to_user})
            data = response.json()
            if response.status_code != 200:
                return False
        except Exception as e:
            logging.error(f'Error while sending text: {text_to_user} to TTS tool')
            return False

        prepare_audio_for_speech(data)

        return True

    def send_to_external_speakers(self, drone_role, text_to_user):
        try:
            url = f"http://{app_settings.general.external_speakers_ip}:8031/text_to_user/"
            payload = {
                "text": text_to_user
            }
            logging.info(f'Send text to external speakers {url} text: {text_to_user}')
            response = requests.post(url, json=payload, timeout=(1,1))
            if response.status_code != 200:
                logging.error(f'Error while sending text to external speakers: error: {response.status_code}')
        except Exception as e:
            logging.error(f'Error while sending text: {drone_role}:{text_to_user} to External speakers. error: {e}')

    def on_air_text_to_user(self):

        msg          = request.get_json(silent=True)
        drone_role   = msg['drone_role']
        text_to_user = msg['text_to_user']

        #logging.info(f'Got text: {text_to_user} from: {drone_role}')
        log_boxed("Text To User", [f"drone_role: {drone_role}", f"text_to_user: {text_to_user}"])

        # if not self.run_tts(text_to_user, drone_role):
        #     return f"Error while sending text: {text_to_user} to TTS tool", 400

        if drone_role.lower() == 'master':
            if not self.run_tts(text_to_user, drone_role):
                return f"Error while sending text: {text_to_user} to TTS tool", 400

            #self.send_to_external_speakers(drone_role, text_to_user)
        else:
            self.monitorCollector.update_text_to_user(drone_role, text_to_user)

        return "OK", 200

    def start_ground(self):

        if self.databaseManager.check_if_db_is_valid() is False:
            logging.error('Fix Dataset and then try again')
            return False

        self.audio_thread = threading.Thread(
            target=self.audioPipeline.run_audio_pipeline,
            daemon=True,
        )
        self.audio_thread.start()
        return True

    def update_yaw(self, llm_result, angle):
        plan = llm_result.get('plan', {}) or {}
        for team_member_key in ('buddy', 'jarvis'):
            waypoints = plan.get(team_member_key)
            if not waypoints:
                continue
            for wp in waypoints:
                if wp.get('yaw', None) is not None:
                    wp['yaw'] = angle

    def log_plan_list(self, team_member_label, plan_list):
        """
        Log a plan_list (list of waypoint dicts) using log_boxed.
        """
        lines = []
        for idx, wp in enumerate(plan_list):
            lines.append(f"[{idx}] {wp}")
        log_boxed(f"Plan List - {team_member_label}", lines)

    def handle_fly_command(self, command):
        """
           command = {
               "fly_command": "home",
               "team_member": "team"
           }
        """

        if 'home' in command['fly_command']:
            if (command['team_member'] == "team") or (command['team_member'] == "buddy"):
                r = requests.post(self.master_drone_url, json={"command": "home"})
                if r.status_code != 200:
                    logging.error(f"Error sending home command to master drone: {r.text}")
                    return False

            if (command['team_member'] == "team") or (command['team_member'] == "jarvis"):
                r = requests.post(self.slave_drone_url, json={"command": "home"})
                if r.status_code != 200:
                    logging.error(f"Error sending home command to slave drone: {r.text}")
                    return False

        elif 'follow' in command['fly_command']:

            has_object_to_follow = bool(re.match(r"^\s*follow\s+\S+", command['fly_command'].strip(), re.IGNORECASE))

            if (command['team_member'] == "team") or (command['team_member'] == "buddy"):
                log_boxed("Sending follow command to master drone", [f"start_follow: {has_object_to_follow}"])
                r = requests.post(self.master_drone_url, json={"command": "follow", "start_follow": has_object_to_follow})
                if r.status_code != 200:
                    logging.error(f"Error sending follow command to master drone: {r.text}")
                    return False

            if (command['team_member'] == "jarvis"):
                log_boxed("Sending follow command to slave drone", [f"start_follow: {has_object_to_follow}"])
                r = requests.post(self.slave_drone_url, json={"command": "follow", "start_follow": has_object_to_follow})
                if r.status_code != 200:
                    logging.error(f"Error sending follow command to slave drone: {r.text}")
                    return False

        else:
            result = self.llmMissionPlanner.get_way_points(text_command          = command['fly_command'],
                                                           team_member           = command['team_member'],
                                                           master_drone_location = self.master_drone_location,
                                                           slave_drone_location  = self.slave_drone_location,
                                                           database_manager      = self.databaseManager,
                                                           ALT_DEFAULT           = app_settings.flightPath.default_drone_altitude,
                                                           SPATIAL_DISTANCE      = app_settings.flightPath.spatial_distance,
                                                           DELTA_ALT_SLAVE_DRONE = app_settings.flightPath.slave_drone_altitude_offset,
                                                           last_destination      = self.last_destination)

            if result['status'] == "error":
                logging.error(f"Got error llmMissionPlanner.get_way_points: {result['error']}")
                self.run_tts(result['error'], "ground")
            else:
                logging.info(f"Got plan from LLM. status: {result['status']}, action: {result['action']}, team_member: {result['team_member']}")
            if result['status'] == "success":

                #self.update_yaw(result, 0)

                self.last_destination = result['target']

                try:
                    if (result['team_member'] == "team") or (result['team_member'] == "buddy"):
                        try:
                            plan_list = result['plan']['buddy']
                            self.log_plan_list("buddy", plan_list)
                            r         = requests.post(self.master_drone_url, json={"command": "plan", "plan_list": plan_list})
                            r.raise_for_status()
                        except Exception as e:
                            logging.error(f"Error sending plan to master drone: {e}")

                    if (result['team_member'] == "team") or (result['team_member'] == "jarvis"):

                        if result['team_member'] == "team":
                            sleep_time = app_settings.flightPath.sleep_time_between_team_members_sec
                            logging.info(f'Sleep for: {sleep_time} before sending team command to slave drone')
                            time.sleep(sleep_time)

                        try:
                            plan_list = result['plan']['jarvis']
                            self.log_plan_list("jarvis", plan_list)
                            r         = requests.post(self.slave_drone_url, json={"command": "plan", "plan_list": plan_list})
                            if r.status_code != 200:
                                logging.error(f"Error sending plan to slave drone: {r.text}")
                        except Exception as e:
                            logging.error(f"Error sending plan to slave drone: {e}")
                except Exception as e:
                    logging.error(f"Error while sending plan to drone: {e} ")


    def remove_wakewords(self, current_text):
        # remove wake word from last text command
        wake_words = ["hey buddy", "buddy", "jarvis", "team"]
        cleaned_current_text = current_text.lower()
        for w in wake_words:
            cleaned_current_text = re.sub(rf"\b{re.escape(w)}\b", "", cleaned_current_text, flags=re.IGNORECASE)
        cleaned_current_text = re.sub(r"\s+", " ", cleaned_current_text).strip()
        return cleaned_current_text

    def merge_current_and_previous_commands(self, l_current_command, current_text):
        if self.last_fly_command is None and self.last_vision_command is None:
            return l_current_command, current_text

        l_current_command[0]['fly_command']    = self.last_fly_command
        l_current_command[0]['vision_command'] = f"{self.last_vision_command} {current_text}"

        # remove wake word from last text command
        cleaned_current_text = self.remove_wakewords(current_text)

        # return values
        return l_current_command, f"{self.last_text_command} {cleaned_current_text}"

    def log_wait_for_next_command(self):

        text = "Waiting for next user speech command"
        lines = str(text).splitlines()
        width = max(len(line) for line in lines)

        logging.info("┌" + "─" * (width + 2) + "┐")
        for line in lines:
            logging.info(f"│ {line:<{width}} │")
        logging.info("└" + "─" * (width + 2) + "┘")

    def handle_summery(self, command_to_air):

        if (command_to_air["vision_command"] == "summary") and (command_to_air['vision_cmd_action'] == "start"):
            self.send_start_summary = True

        self.vision_manager.handle_vision_command(vision_command    = command_to_air["vision_command"],
                                                  vision_cmd_action = command_to_air["vision_cmd_action"],
                                                  objects_to_focus  = command_to_air["objects_to_focus"])


    def handle_user_text(self, text):
        self.monitorCollector.update_user_command("", text)

        text        = f"{self.last_text_command} {text}"
        llm_command = self.llmCommandParser_v2.split_user_command(text)

        if llm_command['need_more_data']:
            if (llm_command['vision_command']['vision_cmd_type'] == "") and (llm_command['vision_command']['vision_cmd_type'] == ""):
                self.last_text_command = ""
                self.log_wait_for_next_command()
                return

            self.run_tts("what should I look for ?", "ground")
            #text                     = self.remove_wakewords(text)
            self.last_text_command   = text
            self.log_wait_for_next_command()
            return

        if llm_command['vision_command']['vision_cmd_type'] != "":
            command_to_air = {
                "vision_command"   : llm_command['vision_command']['vision_cmd_type'],
                "vision_cmd_action": llm_command['vision_command']['vision_cmd_action'],
                "objects_to_focus" : llm_command['vision_command']['objects']
            }

            if app_settings.vision.run_summery_agent_on_ground is True:
                if ((command_to_air["vision_command"] == "summary") or
                    (command_to_air["vision_command"] == "describe")):
                    logging.info(f'Handle summery agent on ground')
                    self.handle_summery(command_to_air)

            if ((command_to_air["vision_command"] != "summary") and (command_to_air["vision_command"] != "describe")):
                if (llm_command['team_member'] == "team") or (llm_command['team_member'] == "buddy"):
                    try:
                        log_boxed("Send vision command to master drone", [f"{k}: {v}" for k, v in command_to_air.items()])
                        r = requests.post(self.master_drone_url, json={"command": "vision", "vision_command": command_to_air})
                        r.raise_for_status()
                    except Exception as e:
                        logging.info(f'Cant send vision command to master drone ({self.master_drone_url}) - no master drone')

                if (llm_command['team_member'] == "team") or (llm_command['team_member'] == "jarvis"):
                    try:
                        log_boxed("Send vision command to slave drone", [f"{k}: {v}" for k, v in command_to_air.items()])
                        r = requests.post(self.slave_drone_url, json={"command": "vision", "vision_command": command_to_air})
                        r.raise_for_status()
                    except Exception as e:
                        logging.info(f'Cant send vision command to slave drone ({self.slave_drone_url}) - no slave drone')


        if llm_command['fly_command']['fly_cmd_type'] != "":
            fly_command_to_air                 = {}
            fly_command_to_air['team_member']  = llm_command['team_member']
            fly_command_to_air['fly_command']  = f"{llm_command['fly_command']['fly_cmd_type']} {llm_command['fly_command']['location']}"
            self.handle_fly_command(fly_command_to_air)

        logging.info(f'Clear last_text_command')
        self.last_text_command = ""
        self.log_wait_for_next_command()



def run_ground():

    log_version()
    create_output_folder()

    if is_intel() is False:
        # Do it from script (scripts/jetson_max_performance.sh)
        #change_to_acceleration_mode()
        None

    if check_models() is False:
        if is_intel() is False:
            #logging.info('EXIT')
            #exit(0)
            None
    else:
        warmup()


    SoundPlayerManager().start()
    time.sleep(0.1)

    mainGround = MainGround()
    mainGround.flask_groundthread = threading.Thread(
        target=lambda: app.run(host="0.0.0.0", port=app_settings.general.ground_port, use_reloader=False),
        daemon=True,
    )
    mainGround.flask_groundthread.start()
    if app_settings.general.wait_for_first_air_message:
        logging.info('Waiting for first message from AIR, before continue')
        mainGround.status_received_event.wait()
        logging.info('Got first message from AIR, continue')
    else:
        logging.info("I'm not waiting for first message from AIR")

    mainGround.run_tts("Startup finished")
    return mainGround




if __name__ == "__main__":
    log_version()
    log_app_settings()
    mainGround = run_ground()
    if mainGround.start_ground():
        mainGround.flask_groundthread.join()
        mainGround.audio_thread.join()
    else:
        log_boxed("Ground failed to start", ["Check logs for details"])


    #time.sleep(10)
    #logging.info('finished')
