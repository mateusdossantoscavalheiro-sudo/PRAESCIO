from collections import defaultdict
from config import TILE_SIZE, MAP_WIDTH_TILES, MAP_HEIGHT_TILES


class PlayerTelemetry:
    """Real-Time Behavioral Telemetry Engine.
    Tracks discrete actions (points), continuous habits (rising/falling indices),
    item priority/rejection, opening strategy, Markov route graph, and 2D heatmap
    to feed the Volatile AI and Global AI.
    """

    GENERATOR_CAMPING_THRESHOLD_SEC = 5.0

    def __init__(self, width_tiles=MAP_WIDTH_TILES, height_tiles=MAP_HEIGHT_TILES):
        self.width_tiles = width_tiles
        self.height_tiles = height_tiles
        self.reset_night(1, None)

    def reset_night(self, night_number=1, game_map=None):
        self.current_night = night_number
        self.shift_time = 0.0

        # 1. Kinetic & Acoustic Metrics
        self.sprint_time = 0.0
        self.walk_time = 0.0
        self.idle_time = 0.0
        self.sprint_bursts = 0
        self.exhausted_count = 0
        self._was_sprinting = False
        self._was_exhausted = False

        # 2. Optical, CCTV & Gas Mask Metrics
        self.flashlight_on_time = 0.0
        self.flashlight_off_time = 0.0
        self.flashlight_toggles = 0
        self.cctv_uses = 0
        self.camera_switches = 0
        self.total_cctv_time = 0.0
        self._current_cctv_session = 0.0
        self._was_on_cctv = False

        self.gas_alarm_since = None
        self.mask_reaction_time = None
        self.mask_worn_time = 0.0

        # 3. Spatial, Generator Camping (>5s), Vents, Doors & Lockers
        self.generator_room_id = "G1"
        self.generator_room_time = 0.0
        self.continuous_g1_time = 0.0
        self.g1_camping_points = 0.0

        self.vent_uses = 0
        self.vent_routes = defaultdict(int)  # "A->C": count

        self.locker_uses = 0
        self.hidden_time = 0.0
        self.panic_ejections = 0

        self.doors_opened = 0
        self.doors_closed = 0
        self.doors_locked = 0
        self.doors_forced = 0

        self.time_per_sector = defaultdict(float)
        self.sector_transitions = defaultdict(int)  # (origin, dest): count
        self.current_sector = "A1"

        # 4. Opening Strategy, Item Priority, Ignored Items & Maintenance
        self.generator_started_first_time = False
        self.time_to_first_generator = None
        self.rooms_visited_before_generator = set()
        self.items_before_generator = 0
        self.tasks_before_generator = 0
        self.opening_profile = "ANALYZING OPENING..."

        self.generator_tripped_since = 0.0  # starts off at night beginning
        self.generator_reaction_times = []
        self.generator_repairs = 0
        self.vent_repairs = 0
        self.camera_repairs = 0
        self.tasks_completed = 0
        self.task_order = []

        self.pickup_order = []  # [(name, timestamp), ...]
        self.pickup_counts = defaultdict(int)
        self.item_held_time = defaultdict(float)
        self.remaining_map_items = []
        self.ignored_items = defaultdict(int)  # item_name: times seen nearby and left behind
        self.ignored_items_points = 0
        self._nearby_seen_items = {}  # id(obj): (name, center_pos, sector)

        # 5. Discrete Action Points & Dynamic Indices (0..100 rising and falling)
        self.action_points = defaultdict(float)
        self.dynamic_indices = {
            "light_exposure": 0.0,
            "sprint_pressure": 0.0,
            "generator_camping": 0.0,
            "cctv_blindness": 0.0,
            "vent_usage": 0.0,
            "locker_refuge": 0.0,
        }
        self.trends = {k: 0 for k in self.dynamic_indices}  # +1 rising, -1 falling, 0 steady

        # 6. Thermal Matrices (2D Tile Heatmap)
        if game_map is not None:
            self.width_tiles = game_map.width_tiles
            self.height_tiles = game_map.height_tiles

        self.recent_heatmap = [
            [0.0 for _ in range(self.width_tiles)]
            for _ in range(self.height_tiles)
        ]
        self.cumulative_heatmap = [
            [0.0 for _ in range(self.width_tiles)]
            for _ in range(self.height_tiles)
        ]
        self.max_recent_heat = 1.0
        self._heatmap_decay_timer = 0.0

        self.dominant_style = "OBSERVING PATTERNS..."

    # =========================================================================
    # DISCRETE EVENT RECORDING (PLAYER ACTIONS -> POINTS)
    # =========================================================================

    def record_event(self, event_type, **data):
        """Increment points and counters for each player action."""
        if event_type == "ITEM_COLLECTED":
            name = data.get("name", "ITEM")
            self.pickup_counts[name] += 1
            self.action_points["pickup"] += 1.0
            if not any(n == name for n, _ in self.pickup_order):
                self.pickup_order.append((name, round(self.shift_time, 1)))
            if not self.generator_started_first_time:
                self.items_before_generator += 1
            obj_id = data.get("obj_id")
            if obj_id in self._nearby_seen_items:
                del self._nearby_seen_items[obj_id]

        elif event_type == "VENT_USED":
            origin = data.get("origin", "?")
            dest = data.get("dest", "?")
            self.vent_uses += 1
            self.vent_routes[f"{origin}->{dest}"] += 1
            self.action_points["vent"] += 2.0
            self._adjust_index("vent_usage", +28.0)

        elif event_type == "CCTV_OPENED":
            self.cctv_uses += 1
            self.action_points["cctv"] += 1.5
            self._adjust_index("cctv_blindness", +12.0)

        elif event_type == "CAMERA_SWITCHED":
            self.camera_switches += 1
            self.action_points["cctv"] += 0.5
            self._adjust_index("cctv_blindness", +4.0)

        elif event_type == "FLASHLIGHT_TOGGLED":
            state = data.get("on", False)
            self.flashlight_toggles += 1
            if state:
                self.action_points["flashlight"] += 0.5

        elif event_type == "GENERATOR_STARTED":
            self.generator_repairs += 1
            self.action_points["generator"] += 3.0
            if self.generator_tripped_since is not None:
                reaction = self.shift_time - self.generator_tripped_since
                self.generator_reaction_times.append(round(reaction, 1))
                self.generator_tripped_since = None

            if not self.generator_started_first_time:
                self.generator_started_first_time = True
                self.time_to_first_generator = round(self.shift_time, 1)
                self._classify_opening_strategy(finalize=True)

        elif event_type == "GENERATOR_TRIPPED":
            self.generator_tripped_since = self.shift_time

        elif event_type == "TASK_COMPLETED":
            task_type = data.get("task_type", "TASK")
            self.tasks_completed += 1
            self.task_order.append((task_type, round(self.shift_time, 1)))
            self.action_points["tasks"] += 2.0
            if not self.generator_started_first_time:
                self.tasks_before_generator += 1

        elif event_type == "VENT_REPAIRED":
            self.vent_repairs += 1
            self.action_points["maintenance"] += 2.0

        elif event_type == "CAMERA_REPAIRED":
            self.camera_repairs += 1
            self.action_points["maintenance"] += 2.0

        elif event_type == "LOCKER_ENTERED":
            self.locker_uses += 1
            self.action_points["locker"] += 1.5
            self._adjust_index("locker_refuge", +16.0)

        elif event_type == "PANIC_EJECTED":
            self.panic_ejections += 1
            self.action_points["panic"] += 3.0
            self._adjust_index("locker_refuge", +25.0)

        elif event_type == "DOOR_ACTION":
            subtype = data.get("action", "")
            if subtype == "OPENED":
                self.doors_opened += 1
                self.action_points["doors"] += 0.5
            elif subtype == "CLOSED":
                self.doors_closed += 1
                self.action_points["door_defense"] += 1.0
            elif subtype == "LOCKED":
                self.doors_locked += 1
                self.action_points["door_defense"] += 3.0
            elif subtype == "FORCED":
                self.doors_forced += 1
                self.action_points["noise_peak"] += 2.5

        elif event_type == "GAS_TRIGGERED":
            if self.gas_alarm_since is None:
                self.gas_alarm_since = self.shift_time

        elif event_type == "MASK_EQUIPPED":
            if self.gas_alarm_since is not None and self.mask_reaction_time is None:
                self.mask_reaction_time = round(self.shift_time - self.gas_alarm_since, 1)

    # =========================================================================
    # CONTINUOUS FRAME-BY-FRAME UPDATE (LIGHTWEIGHT O(1))
    # =========================================================================

    def update(self, dt, player, game_map, current_room, flashlight_active, cameras_active, power_on):
        if dt <= 0.0:
            return

        self.shift_time += dt
        prev_indices = dict(self.dynamic_indices)

        # 1. Current sector and Room Transition Graph (Markov)
        new_sector = current_room.module_id if current_room is not None else "HALLWAY"
        self.time_per_sector[new_sector] += dt

        if new_sector != self.current_sector:
            self.sector_transitions[(self.current_sector, new_sector)] += 1
            if not self.generator_started_first_time and new_sector not in ("A1", "HALLWAY", self.generator_room_id):
                self.rooms_visited_before_generator.add(new_sector)
            self.current_sector = new_sector

        # 2. Generator Room (G1) Rule: after 5 continuous seconds, camping points climb
        if new_sector == self.generator_room_id:
            self.generator_room_time += dt
            self.continuous_g1_time += dt
            if self.continuous_g1_time >= self.GENERATOR_CAMPING_THRESHOLD_SEC:
                pts_gain = 2.0 * dt
                self.g1_camping_points += pts_gain
                self.action_points["camping_g1"] += pts_gain
                self._adjust_index("generator_camping", +15.0 * dt)
        else:
            self.continuous_g1_time = 0.0
            self._adjust_index("generator_camping", -6.5 * dt)

        # 3. Movement, Sprint Frequency, and Exhaustion
        moving = player.current_noise_radius > 0.0 and not player.hidden and not cameras_active
        if player.sprinting and moving:
            self.sprint_time += dt
            if not self._was_sprinting:
                self.sprint_bursts += 1
                self.action_points["sprint"] += 1.0
                self._adjust_index("sprint_pressure", +5.0)
            self._adjust_index("sprint_pressure", +20.0 * dt)
            self._was_sprinting = True
        else:
            self._was_sprinting = False
            if moving:
                self.walk_time += dt
                self._adjust_index("sprint_pressure", -8.0 * dt)
            else:
                self.idle_time += dt
                self._adjust_index("sprint_pressure", -11.0 * dt)

        if player.exhausted and not self._was_exhausted:
            self.exhausted_count += 1
            self.action_points["exhaustion"] += 3.0
            self._adjust_index("sprint_pressure", +18.0)
        self._was_exhausted = player.exhausted

        # 4. Flashlight, CCTV, Mask, and Locker
        if flashlight_active:
            self.flashlight_on_time += dt
            self._adjust_index("light_exposure", +16.0 * dt)
        else:
            self.flashlight_off_time += dt
            self._adjust_index("light_exposure", -10.0 * dt)

        if cameras_active:
            self.total_cctv_time += dt
            self._current_cctv_session += dt
            self._adjust_index("cctv_blindness", +18.0 * dt)
            self._was_on_cctv = True
        else:
            self._current_cctv_session = 0.0
            self._was_on_cctv = False
            self._adjust_index("cctv_blindness", -7.5 * dt)

        if player.hidden:
            self.hidden_time += dt
            self._adjust_index("locker_refuge", +16.0 * dt)
        else:
            self._adjust_index("locker_refuge", -4.5 * dt)

        if player.wearing_mask:
            self.mask_worn_time += dt

        # Natural decay of vent dependency
        self._adjust_index("vent_usage", -3.2 * dt)

        # Update trend arrows (+1 rising, -1 falling, 0 steady)
        for key, new_val in self.dynamic_indices.items():
            delta = new_val - prev_indices[key]
            if delta > 0.02:
                self.trends[key] = 1
            elif delta < -0.02:
                self.trends[key] = -1
            else:
                self.trends[key] = 0

        # 5. Held item and ignored map items tracking
        held_item = player.selected_item()
        if held_item is not None:
            self.item_held_time[held_item.name] += dt

        self._track_map_and_ignored_items(player, game_map, new_sector)

        # 6. O(1) 2D Heatmap update + light periodic cooling (every 0.25s)
        tx = max(0, min(self.width_tiles - 1, player.rect.centerx // TILE_SIZE))
        ty = max(0, min(self.height_tiles - 1, player.rect.centery // TILE_SIZE))
        heat_weight = dt * (1.65 if player.sprinting else 1.0)
        self.recent_heatmap[ty][tx] += heat_weight
        self.cumulative_heatmap[ty][tx] += dt

        if self.recent_heatmap[ty][tx] > self.max_recent_heat:
            self.max_recent_heat = self.recent_heatmap[ty][tx]

        self._heatmap_decay_timer += dt
        if self._heatmap_decay_timer >= 0.25:
            factor = max(0.85, 1.0 - 0.022 * self._heatmap_decay_timer)
            new_max = 0.8
            hm = self.recent_heatmap
            for row in hm:
                for i in range(len(row)):
                    if row[i] > 0.001:
                        v = row[i] * factor
                        row[i] = v
                        if v > new_max:
                            new_max = v
                    else:
                        row[i] = 0.0
            self.max_recent_heat = new_max
            self._heatmap_decay_timer = 0.0

        # 7. Continuous opening strategy and dominant style classification
        if not self.generator_started_first_time:
            self._classify_opening_strategy(finalize=False)
        self._update_dominant_style()

    def _adjust_index(self, key, delta):
        cur = self.dynamic_indices[key]
        self.dynamic_indices[key] = max(0.0, min(100.0, cur + delta))

    def _track_map_and_ignored_items(self, player, game_map, player_sector):
        """Monitor uncollected map items and detect when the player walks near an item
        in the same sector and leaves without picking it up.
        """
        px, py = player.rect.center
        current_collectibles = {}
        remaining_names = []

        for obj in game_map.interactables:
            if getattr(obj, "collectible", False):
                oid = id(obj)
                current_collectibles[oid] = obj
                remaining_names.append(obj.name)

                ox, oy = obj.rect.center
                dist_sq = (ox - px) ** 2 + (oy - py) ** 2
                item_room = game_map.get_current_room((ox, oy))
                item_sector = item_room.module_id if item_room else "HALLWAY"

                if item_sector == player_sector and dist_sq <= (135 * 135):
                    self._nearby_seen_items[oid] = (obj.name, (ox, oy), item_sector)

        self.remaining_map_items = remaining_names

        to_remove = []
        for oid, (item_name, (ox, oy), item_sector) in self._nearby_seen_items.items():
            if oid not in current_collectibles:
                to_remove.append(oid)
                continue
            dist_sq = (ox - px) ** 2 + (oy - py) ** 2
            left_room = (item_sector != "HALLWAY" and player_sector != item_sector)
            if left_room or dist_sq > (260 * 260):
                self.ignored_items[item_name] += 1
                self.ignored_items_points += 1
                self.action_points["ignore_item"] += 1.0
                to_remove.append(oid)

        for oid in to_remove:
            del self._nearby_seen_items[oid]

    def _classify_opening_strategy(self, finalize=False):
        n_rooms = len(self.rooms_visited_before_generator)
        if finalize:
            if self.shift_time <= 38.0 and n_rooms <= 1 and self.tasks_before_generator == 0:
                self.opening_profile = "STRAIGHT TO GENERATOR"
            elif self.tasks_before_generator >= 1:
                self.opening_profile = "DARK TASKS FIRST"
            elif n_rooms >= 2:
                self.opening_profile = "EXPLORES MAP FIRST"
            elif self.items_before_generator >= 3:
                self.opening_profile = "FULL LOOT FIRST"
            else:
                self.opening_profile = "CAUTIOUS MIXED ROUTE"
        else:
            if self.shift_time < 10.0 and n_rooms == 0 and self.tasks_before_generator == 0:
                self.opening_profile = "ANALYZING OPENING..."
            elif self.tasks_before_generator >= 1:
                self.opening_profile = "DOING TASKS IN DARK"
            elif n_rooms >= 2 or self.shift_time > 45.0:
                self.opening_profile = "EXPLORING WITHOUT POWER"
            else:
                self.opening_profile = "CHOOSING INITIAL ROUTE"

    def _update_dominant_style(self):
        if self.shift_time < 8.0:
            self.dominant_style = "CALIBRATING TELEMETRY..."
            return

        ind = self.dynamic_indices
        candidates = [
            ("GENERATOR CAMPER", ind["generator_camping"] + self.g1_camping_points * 1.4),
            ("CAMERA ADDICT", ind["cctv_blindness"] + self.cctv_uses * 4.0),
            ("VENT RAT", ind["vent_usage"] + self.vent_uses * 7.0),
            ("LOUD RUNNER", ind["sprint_pressure"] + self.exhausted_count * 12.0),
            ("LOCKER HIDER", ind["locker_refuge"] + self.locker_uses * 6.0),
            ("WALKING BEACON", ind["light_exposure"] * 0.85),
        ]
        best_name, best_score = max(candidates, key=lambda item: item[1])

        if best_score < 24.0:
            if (self.sprint_time / max(1.0, self.shift_time)) < 0.12 and (self.flashlight_on_time / max(1.0, self.shift_time)) < 0.25:
                self.dominant_style = "STEALTH / SHADOW"
            else:
                self.dominant_style = "BALANCED OPERATOR"
        else:
            self.dominant_style = best_name

    # =========================================================================
    # ROUTE PREDICTION & FEATURE VECTOR EXPORT FOR BOTH AIs
    # =========================================================================

    def predict_next_sector(self, origin_sector=None):
        """Use the Markov transition chain learned tonight to predict the next likely room."""
        origin = origin_sector if origin_sector is not None else self.current_sector
        outgoing = {
            dest: count
            for (orig, dest), count in self.sector_transitions.items()
            if orig == origin and count > 0
        }
        if not outgoing:
            return None, 0.0
        total = sum(outgoing.values())
        best_dest = max(outgoing, key=outgoing.get)
        return best_dest, (outgoing[best_dest] / total)

    def get_favorite_vent(self):
        if not self.vent_routes:
            return "None"
        best = max(self.vent_routes, key=self.vent_routes.get)
        return f"{best} ({self.vent_routes[best]}x)"

    def get_total_score(self):
        return round(sum(self.action_points.values()), 1)

    def get_feature_vector(self):
        """Normalized [0.0..1.0] feature vector ready for local_agent.py and global_agent.py."""
        elapsed = max(1.0, self.shift_time)
        return {
            "sprint_rate": round(min(1.0, self.sprint_time / elapsed), 3),
            "flashlight_rate": round(min(1.0, self.flashlight_on_time / elapsed), 3),
            "cctv_rate": round(min(1.0, self.total_cctv_time / elapsed), 3),
            "g1_camping_rate": round(min(1.0, self.generator_room_time / elapsed), 3),
            "camping_5s_score": round(min(1.0, self.g1_camping_points / 40.0), 3),
            "vent_frequency": round(min(1.0, self.vent_uses / 8.0), 3),
            "locker_frequency": round(min(1.0, self.locker_uses / 6.0), 3),
            "door_defense": round(min(1.0, (self.doors_closed + self.doors_locked * 2) / 12.0), 3),
            "exploration_before_generator": 1.0 if "EXPLOR" in self.opening_profile or "TASK" in self.opening_profile else 0.0,
        }
