import os
import threading
import time

from flask import Flask


from project_code.app_config.settings import app_settings
from project_code.ground import mainGround
from project_code.ground import mainGroundAgent
from project_code.utils.logger_utils import init_logger, CURRENT_DATE
from project_code.utils.sound_player import SoundPlayerManager
from project_code.utils.utils import create_output_folder
import logging

app                 = Flask(__name__)

class FullSystemTest():

    def __init__(self, mainGroundInstance):
        self.wait_for_text      = ""
        self.text_from_air      = ""
        self.mainGroundInstance = mainGroundInstance
        self.wait_event         = threading.Event()

    def check_errors_in_log(self):
        log_file_path = f"{app_settings.logging_and_records.output_path}/ground_{CURRENT_DATE}.txt"
        with open(log_file_path, 'r') as log_file:
            log_contents = log_file.read()
            if "ERROR" in log_contents:
                logging.error(f"❌ Errors found in the log file ❌ (log: {os.path.basename(log_file_path)})")
                return False
            else:
                logging.info(f"✅ No errors found in the log file ✅ (log: {os.path.basename(log_file_path)})")
                return True

    def wait_for_text_from_air(self, text_to_user):
        self.text_from_air = text_to_user
        self.wait_event.set()



    def check_if_step_finished_successfully(self, text_to_wait):

        start_time = time.time()
        while True:
            if self.wait_event.wait(timeout=120) is False:
                if text_to_wait != '':
                    logging.error("❌ (1) Timeout waiting for text from air ❌")
                return False

            if text_to_wait == self.text_from_air:
                break

            if (time.time() - start_time) > 120:
                logging.error("❌ (2) Timeout waiting for text from air ❌")
                return False

        return True

    def log_test_step(self, step_description):
        lines = str(step_description).splitlines()
        width = max(len(line) for line in lines)

        logging.info("┌" + "─" * (width + 2) + "┐")
        for line in lines:
            logging.info(f"│ {line:<{width}} │")
        logging.info("└" + "─" * (width + 2) + "┘")


    def test_start_stop_vision(self):
        text_command = "Hey buddy point to the car or weapons"
        self.log_test_step(text_command)
        self.mainGroundInstance.handle_user_text(text_command)

        text_command = "Hey buddy stop pointing"
        self.log_test_step(text_command)
        self.mainGroundInstance.handle_user_text(text_command)

    def test_describe(self):
        command = "Hey buddy describe the person"
        self.log_test_step(command)
        self.mainGroundInstance.handle_user_text(command)
        time.sleep(3)  # Wait for the description to be processed
        return True

    def test_follow_without_hold(self):
        command = "Hey buddy follow the car"
        self.log_test_step(command)
        self.mainGroundInstance.handle_user_text(command)

        command = "Hey buddy stop follow"
        self.log_test_step(command)
        self.mainGroundInstance.handle_user_text(command)

        time.sleep(50)  # Wait for the description to be processed
        return True

    def test_hold_and_follow(self):
        command = "Hey team, hold the junction, if you see any vehicle follow it."
        self.log_test_step(command)
        self.mainGroundInstance.handle_user_text(command)

        time.sleep(50)  # Wait for the description to be processed
        return True

    def test_l_flag(self):


        # --- building 5
        # self.log_test_step("Hey buddy go to building number five")
        # self.mainGroundInstance.handle_user_text("Hey buddy go to building number five")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False

        # check yaw
        self.log_test_step("Hey buddy go to building number six")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number six")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False
        time.sleep(10)

        # --- building 1
        self.log_test_step("Hey buddy go to building number one")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number one")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        self.log_test_step("Hey buddy surround the building")
        self.mainGroundInstance.handle_user_text("Hey buddy surround the building")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        # --- building 6
        self.log_test_step("Hey buddy go to building number six")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number six")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        self.log_test_step("Hey buddy surround the building")
        self.mainGroundInstance.handle_user_text("Hey buddy surround the building")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

    def run_surround(self):
        # --- 1 ---
        cmd = "Hey buddy go to building number 1"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        # --- 2 ---
        cmd = "buddy, surround the building and tell me what you see"
        self.log_test_step(cmd)
        mainGroundInstance.handle_user_text(cmd)

        # --- 3 ---
        cmd = 'what should I look for people and weapons'
        self.log_test_step(cmd)
        if self.check_if_step_finished_successfully('what should I look for ?') is True:
            self.log_test_step("buddy, look for people and weapons")
            mainGroundInstance.handle_user_text("buddy, look for people and weapons")

            if self.check_if_step_finished_successfully('I have reached the destination.') is False:
                return False

        # wait to get all status
        time.sleep(120)

    def run_final_scenario(self):


        # --- 1 ---
        cmd = "Hey buddy go to building number 1"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        # --- 2 ---
        cmd = "buddy, surround the building and tell me what you see"
        self.log_test_step(cmd)
        mainGroundInstance.handle_user_text(cmd)

        # --- 3 ---
        cmd= 'what should I look for people and weapons'
        self.log_test_step(cmd)
        if self.check_if_step_finished_successfully('what should I look for ?') is True:
            self.log_test_step("buddy, look for people and weapons")
            mainGroundInstance.handle_user_text("buddy, look for people and weapons")

            if self.check_if_step_finished_successfully('I have reached the destination.') is False:
                return False

        # --- 4 ---
        cmd = "Hey buddy describe the person"
        self.log_test_step(cmd)
        mainGroundInstance.handle_user_text(cmd)

        # --- 5 ---
        cmd = "Hey team go to junction number 1"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        # --- 6 ---
        cmd = "Hey team, hold the junction, if you see any vehicle follow it."
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)

        # --- 7 ---
        time.sleep(30)

    def test_gazebo(self):

        cmd = "Hey buddy go to junction number 2"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        cmd = "Hey buddy go to building number 1"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        cmd = "Hey buddy surround the building"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        cmd = "Hey buddy to back home"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

    def test_yaw(self):

        time.sleep(1)

        # self.log_test_step("Hey buddy go to building number 4")
        # self.mainGroundInstance.handle_user_text("Hey buddy go to building number 4")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False
        #
        # time.sleep(3)
        #
        # self.log_test_step("Hey buddy go to building number 5")
        # self.mainGroundInstance.handle_user_text("Hey buddy go to building number 5")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False
        #
        # time.sleep(3)

        self.log_test_step("Hey buddy go to building number 1")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number 1")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        time.sleep(2)

        self.log_test_step("Hey buddy surround the building")
        self.mainGroundInstance.handle_user_text("Hey buddy surround the building")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        time.sleep(2)
        self.log_test_step("Hey buddy go to building number 5")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number 5")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        time.sleep(3)

    def test_airsim(self):


        self.log_test_step("Hey buddy go to junction number 1")
        self.mainGroundInstance.handle_user_text("Hey buddy go to junction number 1")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False


        self.log_test_step("Hey buddy go to building number 1")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number 1")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        time.sleep(3)

        self.log_test_step("Hey buddy surround the building")
        self.mainGroundInstance.handle_user_text("Hey buddy surround the building")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        time.sleep(3)

    def test_1(self):

        self.log_test_step("Hey buddy go to building number 5")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number 5")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        #time.sleep(3)


        self.log_test_step("Hey buddy go to building number one")
        self.mainGroundInstance.handle_user_text("Hey buddy go to building number one")
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        #time.sleep(2)

        self.log_test_step("Hey buddy point to the car or weapons")
        mainGroundInstance.handle_user_text("Hey buddy point to the car or weapons")

        self.log_test_step("buddy, surround the building and tell me what you see")
        mainGroundInstance.handle_user_text("buddy, surround the building and tell me what you see")

        self.log_test_step('what should I look for ?')
        if self.check_if_step_finished_successfully('what should I look for ?') is True:

            self.log_test_step("buddy, look for people and weapons")
            mainGroundInstance.handle_user_text("buddy, look for people and weapons")

            if self.check_if_step_finished_successfully('I have reached the destination.') is False:
                return False

            self.log_test_step("buddy, describe the person")
            mainGroundInstance.handle_user_text("buddy, describe the person")

            self.log_test_step("buddy, return home")
            mainGroundInstance.handle_user_text("buddy, return home")

            result = self.check_errors_in_log()
        else:

            result = False


        logging.info( "✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ")
        logging.info(f"✅ Logs: {result} ✅ ")
        logging.info( "✅ TEST FINISHED  ✅ ")
        logging.info( "✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ")
        return result

    def test_follow_slave(self):


        # --- step 1
        # self.mainGroundInstance.handle_user_text("Hey jarvis go to junction number one")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False

        # --- step 2
        self.mainGroundInstance.handle_user_text("Hey jarvis hold the junction and if you see white vehicle follow it")
        time.sleep(30)

    def test_team(self):

        # time.sleep(1)
        # self.mainGroundInstance.handle_user_text("Hey team go to building number five")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False

        # time.sleep(1)
        # self.mainGroundInstance.handle_user_text("Hey team go to building number one")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False

        # time.sleep(1)
        # self.mainGroundInstance.handle_user_text("Hey team surround the building")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False
        #
        time.sleep(1)
        # self.mainGroundInstance.handle_user_text("Hey team go to junction number one")
        # if self.check_if_step_finished_successfully('I have reached the destination.') is False:
        #     return False

        time.sleep(1)
        self.mainGroundInstance.handle_user_text("Hey team hold the junction and if you see white vehicle follow it")
        time.sleep(30)
        #
        # mainGroundInstance.handle_user_text("team, return home")
        # result = self.check_errors_in_log()

        logging.info("✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ")
        logging.info(f"✅ Logs: {result} ✅ ")
        logging.info("✅ TEST FINISHED  ✅ ")
        logging.info("✅ ✅ ✅ ✅ ✅ ✅ ✅ ✅ ")




    def test_fly_to_the_moon(self):
        self.mainGroundInstance.handle_user_text("Hey jarvis fly to the moon")
        time.sleep(30)

    def test_summary(self):
        # --- 1 ---
        cmd = "Hey buddy go to building number 1"
        self.log_test_step(cmd)
        self.mainGroundInstance.handle_user_text(cmd)
        if self.check_if_step_finished_successfully('I have reached the destination.') is False:
            return False

        # --- 2 ---
        cmd = "buddy, surround the building and tell me what you see"
        self.log_test_step(cmd)
        mainGroundInstance.handle_user_text(cmd)

        # --- 3 ---
        cmd = 'what should I look for people and weapons'
        self.log_test_step(cmd)
        if self.check_if_step_finished_successfully('what should I look for ?') is True:
            self.log_test_step("buddy, look for people and weapons")
            mainGroundInstance.handle_user_text("buddy, look for people and weapons")

            if self.check_if_step_finished_successfully('I have reached the destination.') is False:
                return False

        # --- 4 ---
        cmd = "Hey buddy describe the person"
        self.log_test_step(cmd)
        mainGroundInstance.handle_user_text(cmd)



def wait_till_got_message_from_master_drone(mainGroundInstance):

    logging.info('Wait till getting message from master drone')
    while True:
        if mainGroundInstance.master_drone_location is None:
            time.sleep(1)
        else:
            break
    logging.info('Got message from master drone, continue with the test')


def wait_till_got_message_from_slave_drone(mainGroundInstance):

    logging.info('Wait till getting message from slave drone')
    while True:
        if mainGroundInstance.slave_drone_location is None:
            time.sleep(1)
        else:
            break
    logging.info('Got message from master drone, continue with the test')



if __name__ == "__main__":


    #run_air()
    mainGroundInstance = mainGround.run_ground()
    #mainGroundInstance = mainGroundAgent.run_ground()

    fullSystemTest = FullSystemTest(mainGroundInstance)
    mainGroundInstance.set_fnc_test_callback(fullSystemTest.wait_for_text_from_air)
    wait_till_got_message_from_master_drone(mainGroundInstance)
    wait_till_got_message_from_slave_drone(mainGroundInstance)


    #result = fullSystemTest.run_surround()
    #result = fullSystemTest.run_final_scenario()
    #result = fullSystemTest.test_summary()

    #result = fullSystemTest.test_gazebo()
    #result = fullSystemTest.test_airsim()
    #result = fullSystemTest.test_yaw()
    #result = fullSystemTest.test_1()
    #result = fullSystemTest.test_l_flag()
    #result = fullSystemTest.test_describe()
    #result = fullSystemTest.test_start_stop_vision()
    result = fullSystemTest.test_team()
    #result = fullSystemTest.test_follow_slave()
    #result = fullSystemTest.test_fly_to_the_moon()
    #result = fullSystemTest.test_follow_without_hold()
    #result = fullSystemTest.test_hold_and_follow()
    logging.info(f'\nResult: {result}')