"""

Turn a natural-language (STT) flight command into a concrete list of GPS
way-points for one or two drones.

Inputs (see :meth:`MissionPlannerAgent.get_way_points`):
    1. text_command          - free text coming from the STT model
                               (e.g. "go to building number two",
                                     "surround building number 5").
    2. team_member           - one of:
                                   "buddy"  -> master drone only
                                   "jarvis" -> slave  drone only
                                   "team"   -> both drones
    3. master_drone_location - {'lat', 'lon', 'alt', 'yaw'}
    4. slave_drone_location  - {'lat', 'lon', 'alt', 'yaw'} or None
    5. database_manager      - object exposing get_db() -> DataFrame with
                               columns: entity_type, entity_number, lat, lon,
                               alt, geometry
    6. ALT_DEFAULT           - default way-point altitude (master drone).
    7. SPATIAL_DISTANCE      - required spatial distance between the 2 drones.
    8. DELTA_ALT_SLAVE_DRONE - altitude added to ALT_DEFAULT for the slave.

Design:
    * The user intent (action + target entity) is extracted with the LLM
      (gpt-oss-20b served by vLLM) using guided-JSON decoding, exactly like
      the rest of the project (see llm/llm_manager.py). A deterministic
      fallback parser is used when the LLM endpoint is unreachable.
    * The intent extraction is also exposed as a Google ADK Agent / tool
      (``self.agent``) so it can be orchestrated together with the other
      agents of the system.
    * Way-points are then computed purely in Python from the database
      geometry (point or polygon).
"""

import ast
import json
import math
import logging
from typing import Optional, List, Dict, Any, Tuple
import time
from openai import OpenAI
from project_code.app_config.settings import app_settings
from project_code.utils.utils import is_intel
import re

# ---------------------------------------------------------------------------
# Google ADK (agents / tools). ADK is a mandatory dependency of this module.
# ---------------------------------------------------------------------------
from google.adk import Agent

from project_code.utils.utils import log_boxed

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
TEAM_MEMBER_MASTER = "buddy"
TEAM_MEMBER_SLAVE = "jarvis"
TEAM_MEMBER_TEAM = "team"

# Surround behaviour (used when the target geometry is a single point).
SURROUND_RADIUS_M = 20.0      # radius of the surround circle in meters
SURROUND_NUM_POINTS = 8       # number of way-points around the target

# Word -> digit mapping so the STT text ("two") can be normalised ("2").
_WORD_TO_NUM = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12",
}


class MissionPlannerAgent:
    """Plan drone way-points from an STT text command."""

    # ------------------------------------------------------------------ #
    # Construction
    # ------------------------------------------------------------------ #
    def __init__(
        self
    ):


        self.base_url   = app_settings.llm.base_url
        self.model_name = app_settings.llm.llm_model

        if is_intel() is False:
            self.base_url = re.sub(r'(localhost|127\.0\.0\.1)', 'host.docker.internal', self.base_url)
            self.model_name = "/models"


        # OpenAI-compatible client pointing at the local vLLM server.
        try:
            self.client = OpenAI(
                api_key=app_settings.llm.api_key,
                base_url=self.base_url
            )
        except Exception as exc:  # pragma: no cover
            logging.error("Could not create OpenAI client: %s", exc)
            self.client = None

        # JSON schema used to constrain (guided decoding) the intent output.
        self._intent_schema = {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["goto", "surround", "unknown"],
                },
                "entity_type": {"type": "string"},
                "entity_number": {"type": "string"},
            },
            "required": ["action", "entity_type", "entity_number"],
            "additionalProperties": False,
        }

        self._intent_prompt = (
            "You are a drone flight-command parser.\n"
            "Given a short spoken command, extract:\n"
            "  * action        : 'goto' if the user wants to fly/go/move to a "
            "target, 'surround' if the user wants to surround/circle/orbit a "
            "target, otherwise 'unknown'.\n"
            "  * entity_type   : the kind of target, lower case singular "
            "(e.g. 'building', 'junction'). Empty string if none.\n"
            "  * entity_number : the target number as a string of digits "
            "(convert words to digits, e.g. 'two' -> '2'). Empty string if "
            "none.\n"
            "Return ONLY the JSON object, nothing else."
        )

        # Expose the intent parser as a Google ADK Agent/tool so it can be
        # orchestrated with the rest of the system.
        self.agent = self._build_adk_agent()

    # ------------------------------------------------------------------ #
    # Google ADK agent
    # ------------------------------------------------------------------ #
    def _build_adk_agent(self):
        return Agent(
            name="mission_planner_agent",
            model=self.model_name,
            instruction=(
                "You are an autonomous drone flight planner. Extract the "
                "action (goto/surround) and the target entity "
                "(type + number) from the user command and use the "
                "parse_flight_command tool to obtain the structured "
                "intent."
            ),
            tools=[self.parse_flight_command],
        )

    # ------------------------------------------------------------------ #
    # Intent parsing (LLM + fallback) -- also usable as an ADK tool
    # ------------------------------------------------------------------ #
    def parse_flight_command(self, text_command: str) -> Dict[str, str]:
        """Parse a text command into {action, entity_type, entity_number}.

        This method is registered as a Google ADK tool. It first tries the
        LLM (guided JSON) and gracefully falls back to a rule-based parser.
        """
        intent = self._parse_with_llm(text_command)
        if intent is None:
            intent = self._parse_with_rules(text_command)
        return intent

    def log_nicely(self, user_command: str, parsed_output: Dict[str, str], total_time: float):
        lines = [
            f"action={parsed_output.get('action')!r}",
            f"entity_type={parsed_output.get('entity_type')!r}",
            f"entity_number={parsed_output.get('entity_number')!r}",
            f"llm_time: {total_time:.2f} seconds",
        ]
        log_boxed(f"Parsed mission intent for: '{user_command}'", lines)

    def _parse_with_llm(self, text_command: str) -> Optional[Dict[str, str]]:
        if self.client is None:
            return None
        try:
            start_time = time.time()
            if "gpt-oss-20b" in app_settings.llm.llm_model:
                response = self.client.chat.completions.create(
                    model=self.model_name,
                    messages=[
                        {"role": "system", "content": self._intent_prompt},
                        {"role": "user", "content": f"COMMAND: {text_command}"},
                    ],
                    extra_body={
                        "reasoning_effort": "low",
                        "seed": 0,
                        "guided_json": self._intent_schema,
                    },
                    temperature=0.0,
                    max_tokens=500,
                )
            elif "qwen" in app_settings.llm.llm_model.lower():

                model_name = "Qwen/Qwen3-4B-AWQ"
                if is_intel() is False:
                    model_name = "/models/Qwen3-4B-AWQ"

                response = self.client.chat.completions.create(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": self._intent_prompt},
                        {"role": "user", "content": f"COMMAND: {text_command}"},
                    ],
                    extra_body={
                        "chat_template_kwargs": {
                            "enable_thinking": False,
                        },
                        "seed": 0,
                        "guided_json": self._intent_schema,
                    },
                    temperature=0.0,
                    max_tokens=500,
                )
            else:
                logging.error(f'Unknown llm_model: {app_settings.llm.llm_model}')
                response = None
            end_time = time.time()
            if response.choices[0].finish_reason != "stop":
                logging.error(f"LLM response finish reason: {response.choices[0].finish_reason}")

            raw = response.choices[0].message.content
            data = json.loads(raw)
            # Normalise the number (words -> digits) just in case.
            number = str(data.get("entity_number", "")).strip().lower()
            number = _WORD_TO_NUM.get(number, number)
            result = {
                "action": str(data.get("action", "unknown")).strip().lower(),
                "entity_type": str(data.get("entity_type", "")).strip().lower(),
                "entity_number": number,
            }
            self.log_nicely(text_command, result, end_time - start_time)
            return result
        except Exception as exc:
            logging.error("LLM intent parsing failed, using fallback: %s", exc)
            return None

    @staticmethod
    def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Initial bearing (deg, 0=North, clockwise) from point1 to point2."""
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        d_lon = math.radians(lon2 - lon1)
        x = math.sin(d_lon) * math.cos(phi2)
        y = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
        return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0

    @staticmethod
    def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Flat-earth approx distance in meters (consistent with _offset_latlon)."""
        mean_lat = math.radians((lat1 + lat2) / 2.0)
        d_north = (lat2 - lat1) * 111_320.0
        d_east = (lon2 - lon1) * 111_320.0 * math.cos(mean_lat)
        return math.hypot(d_north, d_east)

    @staticmethod
    def _densify_closed_path(
            coords: List[Tuple[float, float]], step_m: float
    ) -> List[Tuple[float, float]]:
        """Sample points every `step_m` meters along the closed polygon perimeter
        (edges between consecutive coords, wrapping back to the first).
        Always includes the original vertices (fraction 0 of each edge)."""
        n = len(coords)
        pts: List[Tuple[float, float]] = []
        for i in range(n):
            lat1, lon1 = coords[i]
            lat2, lon2 = coords[(i + 1) % n]
            edge_len = MissionPlannerAgent._distance_m(lat1, lon1, lat2, lon2)
            num_steps = max(1, int(edge_len // step_m)) if edge_len > 0 else 1
            for s in range(num_steps):
                frac = (s * step_m) / edge_len if edge_len > 0 else 0.0
                pts.append((lat1 + (lat2 - lat1) * frac, lon1 + (lon2 - lon1) * frac))
        return pts

    @staticmethod
    def _parse_with_rules(text_command: str) -> Dict[str, str]:
        """Deterministic fallback parser."""
        words = str(text_command).lower().replace(",", " ").split()

        surround_kw = {"surround", "circle", "orbit", "around", "encircle"}
        action = "surround" if any(w in surround_kw for w in words) else "goto"

        # entity number: first plain digit or spelled-out number.
        number = ""
        for w in words:
            if w.isdigit():
                number = w
                break
            if w in _WORD_TO_NUM:
                number = _WORD_TO_NUM[w]
                break

        # entity type: known keyword if present, else default to "building".
        known_types = {"building", "junction", "tower", "house", "car", "cow"}
        entity_type = next((w for w in words if w in known_types), "")
        if not entity_type:
            entity_type = "building"

        if not number:
            action = "unknown"

        return {
            "action": action,
            "entity_type": entity_type,
            "entity_number": number,
        }

    # ------------------------------------------------------------------ #
    # Geometry helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_geometry_string(geom_str: str) -> List[Tuple[float, float]]:
        """Parse a point '[lat, lon]' or polygon '[lat1 lon1, lat2 lon2, ...]'.

        Returns a list of (lat, lon) tuples (empty list on failure).
        """
        cleaned = str(geom_str).strip()
        if not cleaned or cleaned.lower() == "nan":
            return []

        inner = cleaned.strip("[]").strip()

        # Point format with only a comma between the two numbers:
        #   "[47.6395010, -122.141538]"  or  "[47.6395010,-122.141538]"
        if "," in inner and " " not in inner.replace(",", ""):
            try:
                lat_str, lon_str = inner.split(",")[:2]
                return [(float(lat_str), float(lon_str))]
            except Exception:
                pass

        # Polygon / vertices where each vertex is "lat lon" separated by commas:
        #   "[47.64014 -122.1415, 47.64014 -122.1409, ...]"
        points: List[Tuple[float, float]] = []
        for vertex in inner.split(","):
            parts = vertex.strip().split()
            if len(parts) >= 2:
                try:
                    points.append((float(parts[0]), float(parts[1])))
                except Exception:
                    continue

        # Last resort: a clean python literal like "[47.63, -122.14]".
        if not points:
            try:
                coords = ast.literal_eval(cleaned)
                if (
                    isinstance(coords, (list, tuple))
                    and len(coords) == 2
                    and all(isinstance(c, (int, float)) for c in coords)
                ):
                    points = [(float(coords[0]), float(coords[1]))]
            except Exception:
                pass

        return points

    # Add this helper near the other utils (e.g. next to _offset_latlon or _error)
    @staticmethod
    def _wps_to_json(wps: Optional[List[Tuple[float, float, float]]]) -> Optional[List[Dict[str, float]]]:
        """Convert a list of (lat, lon, alt) tuples to a list of {'lat','lon','alt'} dicts."""
        if wps is None:
            return None
        #return [{"lat": lat, "lon": lon, "alt": alt} for lat, lon, alt in wps]
        return [{"lat": lat, "lon": lon, "alt": alt, "yaw": yaw} for lat, lon, alt, yaw in wps]

    @staticmethod
    def _offset_latlon(
        lat: float, lon: float, d_north_m: float, d_east_m: float
    ) -> Tuple[float, float]:
        """Offset a (lat, lon) by meters north/east (flat-earth approximation)."""
        d_lat = d_north_m / 111_320.0
        d_lon = d_east_m / (111_320.0 * math.cos(math.radians(lat)))
        return lat + d_lat, lon + d_lon

    @staticmethod
    def _prepend_current_location(drone_location, alt):
        lat = float(drone_location["lat"])
        lon = float(drone_location["lon"])
        cur_alt = float(drone_location.get("alt", alt))
        cur_yaw = drone_location.get("yaw", None)
        return [(lat, lon, cur_alt, cur_yaw), (lat, lon, alt, cur_yaw)]

    def _surround_waypoints(
            self, center_lat: float, center_lon: float, alt: float
    ) -> List[Tuple[float, float, float, float]]:
        waypoints: List[Tuple[float, float, float, float]] = []
        for i in range(SURROUND_NUM_POINTS):
            angle = 2.0 * math.pi * i / SURROUND_NUM_POINTS
            d_north = SURROUND_RADIUS_M * math.cos(angle)
            d_east = SURROUND_RADIUS_M * math.sin(angle)
            lat, lon = self._offset_latlon(center_lat, center_lon, d_north, d_east)
            yaw = self._bearing_deg(lat, lon, center_lat, center_lon)
            waypoints.append((lat, lon, alt, yaw))
        waypoints.append(waypoints[0])
        return waypoints

    # ------------------------------------------------------------------ #
    # Database lookup
    # ------------------------------------------------------------------ #
    @staticmethod
    def _parse_target_string(target: str) -> Tuple[str, str]:
        """Split a target string like 'building 2' into (entity_type, entity_number)."""
        if not target:
            return "", ""
        parts = str(target).strip().lower().split()
        if len(parts) < 2:
            return "", ""
        entity_number = parts[-1]
        entity_type = " ".join(parts[:-1])
        return entity_type, entity_number

    @staticmethod
    def _find_entity(database_manager, entity_type: str, entity_number: str):
        """Return the matching DataFrame row or None."""
        df = database_manager.get_db()
        match = df[
            (df["entity_type"].astype(str).str.lower() == str(entity_type).lower())
            & (df["entity_number"].astype(str) == str(entity_number))
        ]
        if match.empty:
            return None
        return match.iloc[0]

    # ------------------------------------------------------------------ #
    # Core way-point computation for a single logical target
    # ------------------------------------------------------------------ #
    def _base_waypoints_for_action(self, action, row, alt, start_latlon, point_toward_structure_center, yaw_field):
        coords = self._parse_geometry_string(row.get("geometry", ""))
        if not coords:
            return []

        if action == "surround":
            if len(coords) > 1:
                centroid_lat = sum(lat for lat, _ in coords) / len(coords)
                centroid_lon = sum(lon for _, lon in coords) / len(coords)
                n = len(coords)

                if point_toward_structure_center:
                    surround_step = float(app_settings.flightPath.surround_yaw_recalc_distance_m or 0.0)
                    if surround_step <= 0:
                        # unchanged: one waypoint per polygon vertex
                        sample_pts = coords
                    else:
                        # extra waypoints every X meters, yaw recalculated at each
                        sample_pts = self._densify_closed_path(coords, surround_step)

                    waypoints = [
                        (lat, lon, alt, self._bearing_deg(lat, lon, centroid_lat, centroid_lon))
                        for lat, lon in sample_pts
                    ]
                    # waypoints = [
                    #     (lat, lon, alt, self._bearing_deg(lat, lon, centroid_lat, centroid_lon))
                    #     for lat, lon in coords
                    # ]
                else:
                    waypoints = []
                    for i in range(n):
                        lat, lon = coords[i]
                        lat2, lon2 = coords[(i + 1) % n]
                        yaw = self._perpendicular_edge_yaw(lat, lon, lat2, lon2, centroid_lat, centroid_lon)
                        waypoints.append((lat, lon, alt, yaw))

                waypoints.append(waypoints[0])
                return waypoints
            lat, lon = coords[0]
            return self._surround_waypoints(lat, lon, alt)

        # action == "goto": while flying, look towards the destination
        # (bearing from the current location). Only after arrival, rotate
        # to the dataset YAW (if it is defined / not NaN).
        lat, lon = coords[0]
        dest_yaw = row.get(yaw_field, None)
        try:
            dest_yaw = float(dest_yaw) if dest_yaw is not None and str(dest_yaw).strip() != "" and str(
                dest_yaw).lower() != "nan" else None
        except (TypeError, ValueError):
            dest_yaw = None

        # Yaw to use while flying: bearing from the current location to the
        # destination (i.e. flight direction).
        if start_latlon is not None:
            start_lat, start_lon = start_latlon
            travel_yaw = self._bearing_deg(start_lat, start_lon, lat, lon)
        else:
            travel_yaw = dest_yaw if dest_yaw is not None else 0.0

        waypoints = [(lat, lon, alt, travel_yaw)]

        # After arriving at the destination, rotate to the DB yaw (if valid).
        if dest_yaw is not None:
            waypoints.append((lat, lon, alt, dest_yaw))

        return waypoints

    @staticmethod
    def _bearing_enu(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Bearing of A->B converted from North convention (0=North, CW) to
        ENU convention (0=East, CW)."""
        brg_nav = MissionPlannerAgent._bearing_deg(lat1, lon1, lat2, lon2)
        return (brg_nav - 90.0) % 360.0

    @staticmethod
    def _perpendicular_edge_yaw(
            lat1: float, lon1: float, lat2: float, lon2: float,
            centroid_lat: float, centroid_lon: float
    ) -> float:
        """Yaw perpendicular to the edge (lat1,lon1)->(lat2,lon2), facing inward
        (towards the polygon centroid).

        Controlled by flightPath.use_enu_edge_yaw_calculation:
          * False (default) -> original calculation, entirely in the
            North-based (0=North, clockwise) convention.
          * True  -> edge bearing (0=North) is first converted to ENU
            convention (0=East), rotated +-90 deg to get the two
            perpendicular (inward/outward) candidates, then converted back
            to the North-based convention used everywhere else in this
            file / by the flight stack before the inward one is selected.
        """
        mid_lat = (lat1 + lat2) / 2.0
        mid_lon = (lon1 + lon2) / 2.0
        to_centroid_bearing = MissionPlannerAgent._bearing_deg(mid_lat, mid_lon, centroid_lat, centroid_lon)

        def ang_diff(a, b):
            d = abs(a - b) % 360.0
            return min(d, 360.0 - d)

        if app_settings.flightPath.use_enu_edge_yaw_calculation:
            # --- new logic: explicit North -> ENU -> North round trip ---
            edge_bearing_enu = MissionPlannerAgent._bearing_enu(lat1, lon1, lat2, lon2)

            candidate1_enu = (edge_bearing_enu + 90.0) % 360.0
            candidate2_enu = (edge_bearing_enu - 90.0) % 360.0

            candidate1 = (candidate1_enu + 90.0) % 360.0
            candidate2 = (candidate2_enu + 90.0) % 360.0
        else:
            # --- old logic: stay in the North-based convention throughout ---
            edge_bearing = MissionPlannerAgent._bearing_deg(lat1, lon1, lat2, lon2)
            candidate1 = (edge_bearing + 90.0) % 360.0
            candidate2 = (edge_bearing - 90.0) % 360.0

        # pick whichever candidate points inward (toward the centroid)
        return candidate1 if ang_diff(candidate1, to_centroid_bearing) <= ang_diff(candidate2,
                                                                                   to_centroid_bearing) else candidate2

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def get_way_points(
        self,
        text_command: str,
        team_member: str,
        master_drone_location: Optional[Dict[str, float]],
        slave_drone_location: Optional[Dict[str, float]],
        database_manager,
        ALT_DEFAULT: float,
        SPATIAL_DISTANCE: float,
        DELTA_ALT_SLAVE_DRONE: float,
        last_destination: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Plan the flight and return a structured way-point plan.

        Returns a dict::

            {
                "status": "success" | "error",
                "error":  <str, only on error>,
                "action": "goto" | "surround",
                "target": "building 2",
                "team_member": "team",
                "plan": {
                    "buddy":  [(lat, lon, alt), ...],   # master, or None
                    "jarvis": [(lat, lon, alt), ...],   # slave, or None
                },
            }
        """

        point_toward_structure_center = app_settings.flightPath.point_toward_structure_center
        team_member = (team_member or "").strip().lower()
        if team_member not in (TEAM_MEMBER_MASTER, TEAM_MEMBER_SLAVE, TEAM_MEMBER_TEAM):
            return self._error(f"INVALID_TEAM_MEMBER: '{team_member}'.")

        # 1. Understand what the user asked for (LLM + fallback).
        intent = self.parse_flight_command(text_command)
        action = intent.get("action", "unknown")
        entity_type = intent.get("entity_type", "")
        entity_number = intent.get("entity_number", "")

        # No specific destination in the command (e.g. "surround the building") ->
        # fall back to the last known destination, if any.
        if not entity_number:
            fallback_type, fallback_number = self._parse_target_string(last_destination)
            if fallback_number:
                entity_type = fallback_type or entity_type
                entity_number = fallback_number
                if action == "unknown":
                    action = "goto"
                logging.info(
                    f"No explicit destination in '{text_command}', "
                    f"reusing last_destination='{last_destination}'."
                )

        if action == "unknown" or not entity_number:
            return self._error(
                f"PARSE_ERROR: could not understand target in '{text_command}'."
            )

        # 2. Resolve the target from the database (step 7: nothing if missing).
        row = self._find_entity(database_manager, entity_type, entity_number)
        if row is None:
            return self._error(
                f"DESTINATION_NOT_FOUND: '{entity_type} {entity_number}' "
                f"is not in the database."
            )

        target_name = f"{entity_type} {entity_number}"

        # 3. Master altitude = ALT_DEFAULT, slave altitude = +delta.
        master_alt = float(ALT_DEFAULT)
        slave_alt = float(ALT_DEFAULT) + float(DELTA_ALT_SLAVE_DRONE)

        plan: Dict[str, Optional[List[Tuple[float, float, float, Any]]]] = {
            TEAM_MEMBER_MASTER: None,
            TEAM_MEMBER_SLAVE: None,
        }

        # --- buddy: master drone only ------------------------------------
        if team_member == TEAM_MEMBER_MASTER:
            if master_drone_location is None:
                return self._error("NO_MASTER_DRONE: master drone location is not available.")
            wps = self._base_waypoints_for_action(
                action, row, master_alt,
                start_latlon=(float(master_drone_location["lat"]), float(master_drone_location["lon"])),
                point_toward_structure_center=point_toward_structure_center,
                yaw_field = "master_yaw"
            )
            if not wps:
                return self._error("INVALID_GEOMETRY: could not parse coordinates.")
            plan[TEAM_MEMBER_MASTER] = self._prepend_current_location(
                master_drone_location, master_alt
            ) + wps

        # --- jarvis: slave drone only ------------------------------------
        elif team_member == TEAM_MEMBER_SLAVE:
            if slave_drone_location is None:
                return self._error("NO_SLAVE_DRONE: slave drone is not available.")
            wps = self._base_waypoints_for_action(
                action, row, slave_alt,
                start_latlon=(float(slave_drone_location["lat"]), float(slave_drone_location["lon"])),
                point_toward_structure_center=point_toward_structure_center,
                yaw_field="slave_yaw",
            )
            if not wps:
                return self._error("INVALID_GEOMETRY: could not parse coordinates.")
            plan[TEAM_MEMBER_SLAVE] = self._prepend_current_location(
                slave_drone_location, slave_alt
            ) + wps

        # --- team: both drones -------------------------------------------
        else:  # TEAM_MEMBER_TEAM
            if master_drone_location is None:
                return self._error("NO_MASTER_DRONE: master drone location is not available.")
            if slave_drone_location is None:
                return self._error("NO_SLAVE_DRONE: team flight needs two drones.")

            master_wps = self._base_waypoints_for_action(
                action, row, master_alt,
                start_latlon=(float(master_drone_location["lat"]), float(master_drone_location["lon"])),
                point_toward_structure_center=point_toward_structure_center,
                yaw_field="master_yaw"
            )
            if not master_wps:
                return self._error("INVALID_GEOMETRY: could not parse coordinates.")

            if action == "goto":
                # Slave's destination position: same spatial offset as before,
                # but yaw is computed independently from slave_yaw (own
                # nan-fallback, decoupled from master_yaw).
                tgt_lat, tgt_lon, _, _ = master_wps[0]
                s_lat, s_lon = self._offset_latlon(tgt_lat, tgt_lon, 0.0, float(SPATIAL_DISTANCE))
                travel_yaw = self._bearing_deg(
                    float(slave_drone_location["lat"]), float(slave_drone_location["lon"]),
                    s_lat, s_lon,
                )
                slave_dest_yaw = row.get("slave_yaw", None)
                try:
                    slave_dest_yaw = float(slave_dest_yaw) if slave_dest_yaw is not None and str(
                        slave_dest_yaw).strip() != "" and str(slave_dest_yaw).lower() != "nan" else None
                except (TypeError, ValueError):
                    slave_dest_yaw = None

                slave_wps = [(s_lat, s_lon, slave_alt, travel_yaw)]
                if slave_dest_yaw is not None:
                    slave_wps.append((s_lat, s_lon, slave_alt, slave_dest_yaw))
            else:
                # Other actions (e.g. surround): unchanged formation logic.
                slave_wps = self._apply_spatial_offset(
                    master_wps,
                    slave_alt,
                    spatial_distance=float(SPATIAL_DISTANCE),
                    delta_alt=float(DELTA_ALT_SLAVE_DRONE),
                )
            plan[TEAM_MEMBER_MASTER] = self._prepend_current_location(
                master_drone_location, master_alt
            ) + master_wps
            plan[TEAM_MEMBER_SLAVE] = self._prepend_current_location(
                slave_drone_location, slave_alt
            ) + slave_wps

        plan = {
            TEAM_MEMBER_MASTER: self._wps_to_json(plan[TEAM_MEMBER_MASTER]),
            TEAM_MEMBER_SLAVE: self._wps_to_json(plan[TEAM_MEMBER_SLAVE]),
        }

        return {
            "status": "success",
            "action": action,
            "target": target_name,
            "team_member": team_member,
            "plan": plan,
        }

    # ------------------------------------------------------------------ #
    # Team spatial-offset helper
    # ------------------------------------------------------------------ #

    # def _apply_spatial_offset(
    #         self,
    #         master_wps: List[Tuple[float, float, float, Any]],
    #         slave_alt: float,
    #         spatial_distance: float,
    #         delta_alt: float,
    # ) -> List[Tuple[float, float, float, Any]]:
    #     """Shift the master path to obtain the slave path.
    #
    #     The horizontal separation is chosen so that the 3D (spatial) distance
    #     between the two drones equals ``spatial_distance`` given the vertical
    #     separation ``delta_alt``.
    #     """
    #     remaining = spatial_distance ** 2 - delta_alt ** 2
    #     if remaining < 0:
    #         logging.warning(
    #             f"DELTA_ALT_SLAVE_DRONE ({delta_alt}) is greater than "
    #             f"SPATIAL_DISTANCE ({spatial_distance}); clamping horizontal "
    #             f"offset to 0 (actual distance will be {abs(delta_alt)}, not {spatial_distance})."
    #         )
    #     horizontal = math.sqrt(remaining) if remaining > 0 else 0.0
    #
    #     slave_wps: List[Tuple[float, float, float]] = []
    #     for lat, lon, _, yaw in master_wps:
    #         s_lat, s_lon = self._offset_latlon(lat, lon, 0.0, horizontal)
    #         slave_wps.append((s_lat, s_lon, slave_alt, yaw))
    #     return slave_wps
    def _apply_spatial_offset(
            self,
            master_wps: List[Tuple[float, float, float, Any]],
            slave_alt: float,
            spatial_distance: float,
            delta_alt: float,
    ) -> List[Tuple[float, float, float, Any]]:
        """Shift the master path to obtain the slave path.

        The horizontal (2D) separation between master and slave equals
        ``spatial_distance``, regardless of the altitude offset. The slave's
        altitude is independently set to ``slave_alt`` (master alt + delta_alt).
        """
        horizontal = spatial_distance  # purely 2D, ignore delta_alt

        slave_wps: List[Tuple[float, float, float, Any]] = []
        for lat, lon, _, yaw in master_wps:
            s_lat, s_lon = self._offset_latlon(lat, lon, 0.0, horizontal)
            slave_wps.append((s_lat, s_lon, slave_alt, yaw))
        return slave_wps

    # ------------------------------------------------------------------ #
    # Utils
    # ------------------------------------------------------------------ #
    @staticmethod
    def _error(message: str) -> Dict[str, Any]:
        logging.error(message)
        return {
            "status": "error",
            "error": message,
            "action": None,
            "target": None,
            "plan": {TEAM_MEMBER_MASTER: None, TEAM_MEMBER_SLAVE: None},
        }


# --------------------------------------------------------------------------- #
# Manual smoke test
# --------------------------------------------------------------------------- #


def parse_coords(s):
    nums = list(map(float, s.strip('[]').replace(',', ' ').split()))
    if len(nums) % 2 != 0:
        raise ValueError("Odd number of coordinates")
    return list(zip(nums[::2], nums[1::2]))


if __name__ == "__main__":
    # Use the real project DatabaseManager (reads the CSV configured in
    # app_config/conf.yaml). Run this file from the ``project_code`` folder so
    # that the relative config path resolves correctly.
    from project_code.db.database_manager import DatabaseManager
    import time

    missionPlannerAgent = MissionPlannerAgent()
    db     = DatabaseManager()
    base_url = "http://127.0.0.1:5052"

    # Assumed current location for both drones.
    # master = {"lat": 47.6399500, "lon": -122.1416800, "alt": 0, "yaw": 0}
    # slave = {"lat": 47.6399949, "lon": -122.1416133, "alt": 0, "yaw": 0}
    master = {"lat": 47.6399500, "lon": -122.1416800, "alt": 0}
    slave = {"lat": 47.6399949, "lon": -122.1416133, "alt": 0}

    tests = [
        ("return home", "team", master, None),
        ("go to building number two", "buddy", master, None),
        ("surround building number one", "team", master, slave),
        ("jarvis fly to building number 2", "jarvis", master, slave),
        ("go to building number 99", "buddy", master, None),
        ("please fly to building number 4", "buddy", master, None)
    ]

    for cmd, member, m_loc, s_loc in tests:
        print("=" * 70)
        print(f"CMD='{cmd}'  member='{member}'")
        start_time = time.time()
        result = missionPlannerAgent.get_way_points(
            text_command=cmd,
            team_member=member,
            master_drone_location=m_loc,
            slave_drone_location=s_loc,
            database_manager=db,
            ALT_DEFAULT=20.0,
            SPATIAL_DISTANCE=5.0,
            DELTA_ALT_SLAVE_DRONE=3.0,
        )
        end_time = time.time()
        print(f"\tTotal time: {(end_time - start_time):.2f} seconds")

        #add_path_to_monitor(base_url, result)

        print(json.dumps(result, indent=2))

