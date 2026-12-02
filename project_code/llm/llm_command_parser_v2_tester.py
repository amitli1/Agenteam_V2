"""
Tester for LlmCommandParser_V2.split_user_command.

Run from the `project_code` directory (so the relative
"llm/mission_command_parser_v2.txt" path resolves correctly):

    cd project_code
    python -m llm.llm_command_parser_v2_tester
"""

from project_code.llm.llm_command_parser_v2 import LlmCommandParser_V2
import time


def _run(parser, text):
    """Run split_user_command and measure elapsed time."""
    start_time = time.time()
    result = parser.split_user_command(text)
    elapsed = time.time() - start_time
    return result, elapsed


def _check(actual, expected, test_name, elapsed):
    """Compare parsed output against expected dict."""
    ok = actual == expected
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] [{elapsed:.1f} sec] {test_name}")
    if not ok:
        print(f"    expected: {expected}")
        print(f"    actual  : {actual}")
    return ok


def test_1(parser, text):
    # hey buddy fly to building number two
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "fly", "location": "building number two"},
        "vision_command": {"vision_cmd_type": "", "vision_cmd_action": "start", "objects": ""},
        "team_member": "buddy",
        "need_more_data": False,
    }
    # vision_cmd_action
    return _check(result, expected, text, elapsed)


def test_2(parser, text):
    # hey team fly home
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "fly", "location": "home"},
        "vision_command": {"vision_cmd_type": "", "vision_cmd_action": "start", "objects": ""},
        "team_member": "team",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_3(parser, text):
    # hey jarvis surround the junction
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "surround", "location": "junction"},
        "vision_command": {"vision_cmd_type": "", "vision_cmd_action": "start", "objects": ""},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_4(parser, text):
    # hey jarvis surround the building and look for people and vehicles
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "surround", "location": "building"},
        "vision_command": {"vision_cmd_type": "summary", "vision_cmd_action": "start", "objects": "people and vehicles"},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_5(parser, text):
    # hey jarvis hold the junction
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "hold", "vision_cmd_action": "start", "objects": ""},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_6(parser, text):
    # buddy hold the junction and tell me if you see red car or blue truck
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "hold", "vision_cmd_action": "start", "objects": "red car or blue truck"},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_7(parser, text):
    # buddy follow the yellow car
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "follow", "location": "yellow car"},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "start", "objects": "yellow car"},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_8(parser, text):
    # hey team follow
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "follow", "location": ""},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "start", "objects": ""},
        "team_member": "team",
        "need_more_data": True,
    }
    return _check(result, expected, text, elapsed)


def test_9(parser, text):
    # buddy describe
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "describe", "vision_cmd_action": "start", "objects": ""},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_10(parser, text):
    # buddy describe the person in the car
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "describe", "vision_cmd_action": "start", "objects": "person in the car"},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_11(parser, text):
    # hey jarvis point at the yellow car
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "start", "objects": "yellow car"},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)

def test_12(parser, text):
    # hey jarvis surround the building and tell me what you see hey jarvis look for birds
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "surround", "location": "building"},
        "vision_command": {"vision_cmd_type": "summary", "vision_cmd_action": "start", "objects": "birds"},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)

def test_14(parser, text):
    # Hey jarvis stop pointing
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "stop", "objects": ""},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_15(parser, text):
    # Hey team, hold the junction, if you see any vehicle follow it"
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "follow", "location": "vehicle"},
        "vision_command": {"vision_cmd_type": "hold", "vision_cmd_action": "start", "objects": "vehicle"},
        "team_member": "team",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)

def test_16(parser, text):
    # Hey buddy stop following
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "follow", "location": ""},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "stop", "objects": ""},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_17(parser, text):
    # Hey buddy hold
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "hold", "vision_cmd_action": "start", "objects": ""},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_13(parser, text):
    # Hey team, walk around the building and describe to me what you see
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "surround", "location": "building"},
        "vision_command": {"vision_cmd_type": "summary", "vision_cmd_action": "start", "objects": ""},
        "team_member": "team",
        "need_more_data": True,
    }
    return _check(result, expected, text, elapsed)

def test_18(parser, text):
    # ' Hey jarvis, surround the building and tell me what you see. Hey jarvis, look for people and weapons.'
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "surround", "location": "building"},
        "vision_command": {"vision_cmd_type": "summary", "vision_cmd_action": "start", "objects": "people and weapons"},
        "team_member": "jarvis",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)

def test_19(parser, text):
    # 'Hey team stop hold'
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "hold", "vision_cmd_action": "stop", "objects": ""},
        "team_member": "team",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)


def test_20(parser, text):
    # 'Hey team stop pointing'
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "", "location": ""},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "stop", "objects": ""},
        "team_member": "team",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)

def test_21(parser, text):
    # "Hey buddy stop follow"
    result, elapsed = _run(parser, text)
    expected = {
        "fly_command": {"fly_cmd_type": "follow", "location": ""},
        "vision_command": {"vision_cmd_type": "point", "vision_cmd_action": "stop", "objects": ""},
        "team_member": "buddy",
        "need_more_data": False,
    }
    return _check(result, expected, text, elapsed)

def run_all_tests():
    parser = LlmCommandParser_V2()

    tests = [
        (test_1, "hey buddy fly to building number two"),
        (test_2, "hey team fly home"),
        (test_3, "hey jarvis surround the junction"),
        (test_4, "hey jarvis surround the building and look for people and vehicles"),
        (test_5, "hey jarvis hold the junction"),
        (test_6, "buddy hold the junction and tell me if you see red car or blue truck"),
        (test_7, "buddy follow the yellow car"),
        (test_8, "hey team follow"),
        (test_9, "buddy describe"),
        (test_10, "buddy describe the person in the car"),
        (test_11, "hey jarvis point at the yellow car"),
        (test_12, "hey jarvis surround the building and tell me what you see hey jarvis look for birds"),
        (test_13, "Hey team, walk around the building and describe to me what you see"),
        (test_14, "Hey jarvis stop pointing"),
        (test_15, "Hey team, hold the junction, if you see any vehicle follow it"),
        (test_16, "Hey buddy stop following"),
        (test_17, "Hey buddy hold"),
        (test_18, "' Hey jarvis, surround the building and tell me what you see. Hey jarvis, look for people and weapons.'"),
        (test_19,"'Hey team stop hold'"),
        (test_20, "'Hey team stop pointing'"),
        (test_21, "Hey buddy stop follow")


    ]

    results    = []
    start_time = time.time()
    for test, text in tests:
        try:
            results.append(test(parser, text))
        except Exception as e:
            print(f"[ERROR] {test.__name__} raised an exception: {e}")
            results.append(False)
    end_time = time.time()

    passed = sum(results)
    total = len(results)
    print(f"\n{passed}/{total} tests passed. [Total time: {(end_time - start_time):.2f}s]")


if __name__ == '__main__':
    run_all_tests()

