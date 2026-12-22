from project_code.app_config.settings import app_settings
import logging
import time
import requests
import threading
from project_code.utils.utils import get_running_ip
import json

class VisionManager(object):

    def __init__(self, on_hold_status_callback, fnc_send_text_to_user, use_for_summery_only=False):
        self.is_online               = app_settings.vision.use_online
        self.summary_port            = app_settings.vision.summary_port
        self.hold_port               = app_settings.vision.hold_port
        self.point_port              = app_settings.vision.point_port
        self.on_hold_status_callback = on_hold_status_callback
        self.fnc_send_text_to_user   = fnc_send_text_to_user
        self.use_for_summery_only    = use_for_summery_only
        self.lock_event              = threading.Event()
        self.current_agent_status    = None

        # point thread
        if self.use_for_summery_only is False:
            self.point_status_thread = threading.Thread(
                target=self.receive_vision_point_status,
                daemon=True
            )

            # hold thread
            self.hold_status_thread = threading.Thread(
                target=self.receive_vision_hold_status,
                daemon=True
            )

        # summary thread
        self.summary_status_thread = threading.Thread(
            target=self.receive_vision_summary_status,
            daemon=True
        )

    def strip_comment_fields(self, data):
        """Recursively remove any keys starting with '_comment' from dicts/lists."""
        if isinstance(data, dict):
            return {
                k: self.strip_comment_fields(v)
                for k, v in data.items()
                if not k.startswith("_comment")
            }
        elif isinstance(data, list):
            return [self.strip_comment_fields(item) for item in data]
        return data

    def log_nicely(self, title, data):
        """Pretty-print a dict/list as indented JSON with a title header."""
        try:
            data      = self.strip_comment_fields(data)
            formatted = json.dumps(data, indent=4, ensure_ascii=False)
        except TypeError:
            formatted = str(data)
        logging.info(f'{title}:\n{formatted}')

    def handle_vision_command(self, vision_command, vision_cmd_action, objects_to_focus):

        if app_settings.vision.use_online is False:
            logging.info(f'use_online is False, Vision command: {vision_command} - Handled')
            return True

        start_time = time.time()
        result     = True
        if vision_command == "point":
            if vision_cmd_action == "start":
                self.start_point(text=f"point to {objects_to_focus}")
            else:
                #self.stop_point()
                self.start_point(text=f"")
        elif vision_command == "hold":
            if vision_cmd_action == "start":
                self.start_hold(text=f"point to {objects_to_focus}")
            else:
                self.stop_hold()
        elif vision_command == "summary":
            if vision_cmd_action == "start":
                self.call_summary_to_get_ready()
                self.start_summary(objects_to_focus=objects_to_focus)
            else:
                self.stop_summary()
        elif vision_command == "describe":
            self.describe_summerization(objects_to_focus)
        else:
            logging.error(f"Unknown vision command: {vision_command}")
        end_time = time.time()
        logging.info(f'Handling vision command: {vision_command} took: {(end_time - start_time):.2f} seconds')
        return result



    def start_collect_vision_telemetry(self):
        self.point_status_thread.start()
        self.hold_status_thread.start()
        self.summary_status_thread.start()


    def send_system_prompt(self):
        try:
            use_system_prompt = f"http://{get_running_ip()}:{app_settings.vision.point_port}/api/config/prompt"
            command = {"use_system_prompt": False}
            r = requests.post(use_system_prompt, json=command)
            logging.info(f'Send to: {use_system_prompt}, command: {command}')
            r.raise_for_status()
            r = r.json()
            return True
        except Exception as e:
            logging.error(f'\nError sending use_system_prompt=false, res:\n {e}\n')
        return False

    def send_raw_system_prompt(self):
        try:
            use_system_prompt = f"http://{get_running_ip()}:{app_settings.vision.point_port}/api/config/prompt"
            command = {"raw_prompt_mode": True}
            r = requests.post(use_system_prompt, json=command)
            logging.info(f'Send to: {use_system_prompt}, command: {command}')
            r.raise_for_status()
            r = r.json()
            return True
        except Exception as e:
            logging.error(f'\nError sending use_system_prompt=false, res:\n {e}\n')
        return False

    def open_video_window(self, payload_img=None):

        if self.is_online is False:
            return True
        try:
            stop_url = f"http://{get_running_ip()}:{app_settings.vision.point_port}/api/pointing-agent/stop"
            #logging.info(f'Send pointing-agent/stop (to: {stop_url})')
            r = requests.post(stop_url, json={})
            r.raise_for_status()
            r = r.json()
        except Exception as e:
            #logging.error(f'\nError sending request for pointing-agent/stop, res:\n {e}\n')
            return False

        try:
            if payload_img is None:
                with open(app_settings.vision.pointing_settings_file, "r") as f:
                    payload_img = json.load(f)

            self.log_nicely("payload_img", payload_img)
            r = requests.post(f"http://{get_running_ip()}:{app_settings.vision.point_port}/api/pointing-agent/start", json=payload_img)
            r.raise_for_status()
            res = r.json()
            success = res['success']
            logging.info(f'------------------------------------------------------------')
            logging.info(f'Send request for process-video (open windows), res: {success}')
            logging.info(f'------------------------------------------------------------')

            if success:
                res = self.send_system_prompt()
                logging.info(f'------------------------------------------------------------')
                logging.info(f'Send system prompt, res: {res}')
                logging.info(f'------------------------------------------------------------')

                res &= self.send_raw_system_prompt()
                logging.info(f'------------------------------------------------------------')
                logging.info(f'Send raw system prompt, res: {res}')
                logging.info(f'------------------------------------------------------------')

                return res
            return success
        except Exception as e:
            logging.error(f'Error sending request for process-video: {e}')

        return False



    def handle_point_status(self, data, last_is_active, last_agent_status):

        #logging.info("point_status:\n%s", json.dumps(data, indent=4, ensure_ascii=False))
        if 'session' in data:
            if 'is_active' in data['session']:
                current_is_active = data['session']['is_active']
                if current_is_active != last_is_active:
                    logging.info(f'Point is_active change from: {last_is_active} to: {current_is_active}')
                last_is_active = current_is_active

        if 'agent' in data:
            if 'status' in data['agent']:
                current_agent_staus = data['agent']['status']

                # if current_agent_staus == "locked":
                #     self.lock_event.set()
                # else:
                #     self.lock_event.clear()
                self.current_agent_status = current_agent_staus

                if current_agent_staus != last_agent_status:
                    point_status = f'Point agent status change from: {last_agent_status} to: {current_agent_staus}'
                    logging.info(point_status)
                    self.fnc_send_text_to_user(point_status)
                last_agent_status = current_agent_staus

        return last_is_active, last_agent_status

    def wait_for_lock(self, timeout=None):
        """Blocks until agent status becomes 'locked'. Returns True if locked, False if timed out."""
        return self.lock_event.wait(timeout=timeout)


    def receive_vision_point_status(self):
        if self.is_online is False:
            return

        logging.info('Start listing for pointing status')
        got_status_msg    = False
        send_video_window = False
        last_is_active    = None
        last_agent_status = None

        while True:

            time.sleep(0.1)  # 100ms

            if send_video_window is False:
                send_video_window = self.open_video_window()
                if send_video_window:
                    logging.info('process-video (open windows) - succeed')

            try:
                r    = requests.get(f"http://{get_running_ip()}:{self.point_port}/api/pointing-agent/status", json={})
                r.raise_for_status()
                data = r.json()
                last_is_active, last_agent_status = self.handle_point_status(data, last_is_active, last_agent_status)

                if got_status_msg is False:
                    logging.info(f"Got pointing status message")
                got_status_msg = True
            except Exception as e:
                if got_status_msg is True:
                    logging.error(f"Error in receiving point status: {e}")
                got_status_msg = False


    def handle_vision_hold_status(self, hold_status):

        # Empty:
        # {"msg":[],"success":true}
        #
        # With hold:
        # {"msg":[[{"x":20,"y":278}]],"success":true}

        if len(hold_status) != 0:

            if 'msg' in hold_status:
                hold_data = hold_status['msg']
                if len(hold_data) >= 1:
                    logging.info(f'Got hold message: {hold_data}')
                    self.fnc_send_text_to_user("I'm holding the object")
                else:
                    None
                    #logging.info(f'Got hold message: {hold_data}')


            # if self.on_hold_status_callback is not None:
            #     self.on_hold_status_callback(hold_status)
                #seld.fnc_send_text_to_user("")

            # 1. check we are master
            # 2. check we are in team mission
            # 3. send to slave
            # if config_mp.is_in_hold_state.value and (len(hold_status['msg']) > 0):
            #     hold_msg = f'Hold status: {hold_status}'
            #     logging.info(hold_msg)
            None

    def receive_vision_hold_status(self):
        if self.is_online is False:
            return

        logging.info('Start listing for hold status')
        got_status_msg    = False

        while True:

            time.sleep(0.1)  # 100ms

            try:
                r    = requests.get(f"http://{get_running_ip()}:{self.hold_port}/alert-get", json={})
                r.raise_for_status()
                data = r.json()
                self.handle_vision_hold_status(data)

                if got_status_msg is False:
                    logging.info(f"Got hold status message")
                got_status_msg = True
            except Exception as e:
                if got_status_msg is True:
                    logging.error(f"Error in receiving hold status: {e}")
                got_status_msg = False

    def receive_vision_summary_status(self):

        if self.is_online is False:
            return

        logging.info('Start listing for summary status')
        got_status_msg = False

        while True:

            time.sleep(1)

            try:
                r = requests.get(f"http://{get_running_ip()}:{self.summary_port}/status", json={})
                r.raise_for_status()
                data = r.json()
                if got_status_msg is False:
                    logging.info(f"Got summary status message")
                got_status_msg = True
            except Exception as e:
                if got_status_msg is True:
                    logging.error(f"Error in summary hold status: {e}")
                got_status_msg = False

    def start_point(self, text):
        if self.is_online is False:
            return None

        try:

            payload_video = {
                "prompt": text,
            }
            req_path = f"http://{get_running_ip()}:{self.point_port}/api/agent/set-lock-request"
            logging.info(f'Send point request to: {req_path}')
            r = requests.post(req_path, json=payload_video)
            r.raise_for_status()
            res = r.json()
            logging.info(f'Send: {req_path} With: {payload_video}')
        except Exception as e:
            logging.info(f'Failed to send point message (set-lock-request), error:\n{e}\n')
            res = {"status": "failed", "msg": f"Cant point"}

        return res

    def stop_point(self):
        if self.is_online is False:
            return None

        try:
            payload_video = {
                "": "",
            }
            req_path = f"http://{get_running_ip()}:{self.point_port}/api/pointing-agent/stop"
            logging.info(f'Send stop point request to: {req_path}')
            r = requests.post(req_path, json=payload_video)
            r.raise_for_status()
            res = r.json()
            logging.info(f'Send: {req_path} With: {payload_video}')
        except Exception as e:
            logging.error(f'Error while sending stop point request: {e}')
            res = None
        return res

    def start_hold(self, text):
        if self.is_online is False:
            return None

        if self.is_online is False:
            return None


        description = "hold vehicles or persons or weapons"
        logging.info(f'Change hold description to hardcoded: {description}')

        try:
            logging.info(f'Send start hold message, description: {description}')
            payload = {"task": "hold", "description": description}
            r = requests.post(f"http://{get_running_ip()}:{self.hold_port}/alert-start", json=payload)
            r.raise_for_status()
            res = r.json()
        except Exception as e:
            logging.info(f'Failed to send alert-start (start hold), error:\n{e}')
            res = None

        return res

    def stop_hold(self):
        if self.is_online is False:
            return None

        try:
            logging.info(f'Send stop hold message')
            payload = {"task": "stop_hold"}
            r = requests.post(f"http://{get_running_ip()}:{self.hold_port}/alert-stop", json=payload)
            r.raise_for_status()
            res = r.json()

        except Exception as e:
            logging.error(f'Error while sending stop hold(alert-stop) message: {e}')
            res = None
        return res

    def call_summary_to_get_ready(self):

        if self.is_online is False:
            return True

        try:
            payload = {"task": "get_ready"}

            if self.use_for_summery_only is True:
                url = f"http://{app_settings.vision.ground_summary_agent_ip}:{self.summary_port}/get_ready"
            else:
                url = f"http://{get_running_ip()}:{self.summary_port}/get_ready"
            logging.info(f'Send message to: {url} with: {payload}')
            r = requests.post(url, json=payload, timeout=(1,1))
            r.raise_for_status()
            res = r.json()
            logging.info(f'Get ready response: {res}')
            if res['status'] == 'ready':
                res = True
            else:
                res = False
        except Exception as e:

            logging.error(f'Error while sending get_ready message: {e}')
            res = False
        return res

    def start_summary(self, objects_to_focus):
        if self.is_online is False:
            return None

        try:
            payload = {"task": "start_summarizing",
                       "objects_to_focus": objects_to_focus}

            if self.use_for_summery_only is True:
                url = f"http://{app_settings.vision.ground_summary_agent_ip}:{self.summary_port}/start_sum"
            else:
                url = f"http://{get_running_ip()}:{self.summary_port}/start_sum"
            logging.info(f'Send message to: {url} with: {payload}')
            r = requests.post(url, json=payload, timeout=(1,1))
            r.raise_for_status()
            res = r.json()
            logging.info(f'Start summary response: {res}')
        except Exception as e:
            logging.error(f'Error while sending start_summarizing message: {e}')
            res = None
        return res

    def stop_summary(self):
        if not self.is_online:
            return ""

        start_time = time.time()
        res        = ""
        try:
            payload    = {"task": "stop_summarizing"}
            if self.use_for_summery_only is True:
                url = f"http://{app_settings.vision.ground_summary_agent_ip}:{app_settings.vision.summary_port}/stop_sum"
            else:
                url = f"http://{get_running_ip()}:{app_settings.vision.summary_port}/stop_sum"
            logging.info(f'Send message to: {url} with: {payload}')
            r = requests.post(url, json=payload, timeout=(1,10))
            r.raise_for_status()
            res = r.json()
            res = res.get("summary", "")

            end_time = time.time()
            logging.info(f'[{(end_time - start_time):.2f} sec] Got stop_summarizing message: {res}')
            if res != "":
                self.fnc_send_text_to_user(res)
        except Exception as e:
            logging.error(f'Error sending stop_summarizing: {e}')
            res = ""

        return res

    def describe_summerization(self, text):

        if self.is_online is False:
            return

        try:
            start_time = time.time()
            payload    = {"task": "describe", "transcription": text}
            if self.use_for_summery_only is True:
                url        = f"http://{app_settings.vision.ground_summary_agent_ip}:{self.summary_port}/describe"
            else:
                url = f"http://{get_running_ip()}:{self.summary_port}/describe"
            logging.info(f'Send message to: {url} with: {payload}')
            r          = requests.post(url, json=payload)
            r.raise_for_status()
            desc        = r.json()
            end_time   = time.time()
            logging.info(f'describe took: {(end_time - start_time):.2f} sec')
            description = desc['description']
            logging.info(f'Describe response: {description}')
            self.fnc_send_text_to_user(description)
            res = description
        except Exception as e:
            logging.error(f'Error while sending describe message: {e} ')
            res = None
            description = ""
        return description



def test_on_hold_status_callback(hold_status):
    None

def fnc_send_text_to_user(text):
    None


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,  # Minimum level to display
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    logger = logging.getLogger(__name__)

    vision_manager = VisionManager(on_hold_status_callback = test_on_hold_status_callback,
                                   fnc_send_text_to_user = fnc_send_text_to_user)

    vision_manager.start_collect_vision_telemetry()
    #vision_manager.point_status_thread.join()
    time.sleep(3)
    #vision_manager.start_point(text=f"fire extinguisher")
    vision_manager.start_point(text=f"chair")
    time.sleep(10)
    # vision_manager.stop_point()
    # time.sleep(3)



