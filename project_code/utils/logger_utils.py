import logging
import os
from datetime import datetime
from project_code.app_config.settings import app_settings
import re


def get_timestamp_string():
    return datetime.now().strftime("%d_%m_%Y_%H_%M_%S")


CURRENT_DATE = get_timestamp_string()
_LOG_NAME    = None

def _get_next_log_number(output_path, prefix):
    """
    Scan output_path for files like '{prefix}{number}_{date}.txt'
    and return the next available number (max existing + 1, or 1 if none).
    """
    if not os.path.isdir(output_path):
        return 1

    try:
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)_.*\.txt$")
        max_num = 0
        for fname in os.listdir(output_path):
            match = pattern.match(fname)
            if match:
                num = int(match.group(1))
                max_num = max(max_num, num)
    except Exception as ex:
        return 0

    return max_num + 1

def init_logger(jetson_type):
    global _LOG_NAME

    prefix = ""
    if jetson_type == "ground":
        prefix = "ground_"
    elif jetson_type == "air":
        drone_role = "Master" if app_settings.general.run_as_master else "Slave"
        prefix = f"air_{drone_role}_"
    else:
        prefix = f"log_"

    output_path = app_settings.logging_and_records.output_path
    next_number = _get_next_log_number(output_path, prefix)

    #log_name = f"{app_settings.logging_and_records.output_path}/{prefix}{CURRENT_DATE}.txt"
    log_name = f"{output_path}/{prefix}{next_number}_{CURRENT_DATE}.txt"

    logger = logging.getLogger()
    if logger.handlers:
        return _LOG_NAME  # already initialized, return cached name

    _LOG_NAME = log_name
    logger.setLevel(logging.INFO)

    formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(filename)s - %(funcName)s - %(message)s',
                                   datefmt='%Y-%m-%d %H:%M:%S')

    file_handler = logging.FileHandler(log_name)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

    return log_name