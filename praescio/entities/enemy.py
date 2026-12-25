import heapq
import math
import random
import pygame
from world.i18n import t
from world.sprites import SpriteManager
from config import (
    TILE_SIZE, COLOR_ENTITY, COLOR_DOOR_OPEN,
    ENTITY_PATROL_SPEED, ENTITY_ALERT_SPEED,
    ENTITY_VISION_RANGE_DARK, ENTITY_VISION_RANGE_LIT,
    ENTITY_VISION_ANGLE, FLASHLIGHT_RANGE, FLASHLIGHT_CONE_ANGLE,
    NOISE_MONSTER_PRESENCE, ENTITY_SPOTTED_ROAR_DURATION,
)


class Entity:
    """Physical, Sensory, and Tactical Body of the Monster.
    - Honest senses (zero coordinate cheating): Raycast + Flashlight cone + Physical hearing.
    - Tactical toolkit guided by Volatile + Global AI:
        1) Smart Vent shortcuts to cut long distances and flank ahead of routes.
        2) Ambient grunts + Sound Lure ambushes (emit noise at X and flank/vent to Y
           when it learns the player flees from its sounds).
        3) Physical forcing of padlocked doors (3 heavy strikes).
        4) Opportunistic sabotage of Cameras or Vents (ONLY when the player relies on them).
        5) Rare Night 3+ Ventilation sabotage triggering Toxic Gas when the player is doing well.
    """

    def __init__(self, x, y, volatile_agent):
        size = int(TILE_SIZE * 0.7)
        self.pos_x = float(x)
        self.pos_y = float(y)
        self.rect = pygame.Rect(round(self.pos_x), round(self.pos_y), size, size)
        self.color = COLOR_ENTITY
        self.brain = volatile_agent

        self.dir_x = 1.0
        self.dir_y = 0.0
        self.look_angle = 0.0

        # Grid A* Navigation
        self.path_tiles = []
        self.target_tile = None
        self.rethink_timer = 0.5
        self.open_door_timer = 0.0
        self.shift_lifetime = 0.0
        self._prev_pos = (self.pos_x, self.pos_y)
        self._is_moving = False
        self.idle_pause_timer = 0.0
        self._stuck_timer = 0.0
        self._run_step_timer = 0.0

        # Active Abilities & Tactical Cooldowns
        self.vent_cooldown = 8.0
        self.vent_plan = None           # {"entry": vent, "exit": vent, "final_target": (tx, ty)}
        self.vent_state = None          # {"entry": vent, "exit": vent, "timer": float, "final_target": (tx, ty)}

        self.forcing_door = None
        self.door_strikes = 0
        self.door_strike_timer = 0.0

        self.ambient_grunt_timer = random.uniform(11.0, 19.0)
        self.sound_flee_obs = None      # {"pos": (x, y), "init_dist": float, "timer": float}
        self.trap_cooldown = 14.0
        self.ambush_timer = 0.0
        self.spotted_roar_timer = 0.0
        self._in_visual_chase = False
        self._time_without_seeing_player = 99.0
        self.target_seen_locker = None
        self.checking_locker = False

        self.sabotage_cooldown = 18.0
        self.gas_sabotage_done = False
        self.gas_sabotage_check_timer = 22.0
        self.world_notifications = []   # critical messages for popups in main.py

        # Recent auditory markers for [F2] mental map visualization
        self.heard_visual_echoes = []
        self.captured_player = False

    @classmethod
    def create_far_from_spawn(cls, game_map, volatile_agent):
        """Spawn the monster in a corridor or room far from Security Room A1 (>= 15 tiles)."""
        sx, sy = game_map.spawn_tile
        candidates = [
            (tx, ty) for (tx, ty) in game_map.corridor_tiles
            if math.hypot(tx - sx, ty - sy) >= 15.0
        ]
        if not candidates:
            candidates = sorted(
                list(game_map.reachable_tiles),
                key=lambda tile: math.hypot(tile[0] - sx, tile[1] - sy),
                reverse=True
            )[:12]

        tx, ty = random.choice(candidates)
        size = int(TILE_SIZE * 0.7)
        off = (TILE_SIZE - size) // 2
        return cls(tx * TILE_SIZE + off, ty * TILE_SIZE + off, volatile_agent)

    def saw_player_enter_locker(self, locker, game_map, power_on):
        """Return True if the monster had line of sight when the player entered the locker."""
        if self.vent_state is not None:
            return False
        if self.brain.vision_level >= 0.45:
            return True
        closed_doors = set(self._closed_door_tiles(game_map).keys())
        reach = ENTITY_VISION_RANGE_LIT if power_on else ENTITY_VISION_RANGE_DARK
        if self._within_fov(locker.rect.centerx, locker.rect.centery, reach):
            return self._has_line_of_sight(self.rect.center, locker.rect.center, game_map, closed_doors)
        return False

    def register_seen_locker(self, locker, game_map):
        """Lock onto the locker where the monster saw the player hide."""
        self.target_seen_locker = locker
        self.checking_locker = False
        self.vent_plan = None
        self.spotted_roar_timer = 0.0
        start_t = (self.rect.centerx // TILE_SIZE, self.rect.centery // TILE_SIZE)
        target_t = self._nearest_free_tile(
            locker.rect.centerx // TILE_SIZE,
            locker.rect.centery // TILE_SIZE,
            game_map
        )
        self.target_tile = target_t
        self.path_tiles = self._compute_astar_path(start_t, target_t, game_map)
        self.brain.current_target_desc = "HEADING TO LOCKER!"
        self.brain.record_move(f"{int(self.shift_lifetime)}s: SAW player enter locker!")

    def finish_locker_check(self, caught):
        """Finish the locker evasion minigame (caught or fooled)."""
        self.checking_locker = False
        self.target_seen_locker = None
        self.path_tiles.clear()
        if caught:
            self.captured_player = True
            self.brain.learn_from_outcome(+1.0)
        else:
            self.brain.learn_from_outcome(-0.25)
            self.brain.vision_level = 0.0
            self.brain.clue_age = 20.0
            self.brain.remaining_local_searches = 0
            self.rethink_timer = 0.0
            self.brain.current_target_desc = "Fooled at locker -> Leaving"
            self.brain.record_move(f"{int(self.shift_lifetime)}s: Found nothing in locker")

    def consume_notification(self):
        if self.world_notifications:
            return self.world_notifications.pop(0)
        return None

    # =========================================================================
    # 1. PHYSICAL SENSES: VISION (RAYCAST + LIGHT CONE) AND HEARING
    # =========================================================================

    def _closed_door_tiles(self, game_map):
        return {
            (d.rect.centerx // TILE_SIZE, d.rect.centery // TILE_SIZE): d
            for d in game_map.doors if not d.open
        }

    def _locked_door_tiles(self, game_map):
        return {
            (d.rect.centerx // TILE_SIZE, d.rect.centery // TILE_SIZE)
            for d in game_map.doors if d.locked
        }

    def _has_line_of_sight(self, p1, p2, game_map, closed_doors_set):
        """Fast grid raycast: walls and closed doors completely block vision."""
        x1, y1 = p1
        x2, y2 = p2
        dist = math.hypot(x2 - x1, y2 - y1)
        if dist < 8.0:
            return True

        steps = max(2, int(dist // 8.0))
        grid = game_map.grid
        w_t, h_t = game_map.width_tiles, game_map.height_tiles

        for i in range(1, steps + 1):
            frac = i / steps
            tx = int((x1 + (x2 - x1) * frac) // TILE_SIZE)
            ty = int((y1 + (y2 - y1) * frac) // TILE_SIZE)
            if tx < 0 or tx >= w_t or ty < 0 or ty >= h_t:
                return False
            if grid[ty][tx] == 1 or (tx, ty) in closed_doors_set:
                return False
        return True

    def _within_fov(self, px, py, max_range):
        ex, ey = self.rect.center
        dx = px - ex
        dy = py - ey
        dist = math.hypot(dx, dy)
        if dist > max_range:
            return False
        if dist <= 56.0:
            return True

        target_angle = math.atan2(dy, dx)
        diff = abs((target_angle - self.look_angle + math.pi) % (2.0 * math.pi) - math.pi)
        return diff <= math.radians(ENTITY_VISION_ANGLE * 0.5)

    def _process_vision(self, dt, player, game_map, sound_system, power_on, flashlight_active, world_flashlight_angle):
        closed_doors = set(self._closed_door_tiles(game_map).keys())
        reach = ENTITY_VISION_RANGE_LIT if power_on else ENTITY_VISION_RANGE_DARK

        # A) Direct sight of the player's body
        if not player.hidden:
            jx, jy = player.rect.center
            if self._within_fov(jx, jy, reach):
                if self._has_line_of_sight(self.rect.center, (jx, jy), game_map, closed_doors):
                    player_room = game_map.get_current_room((jx, jy))
                    sector_name = player_room.module_id if player_room else "HALLWAY"
                    was_seeing = self.brain.vision_level >= 0.9
                    self.brain.register_visual_stimulus("PLAYER", (jx, jy), sector_name, dt=dt)
                    self.vent_plan = None
                    self._time_without_seeing_player = 0.0

                    # Keep gaze locked onto the player while visible
                    dx_p = jx - self.rect.centerx
                    dy_p = jy - self.rect.centery
                    d_p = math.hypot(dx_p, dy_p)
                    if d_p > 1.0:
                        self.dir_x, self.dir_y = dx_p / d_p, dy_p / d_p
                        self.look_angle = math.atan2(self.dir_y, self.dir_x)

                    # On initial sighting: emit ROAR and hold position for 2.0s
                    if not self._in_visual_chase:
                        self._in_visual_chase = True
                        self.spotted_roar_timer = ENTITY_SPOTTED_ROAR_DURATION
                        sound_system.emit_sound(
                            "MONSTER_ROAR", self.rect.centerx, self.rect.centery,
                            origin="ENTITY", listener_pos=player.rect.center
                        )
                        self.brain.current_target_desc = "ROARING! (Spotted you!)"
                        self.brain.record_move(
                            f"{int(self.shift_lifetime)}s: SPOTTED PLAYER -> Roar ({ENTITY_SPOTTED_ROAR_DURATION:.0f}s)!"
                        )

                    if not was_seeing:
                        if self.ambush_timer > 0:
                            self.brain.learn_from_outcome(+0.95)
                            self.ambush_timer = 0.0
                        else:
                            self.brain.learn_from_outcome(+0.55)
                        self.rethink_timer = 0.0
                    return

        # Track time since direct sighting (resets roar trigger after 4s out of sight)
        self._time_without_seeing_player += dt
        if self._time_without_seeing_player >= 4.0:
            self._in_visual_chase = False

        # B) Indirect sight of the FLASHLIGHT CONE projected on the floor (wall-occluded raycast)
        if flashlight_active and not player.hidden:
            ox, oy = player.rect.center
            tip = getattr(player, "flashlight_tip_world", None)
            if tip is not None and self._has_line_of_sight((ox, oy), tip, game_map, closed_doors):
                jx, jy = tip
            else:
                jx, jy = ox, oy

            half_cone = math.radians(FLASHLIGHT_CONE_ANGLE * 0.42)
            max_beam = min(265.0, FLASHLIGHT_RANGE)
            step_d = 12.0
            grid = game_map.grid
            w_t, h_t = game_map.width_tiles, game_map.height_tiles

            for offset_ang in (0.0, -half_cone, half_cone):
                ang = world_flashlight_angle + offset_ang
                cos_a, sin_a = math.cos(ang), math.sin(ang)
                dist_acc = 0.0
                while dist_acc < max_beam:
                    dist_acc = min(max_beam, dist_acc + step_d)
                    lx = jx + cos_a * dist_acc
                    ly = jy + sin_a * dist_acc
                    ltx, lty = int(lx // TILE_SIZE), int(ly // TILE_SIZE)
                    if not (0 <= ltx < w_t and 0 <= lty < h_t):
                        break
                    if grid[lty][ltx] == 1 or (ltx, lty) in closed_doors:
                        break

                    if dist_acc >= 36.0 and self._within_fov(lx, ly, ENTITY_VISION_RANGE_LIT + 40.0):
                        if self._has_line_of_sight(self.rect.center, (lx, ly), game_map, closed_doors):
                            light_room = game_map.get_current_room((lx, ly))
                            sector_name = light_room.module_id if light_room else "HALLWAY"
                            already_saw_light = self.brain.vision_level >= 0.5
                            self.brain.register_visual_stimulus("FLASHLIGHT", (lx, ly), sector_name, dt=dt)
                            if not already_saw_light:
                                self.brain.learn_from_outcome(+0.35)
                                self.rethink_timer = 0.0
                            return

        self.brain.register_visual_stimulus(None, None, None, dt=dt)

    def _process_hearing(self, sound_system, game_map):
        heard = sound_system.collect_audible_sounds_for_entity(self.rect.center, game_map)
        if not heard:
            return

        heard.sort(key=lambda item: item[2], reverse=True)
        best_wave, dist, strength = heard[0]

        ox, oy = best_wave.x, best_wave.y
        if dist > 420.0 and not best_wave.global_echo:
            ox += random.uniform(-24.0, 24.0)
            oy += random.uniform(-24.0, 24.0)

        sound_room = game_map.get_current_room((best_wave.x, best_wave.y))
        sector_name = sound_room.module_id if sound_room else "HALLWAY"

        prev_sound = self.brain.sound_level
        self.brain.register_auditory_stimulus(best_wave, strength, sector_name)

        self.heard_visual_echoes.append({
            "x": ox,
            "y": oy,
            "desc": best_wave.description,
            "ttl": 4.0,
            "max_ttl": 4.0,
            "global": best_wave.global_echo,
        })
        if len(self.heard_visual_echoes) > 6:
            self.heard_visual_echoes = self.heard_visual_echoes[-6:]

        # Don't abort an active flank ambush for weak background noise
        if self.ambush_timer > 0 and strength < 0.70:
            return

        if strength >= 0.10 and (strength >= prev_sound * 0.80 or self.brain.vision_level < 0.5):
            dx_s = ox - self.rect.centerx
            dy_s = oy - self.rect.centery
            dist_s = math.hypot(dx_s, dy_s)
            if dist_s > 1.0:
                self.dir_x = dx_s / dist_s
                self.dir_y = dy_s / dist_s
                self.look_angle = math.atan2(self.dir_y, self.dir_x)
            self.brain.learn_from_outcome(+0.25)
            self.rethink_timer = 0.0

    # =========================================================================
    # 2. TACTICAL ABILITIES: VENTS, SOUND LURE, SABOTAGE, AND GAS (NIGHT 3+)
    # =========================================================================

    def _evaluate_vent_shortcut(self, target_tile, game_map):
        """Check whether taking a nearby Vent is worthwhile:
        - Target is across the facility (>= 13 tiles away).
        - An operational known/nearby vent exists (<= 8 tiles from monster).
        - Another operational vent brings the monster significantly closer (saves >= 5.5 tiles).
        """
        if self.vent_cooldown > 0.0 or self.brain.vision_level > 0.35 or target_tile is None:
            return None

        tx_m = self.rect.centerx / TILE_SIZE
        ty_m = self.rect.centery / TILE_SIZE
        direct_dist = math.hypot(target_tile[0] - tx_m, target_tile[1] - ty_m)
        if direct_dist < 13.0:
            return None

        working_vents = [v for v in game_map.vents if not v.broken]
        if len(working_vents) < 2:
            return None

        entry_candidates = []
        for v in working_vents:
            vtx = v.rect.centerx / TILE_SIZE
            vty = v.rect.centery / TILE_SIZE
            entry_dist = math.hypot(vtx - tx_m, vty - ty_m)
            if entry_dist <= 8.0:
                v_room = game_map.get_current_room(v.rect.center)
                known = (entry_dist <= 5.5) or (v_room and v_room.module_id in self.brain.inspected_sectors)
                if known:
                    entry_candidates.append((entry_dist, v))

        if not entry_candidates:
            return None

        entry_candidates.sort(key=lambda x: x[0])
        entry_dist, entry_vent = entry_candidates[0]

        best_exit = None
        best_total_cost = direct_dist - 5.5

        for v_out in working_vents:
            if v_out == entry_vent:
                continue
            otx = v_out.rect.centerx / TILE_SIZE
            oty = v_out.rect.centery / TILE_SIZE
            exit_to_target = math.hypot(target_tile[0] - otx, target_tile[1] - oty)
            vent_cost = entry_dist + 2.0 + exit_to_target
            if vent_cost < best_total_cost:
                best_total_cost = vent_cost
                best_exit = v_out

        if best_exit is not None:
            return {
                "entry": entry_vent,
                "exit": best_exit,
                "final_target": target_tile,
            }
        return None

    def _update_grunts_and_flee_learning(self, dt, player, sound_system):
        """1) Emit occasional ambient grunts for player spatial awareness.
        2) Observe if the player flees those grunts to learn sound-lure ambushes.
        """
        if self.sound_flee_obs is not None:
            self.sound_flee_obs["timer"] -= dt
            if self.sound_flee_obs["timer"] <= 0.0:
                sx, sy = self.sound_flee_obs["pos"]
                cur_dist = math.hypot(player.rect.centerx - sx, player.rect.centery - sy)
                delta_dist = cur_dist - self.sound_flee_obs["init_dist"]
                if delta_dist >= 85.0:
                    self.brain.register_grunt_reaction(True)
                elif delta_dist <= -45.0:
                    self.brain.register_grunt_reaction(False)
                self.sound_flee_obs = None

        if self.brain.vision_level > 0.1 or self.vent_state is not None or self.ambush_timer > 0:
            return

        self.ambient_grunt_timer -= dt
        if self.ambient_grunt_timer <= 0.0:
            self.ambient_grunt_timer = random.uniform(14.0, 23.0)
            ex, ey = self.rect.center
            sound_system.emit_sound(
                "MONSTER_AMBIENT", ex, ey,
                origin="ENTITY", listener_pos=player.rect.center
            )
            dist_p = math.hypot(player.rect.centerx - ex, player.rect.centery - ey)
            if dist_p <= NOISE_MONSTER_PRESENCE and not player.hidden:
                self.sound_flee_obs = {
                    "pos": (ex, ey),
                    "init_dist": dist_p,
                    "timer": 4.0,
                }

    def _execute_sound_lure_trap(self, game_map, sound_system, player):
        """Herding Trap ('Fake Noise at X, Ambush at Y'):
        Emits a deliberate growl at X so the player flees away, while the monster sprints
        (or takes a vent) to intercept at predicted escape point Y.
        """
        ex, ey = self.rect.center
        tx_m = ex / TILE_SIZE
        ty_m = ey / TILE_SIZE

        if self.brain.last_clue_pos is not None and self.brain.clue_age <= 28.0:
            ref_x = self.brain.last_clue_pos[0] / TILE_SIZE
            ref_y = self.brain.last_clue_pos[1] / TILE_SIZE
        else:
            g1_room = next((r for r in game_map.rooms if r.module_id == "G1"), None)
            if g1_room is None:
                return None, None
            ref_x, ref_y = float(g1_room.center_x), float(g1_room.center_y)

        vx = ref_x - tx_m
        vy = ref_y - ty_m
        norm = math.hypot(vx, vy)
        if norm < 1.5:
            ang = random.uniform(0, 2 * math.pi)
            vx, vy = math.cos(ang), math.sin(ang)
        else:
            vx /= norm
            vy /= norm

        ideal_x = max(2.0, min(game_map.width_tiles - 3.0, ref_x + vx * 7.5))
        ideal_y = max(2.0, min(game_map.height_tiles - 3.0, ref_y + vy * 7.5))

        candidates_y = list(game_map.corridor_intersection_tiles) + [
            (v.rect.centerx // TILE_SIZE, v.rect.centery // TILE_SIZE)
            for v in game_map.vents if not v.broken
        ]
        candidates_y = [tile for tile in candidates_y if math.hypot(tile[0] - tx_m, tile[1] - ty_m) >= 8.0]
        if not candidates_y:
            return None, None

        target_y = min(candidates_y, key=lambda tile: math.hypot(tile[0] - ideal_x, tile[1] - ideal_y))

        sound_system.emit_sound(
            "MONSTER_LURE", ex, ey,
            origin="ENTITY", listener_pos=player.rect.center
        )
        self.trap_cooldown = 26.0
        self.ambush_timer = 9.5

        room_y = game_map.get_current_room((target_y[0] * TILE_SIZE + 24, target_y[1] * TILE_SIZE + 24))
        name_y = f"Sector {room_y.module_id}" if room_y else "Intersection"
        return target_y, f"TRAP: Sound lure -> Ambush {name_y}"

    def _try_opportunistic_sabotage(self, game_map, telemetry, night_manager, sound_system, player):
        """Break nearby Cameras or Vents ONLY if the player frequently uses them this match."""
        if self.brain.vision_level > 0.2 or self.vent_state is not None or telemetry is None:
            return

        if self.sabotage_cooldown > 0.0:
            return

        ex, ey = self.rect.center

        # A) Break nearby Camera if player relies heavily on CCTV
        heavy_cctv = (
            telemetry.cctv_uses >= 3
            or telemetry.total_cctv_time >= 18.0
            or telemetry.camera_switches >= 8
        )
        if heavy_cctv:
            for cam in game_map.cameras:
                if not cam.broken and math.hypot(cam.rect.centerx - ex, cam.rect.centery - ey) <= 72.0:
                    game_map.break_specific_camera(cam)
                    sound_system.emit_sound(
                        "CAMERA_BROKEN", cam.rect.centerx, cam.rect.centery,
                        origin="ENTITY", listener_pos=player.rect.center
                    )
                    self.sabotage_cooldown = 26.0
                    self.brain.record_move(f"{int(self.shift_lifetime)}s: SABOTAGED {cam.name}!")
                    self.world_notifications.append(t("pop.sinal_perdido_cam", cam=cam.name))
                    return

        # B) Jam nearby Vent if player relies heavily on Vents
        heavy_vents = telemetry.vent_uses >= 2
        working_vents = [v for v in game_map.vents if not v.broken]
        if heavy_vents and len(working_vents) >= 2:
            planned_vent = self.vent_plan["entry"] if self.vent_plan else None
            for vent in working_vents:
                if vent == planned_vent:
                    continue
                if math.hypot(vent.rect.centerx - ex, vent.rect.centery - ey) <= 72.0:
                    game_map.break_specific_vent(vent, player_pos=player.rect.center)
                    sound_system.emit_sound(
                        "VENT_BROKEN", vent.rect.centerx, vent.rect.centery,
                        origin="ENTITY", listener_pos=player.rect.center
                    )
                    self.sabotage_cooldown = 28.0
                    self.brain.record_move(f"{int(self.shift_lifetime)}s: JAMMED Vent {vent.identifier}!")
                    self.world_notifications.append(t("pop.duto_danificado", id=vent.identifier))
                    return

    def _check_rare_gas_vent_attack(self, dt, game_map, night_manager, sound_system, player):
        if (
            night_manager is None
            or night_manager.current_night < 3
            or night_manager.gas_triggered
            or self.gas_sabotage_done
            or self.shift_lifetime < 60.0
        ):
            return

        self.gas_sabotage_check_timer -= dt
        if self.gas_sabotage_check_timer > 0.0:
            return
        self.gas_sabotage_check_timer = 22.0

        # Check if the player is progressing well (>= 45% of shift tasks done)
        total_target = sum(o.target_count for o in night_manager.objectives)
        total_done = sum(o.completed_count for o in night_manager.objectives)
        doing_well = (total_target > 0 and (total_done / total_target) >= 0.45)
        if not doing_well:
            return

        chance = min(0.45, 0.22 + 0.05 * (night_manager.current_night - 2))
        if random.random() < chance:
            self.gas_sabotage_done = True
            game_map.break_random_vent(player_pos=player.rect.center)
            night_manager.gas_triggered = True
            sound_system.emit_sound(
                "GAS_SABOTAGE", self.rect.centerx, self.rect.centery,
                origin="ENTITY", listener_pos=player.rect.center
            )
            self.brain.record_move(f"{int(self.shift_lifetime)}s: RUPTURED VENTILATION (GAS)!")
            self.world_notifications.append(t("pop.gas_alerta"))

    # =========================================================================
    # 3. NEURAL DECISION -> TACTICAL TARGET SELECTION & A* PATHFINDING
    # =========================================================================

    def _choose_destination_for_action(self, action_idx, game_map, sound_system, player):
        cur_tx = self.rect.centerx // TILE_SIZE
        cur_ty = self.rect.centery // TILE_SIZE

        # 0: HUNT SIGHT or 1: TRACK SOUND
        if action_idx in (0, 1) and self.brain.last_clue_pos is not None:
            px, py = self.brain.last_clue_pos
            target = self._nearest_free_tile(int(px // TILE_SIZE), int(py // TILE_SIZE), game_map)
            if math.hypot(target[0] - cur_tx, target[1] - cur_ty) <= 1.5 and self.brain.vision_level < 0.2:
                if self.brain.remaining_local_searches > 0:
                    return self._choose_local_search(cur_tx, cur_ty, target, game_map)
            reason = "Sight/Light" if action_idx == 0 else self.brain.last_sound_desc[:16]
            return target, f"{self.brain.current_action_name} ({reason})"

        # 4: SET TRAP (Sound Lure at X -> Fast Flank or Vent to Y)
        if action_idx == 4 and self.trap_cooldown <= 0.0:
            lure_target, lure_desc = self._execute_sound_lure_trap(game_map, sound_system, player)
            if lure_target is not None:
                return lure_target, lure_desc

        # Local area search right after losing sight
        if self.brain.remaining_local_searches > 0 and self.brain.last_clue_pos is not None and self.brain.clue_age <= 14.0:
            if action_idx in (3, 4, 5):
                clue_tile = (
                    int(self.brain.last_clue_pos[0] // TILE_SIZE),
                    int(self.brain.last_clue_pos[1] // TILE_SIZE),
                )
                return self._choose_local_search(cur_tx, cur_ty, clue_tile, game_map)

        # 2: GUARD GENERATOR -> room G1
        if action_idx == 2:
            g1_room = next((r for r in game_map.rooms if r.module_id == "G1"), None)
            if g1_room and g1_room.floor_tiles:
                target = random.choice(g1_room.floor_tiles)
                return target, "GUARD GENERATOR (Sector G1)"

        # 3: CUT ROUTE -> intersection or Vent room
        if action_idx == 3:
            cutoff_points = []
            for vent in game_map.vents:
                if not vent.broken:
                    cutoff_points.append((vent.rect.centerx // TILE_SIZE, vent.rect.centery // TILE_SIZE, f"Vent {vent.identifier}"))
            for (ix, iy) in random.sample(game_map.corridor_intersection_tiles, min(4, len(game_map.corridor_intersection_tiles))):
                cutoff_points.append((ix, iy, "Intersection"))

            if cutoff_points:
                if self.brain.last_clue_pos is not None:
                    ref_x = self.brain.last_clue_pos[0] / TILE_SIZE
                    ref_y = self.brain.last_clue_pos[1] / TILE_SIZE
                    filtered = [p for p in cutoff_points if math.hypot(p[0] - cur_tx, p[1] - cur_ty) >= 4.0]
                    if filtered:
                        chosen = min(filtered, key=lambda p: abs(math.hypot(p[0] - ref_x, p[1] - ref_y) - 6.0))
                        return (chosen[0], chosen[1]), f"CUT ROUTE ({chosen[2]})"

                chosen = random.choice(cutoff_points)
                return (chosen[0], chosen[1]), f"CUT ROUTE ({chosen[2]})"

        # 5: SEARCH MAP (or fallback) -> least recently visited room
        best_rooms = []
        for room in game_map.rooms:
            last_visit = self.brain.inspected_sectors.get(room.module_id, -999.0)
            time_since_visit = self.shift_lifetime - last_visit
            dist = math.hypot(room.center_x - cur_tx, room.center_y - cur_ty)
            if dist < 3.0:
                time_since_visit -= 60.0
            best_rooms.append((time_since_visit + random.uniform(0, 8.0), room))

        if best_rooms:
            best_rooms.sort(key=lambda x: x[0], reverse=True)
            target_room = best_rooms[0][1]
            target = random.choice(target_room.floor_tiles) if target_room.floor_tiles else (target_room.center_x, target_room.center_y)
            return target, f"SEARCH (Sector {target_room.module_id})"

        target = random.choice(game_map.corridor_tiles)
        return target, "SEARCH (Hallway)"

    def _choose_local_search(self, cur_tx, cur_ty, clue_tile, game_map):
        self.brain.remaining_local_searches = max(0, self.brain.remaining_local_searches - 1)
        px_t, py_t = clue_tile
        candidates = [
            (tx, ty) for (tx, ty) in game_map.reachable_tiles
            if 2.5 <= math.hypot(tx - px_t, ty - py_t) <= 8.0
            and math.hypot(tx - cur_tx, ty - cur_ty) >= 2.5
        ]
        if candidates:
            target = random.choice(candidates)
            sector_p = self.brain.last_clue_sector or "Area"
            return target, f"LOCAL SEARCH ({sector_p})"
        return clue_tile, "LOCAL SEARCH (Last Clue)"

    @staticmethod
    def _nearest_free_tile(tx, ty, game_map):
        tx = max(1, min(game_map.width_tiles - 2, tx))
        ty = max(1, min(game_map.height_tiles - 2, ty))
        if game_map.grid[ty][tx] == 0:
            return (tx, ty)
        for radius in range(1, 5):
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    nx, ny = tx + dx, ty + dy
                    if 1 <= nx < game_map.width_tiles - 1 and 1 <= ny < game_map.height_tiles - 1:
                        if game_map.grid[ny][nx] == 0:
                            return (nx, ny)
        return game_map.spawn_tile

    def _compute_astar_path(self, start, goal, game_map):
        """A* on the 44x32 grid:
        - Normal closed doors: cost +3 (opens quickly).
        - Padlocked doors: cost +12 (takes alternate door if nearby, else breaks through).
        """
        if start == goal:
            return []

        grid = game_map.grid
        w_t, h_t = game_map.width_tiles, game_map.height_tiles
        closed_doors = self._closed_door_tiles(game_map)
        locked_doors = self._locked_door_tiles(game_map)

        frontier = [(0, start)]
        came_from = {start: None}
        g_cost = {start: 0}

        while frontier:
            _, current = heapq.heappop(frontier)
            if current == goal:
                break

            ax, ay = current
            cur_g = g_cost[current]

            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = ax + dx, ay + dy
                if not (0 <= nx < w_t and 0 <= ny < h_t):
                    continue
                if grid[ny][nx] == 1:
                    continue

                if (nx, ny) in locked_doors:
                    step_cost = 12
                elif (nx, ny) in closed_doors:
                    step_cost = 3
                else:
                    step_cost = 1

                new_g = cur_g + step_cost
                neighbor = (nx, ny)
                if neighbor not in g_cost or new_g < g_cost[neighbor]:
                    g_cost[neighbor] = new_g
                    priority = new_g + abs(goal[0] - nx) + abs(goal[1] - ny)
                    heapq.heappush(frontier, (priority, neighbor))
                    came_from[neighbor] = current

        if goal not in came_from:
            return []

        path = []
        cur = goal
        while cur != start and cur is not None:
            path.append(cur)
            cur = came_from.get(cur)
        path.reverse()
        return path

    # =========================================================================
    # 4. FULL UPDATE LOOP
    # =========================================================================

    def update(
        self, dt, player, game_map, sound_system, telemetry,
        power_on, flashlight_active, world_flashlight_angle, night_manager=None
    ):
        self.shift_lifetime += dt
        self.vent_cooldown = max(0.0, self.vent_cooldown - dt)
        self.trap_cooldown = max(0.0, self.trap_cooldown - dt)
        self.sabotage_cooldown = max(0.0, self.sabotage_cooldown - dt)
        self.ambush_timer = max(0.0, self.ambush_timer - dt)

        self.brain.update_memory_timers(dt)
        self.brain.assimilate_behavioral_telemetry(dt, telemetry)

        for echo in self.heard_visual_echoes:
            echo["ttl"] -= dt
        self.heard_visual_echoes = [e for e in self.heard_visual_echoes if e["ttl"] > 0.0]

        # If currently crawling inside a vent:
        if self.vent_state is not None:
            self.vent_state["timer"] -= dt
            if self.vent_state["timer"] <= 0.0:
                v_in = self.vent_state["entry"]
                v_out = self.vent_state["exit"]
                post_vent_target = self.vent_state["final_target"]
                v_in.monster_inside = False
                v_out.monster_inside = False
                v_out.open_temporarily(0.95)
                sound_system.emit_sound(
                    "VENT_OPEN", v_out.rect.centerx, v_out.rect.centery,
                    origin="ENTITY", listener_pos=player.rect.center
                )

                self.rect.center = v_out.rect.center
                self.pos_x, self.pos_y = float(self.rect.x), float(self.rect.y)
                self.vent_state = None
                self.vent_cooldown = 18.0

                sound_system.emit_sound(
                    "VENT_EXIT", v_out.rect.centerx, v_out.rect.centery,
                    origin="ENTITY", listener_pos=player.rect.center
                )
                start_t = (self.rect.centerx // TILE_SIZE, self.rect.centery // TILE_SIZE)
                self.target_tile = post_vent_target
                self.path_tiles = self._compute_astar_path(start_t, post_vent_target, game_map)
                self.rethink_timer = 2.5
                self.brain.record_move(
                    f"{int(self.shift_lifetime)}s: Exited VENT {v_out.identifier}!"
                )
            return

        monster_room = game_map.get_current_room(self.rect.center)
        if monster_room is not None:
            self.brain.inspected_sectors[monster_room.module_id] = self.shift_lifetime

        # Waiting in front of locker during first-person evasion minigame
        if self.checking_locker:
            if self.target_seen_locker is not None:
                dx_a = self.target_seen_locker.rect.centerx - self.rect.centerx
                dy_a = self.target_seen_locker.rect.centery - self.rect.centery
                d_a = math.hypot(dx_a, dy_a)
                if d_a > 1.0:
                    self.dir_x, self.dir_y = dx_a / d_a, dy_a / d_a
                    self.look_angle = math.atan2(self.dir_y, self.dir_x)
            return

        # Approaching a locker where the player was seen hiding
        if self.target_seen_locker is not None:
            if not self.target_seen_locker.occupied:
                self.target_seen_locker = None
            else:
                locker_dist = math.hypot(
                    self.target_seen_locker.rect.centerx - self.rect.centerx,
                    self.target_seen_locker.rect.centery - self.rect.centery
                )
                if locker_dist <= 72.0:
                    self.checking_locker = True
                    self.path_tiles.clear()
                    self.brain.current_target_desc = "CHECKING LOCKER!"
                    return

        # 1. Honest Senses + Grunts / Flee Learning + Sabotage
        self._process_vision(dt, player, game_map, sound_system, power_on, flashlight_active, world_flashlight_angle)
        self._process_hearing(sound_system, game_map)

        # Hold for 2 seconds roaring right after spotting the player
        if self.spotted_roar_timer > 0.0:
            self.spotted_roar_timer = max(0.0, self.spotted_roar_timer - dt)
            self.brain.current_target_desc = f"ROARING! ({self.spotted_roar_timer:.1f}s)"
            if self.spotted_roar_timer == 0.0:
                self.rethink_timer = 0.0
            return

        self._update_grunts_and_flee_learning(dt, player, sound_system)
        self._try_opportunistic_sabotage(game_map, telemetry, night_manager, sound_system, player)
        self._check_rare_gas_vent_attack(dt, game_map, night_manager, sound_system, player)

        # 2. Arriving at a planned entry vent for fast travel
        if self.vent_plan is not None:
            v_in = self.vent_plan["entry"]
            v_out = self.vent_plan["exit"]
            if v_in.broken or v_out.broken:
                self.vent_plan = None
            elif math.hypot(v_in.rect.centerx - self.rect.centerx, v_in.rect.centery - self.rect.centery) <= 34.0:
                vent_dist = math.hypot(v_out.rect.centerx - v_in.rect.centerx, v_out.rect.centery - v_in.rect.centery)
                crawl_dur = 1.05 + min(0.85, vent_dist / 1800.0)
                v_in.monster_inside = True
                v_out.monster_inside = True
                v_in.open_temporarily(0.95)
                sound_system.emit_sound(
                    "VENT_OPEN", v_in.rect.centerx, v_in.rect.centery,
                    origin="ENTITY", listener_pos=player.rect.center
                )
                self.vent_state = {
                    "entry": v_in,
                    "exit": v_out,
                    "timer": crawl_dur,
                    "final_target": self.vent_plan["final_target"],
                }
                self.vent_plan = None
                self.path_tiles.clear()
                sound_system.emit_sound(
                    "VENT_ENTER", v_in.rect.centerx, v_in.rect.centery,
                    origin="ENTITY", listener_pos=player.rect.center
                )
                self.brain.current_target_desc = f"VENT {v_in.identifier} -> {v_out.identifier}!"
                self.brain.record_move(
                    f"{int(self.shift_lifetime)}s: Entered VENT {v_in.identifier} -> {v_out.identifier}"
                )
                return

        # 3. Neural Network Re-evaluation
        self.rethink_timer -= dt
        reached_goal = (not self.path_tiles and self.target_tile is not None and self.vent_plan is None)

        if reached_goal:
            if self.brain.vision_level == 0.0 and self.brain.sound_level < 0.15 and self.brain.clue_age > 5.0:
                self.brain.learn_from_outcome(-0.15)
            self.target_tile = None
            self.rethink_timer = 0.0

        if self.rethink_timer <= 0.0 and self.forcing_door is None and self.target_seen_locker is None:
            old_action = self.brain.current_action_name
            old_target = self.brain.current_target_desc
            can_trap = (
                self.trap_cooldown <= 0.0
                and self.brain.beliefs.get("flees_sound", 0.0) >= 0.34
                and self.ambush_timer <= 0.0
            )
            action_idx = self.brain.decide_action(power_on, can_set_trap=can_trap)
            new_tile, target_desc = self._choose_destination_for_action(action_idx, game_map, sound_system, player)

            start_tile = (self.rect.centerx // TILE_SIZE, self.rect.centery // TILE_SIZE)

            shortcut = self._evaluate_vent_shortcut(new_tile, game_map)
            if shortcut is not None:
                self.vent_plan = shortcut
                v_in = shortcut["entry"]
                v_out = shortcut["exit"]
                vent_tile = (v_in.rect.centerx // TILE_SIZE, v_in.rect.centery // TILE_SIZE)
                self.target_tile = vent_tile
                self.path_tiles = self._compute_astar_path(start_tile, vent_tile, game_map)
                target_desc = f"VENT SHORTCUT {v_in.identifier}->{v_out.identifier}"
            else:
                self.vent_plan = None
                self.target_tile = new_tile
                self.path_tiles = self._compute_astar_path(start_tile, new_tile, game_map)

            self.brain.current_target_desc = target_desc
            self.rethink_timer = 0.55 if action_idx in (0, 1) else (3.6 if self.ambush_timer > 0 else 2.6)

            if target_desc != old_target or old_action != self.brain.current_action_name:
                self.brain.record_move(f"{int(self.shift_lifetime)}s: {target_desc}")

        # 4. Physical breaking of padlocked door (3 heavy strikes)
        if self.forcing_door is not None:
            target_door = self.forcing_door
            if not target_door.locked or target_door.open:
                self.forcing_door = None
            else:
                self.door_strike_timer -= dt
                if self.door_strike_timer <= 0.0:
                    self.door_strikes += 1
                    target_door.force_progress = min(100.0, self.door_strikes * 34.0)
                    if self.door_strikes >= 3:
                        target_door.locked = False
                        target_door.open = True
                        target_door.color = COLOR_DOOR_OPEN
                        target_door.force_progress = 0.0
                        sound_system.emit_sound(
                            "DOOR_BROKEN", target_door.rect.centerx, target_door.rect.centery,
                            origin="ENTITY", listener_pos=player.rect.center
                        )
                        self.brain.record_move(f"{int(self.shift_lifetime)}s: BROKE locked door!")
                        self.world_notifications.append(t("pop.porta_arrombada"))
                        self.forcing_door = None
                        self.door_strikes = 0
                    else:
                        sound_system.emit_sound(
                            "DOOR_FORCE", target_door.rect.centerx, target_door.rect.centery,
                            origin="ENTITY", listener_pos=player.rect.center
                        )
                        self.door_strike_timer = 0.85
                return

        if self.open_door_timer > 0.0:
            self.open_door_timer -= dt
            return

        # 5. Physical locomotion
        if self.path_tiles:
            next_tx, next_ty = self.path_tiles[0]

            closed_doors = self._closed_door_tiles(game_map)
            if (next_tx, next_ty) in closed_doors:
                door = closed_doors[(next_tx, next_ty)]
                door_dist = math.hypot(door.rect.centerx - self.rect.centerx, door.rect.centery - self.rect.centery)
                if door_dist <= TILE_SIZE * 1.08:
                    if door.locked:
                        self.forcing_door = door
                        self.door_strikes = 0
                        self.door_strike_timer = 0.25
                        self.brain.current_target_desc = "FORCING DOOR!"
                        self.brain.record_move(f"{int(self.shift_lifetime)}s: Forcing padlocked door!")
                        return
                    else:
                        door.toggle()
                        sound_system.emit_sound(
                            "DOOR_OPEN", door.rect.centerx, door.rect.centery,
                            origin="ENTITY", listener_pos=player.rect.center
                        )
                        self.open_door_timer = 0.30
                        return

            target_px = next_tx * TILE_SIZE + TILE_SIZE * 0.5
            target_py = next_ty * TILE_SIZE + TILE_SIZE * 0.5
            dx = target_px - self.rect.centerx
            dy = target_py - self.rect.centery
            dist = math.hypot(dx, dy)

            if dist <= 7.0:
                self.path_tiles.pop(0)
            else:
                nx = dx / dist
                ny = dy / dist
                self.dir_x, self.dir_y = nx, ny
                self.look_angle = math.atan2(ny, nx)

                running_now = (
                    self.brain.current_action_idx == 0
                    or (self.brain.current_action_idx == 1 and self.brain.sound_level >= 0.42)
                    or self.ambush_timer > 0.0
                    or self.vent_plan is not None
                )
                speed = ENTITY_ALERT_SPEED if running_now else ENTITY_PATROL_SPEED

                if running_now:
                    self._run_step_timer = min(self._run_step_timer, 0.29) - dt
                    if self._run_step_timer <= 0.0:
                        self._run_step_timer = 0.29
                        sound_system.emit_sound(
                            "MONSTER_RUN", self.rect.centerx, self.rect.centery,
                            origin="ENTITY", listener_pos=player.rect.center
                        )
                else:
                    self._run_step_timer -= dt
                    if self._run_step_timer <= 0.0:
                        self._run_step_timer = 0.58
                        sound_system.emit_sound(
                            "MONSTER_STEP", self.rect.centerx, self.rect.centery,
                            origin="ENTITY", listener_pos=player.rect.center
                        )

                obstacles = game_map.get_nearby_obstacles(self.rect)

                self.pos_x += nx * speed * dt
                self.rect.x = round(self.pos_x)
                for obs in obstacles:
                    if self.rect.colliderect(obs):
                        if nx > 0:
                            self.rect.right = obs.left
                        elif nx < 0:
                            self.rect.left = obs.right
                        self.pos_x = float(self.rect.x)

                self.pos_y += ny * speed * dt
                self.rect.y = round(self.pos_y)
                for obs in obstacles:
                    if self.rect.colliderect(obs):
                        if ny > 0:
                            self.rect.bottom = obs.top
                        elif ny < 0:
                            self.rect.top = obs.bottom
                        self.pos_y = float(self.rect.y)

        # Anti-corner stuck recovery & real movement flag for animation
        frame_move = math.hypot(self.pos_x - self._prev_pos[0], self.pos_y - self._prev_pos[1])
        self._prev_pos = (self.pos_x, self.pos_y)
        self._is_moving = frame_move > 0.25 and not self.captured_player and not self.checking_locker and self.forcing_door is None
        if self.path_tiles and frame_move < 0.25:
            self._stuck_timer += dt
            if self._stuck_timer >= 0.75:
                tx_c = self.rect.centerx // TILE_SIZE
                ty_c = self.rect.centery // TILE_SIZE
                self.rect.center = (tx_c * TILE_SIZE + TILE_SIZE // 2, ty_c * TILE_SIZE + TILE_SIZE // 2)
                self.pos_x, self.pos_y = float(self.rect.x), float(self.rect.y)
                self._stuck_timer = 0.0
                self.rethink_timer = 0.0
        else:
            self._stuck_timer = 0.0

        # 6. Capture player (unless hidden in locker or entity is inside a vent)
        if not player.hidden and self.vent_state is None and self.rect.colliderect(player.rect):
            self.captured_player = True
            self.brain.learn_from_outcome(+1.0)

    def draw(self, surface, camera_offset, visible_room, game_map):
        if self.vent_state is not None:
            return

        entity_room = game_map.get_current_room(self.rect.center)
        if visible_room != entity_room:
            return

        r = self.rect.move(camera_offset)
        if self.spotted_roar_timer > 0.0:
            pulse_r = r.inflate(4, 4)
            pygame.draw.rect(surface, (255, 120, 40), pulse_r, width=2, border_radius=6)

        is_roaring = self.spotted_roar_timer > 0.0
        is_running = getattr(self, "alert_timer", 0.0) > 0.0 or getattr(self, "_in_visual_chase", False)
        is_moving = (
            bool(getattr(self, "_is_moving", True))
            and not self.captured_player
            and not self.checking_locker
            and self.forcing_door is None
            and getattr(self, "idle_pause_timer", 0.0) <= 0.0
        )

        if is_roaring:
            anim_state = "roar"
            frame_ms = 140
            frame_idx = (pygame.time.get_ticks() // frame_ms) % 4
        elif not is_moving:
            anim_state = "idle"
            frame_idx = 0
        elif is_running:
            anim_state = "run"
            frame_ms = 110
            frame_idx = (pygame.time.get_ticks() // frame_ms) % 4
        else:
            anim_state = "walk"
            frame_ms = 175
            frame_idx = (pygame.time.get_ticks() // frame_ms) % 4

        if abs(self.dir_x) >= abs(self.dir_y):
            direction = "side"
            flip_x = self.dir_x < 0
        elif self.dir_y < 0:
            direction = "back"
            flip_x = False
        else:
            direction = "front"
            flip_x = False

        if not hasattr(self, "_scaled_anim_cache"):
            self._scaled_anim_cache = {}
        cache_key = (anim_state, direction, flip_x, frame_idx)
        scaled_surf = self._scaled_anim_cache.get(cache_key)
        if scaled_surf is None:
            sprite_name = f"idle_{direction}.png" if anim_state == "idle" else f"{anim_state}_{direction}_{frame_idx}.png"
            raw_surf = SpriteManager.get_character_sprite("monstro", sprite_name)
            if raw_surf is None and anim_state != "walk":
                raw_surf = SpriteManager.get_character_sprite("monstro", f"walk_{direction}_{frame_idx}.png")
            if raw_surf is not None:
                target_h = int(TILE_SIZE * 2.2)
                aspect = raw_surf.get_width() / max(1, raw_surf.get_height())
                target_w = max(1, int(target_h * aspect))
                scaled_surf = pygame.transform.smoothscale(raw_surf, (target_w, target_h))
                if flip_x:
                    scaled_surf = pygame.transform.flip(scaled_surf, True, False)
                self._scaled_anim_cache[cache_key] = scaled_surf

        if scaled_surf is not None:
            draw_rect = scaled_surf.get_rect(midbottom=(r.centerx, r.bottom + 4))
            surface.blit(scaled_surf, draw_rect)
            return

        walk_surf = SpriteManager.get_character_sprite("monstro", f"walk_{frame_idx}.png")
        if walk_surf is not None:
            angle = -math.degrees(math.atan2(self.dir_y, self.dir_x)) - 90.0
            rot_surf = pygame.transform.rotate(walk_surf, angle)
            surface.blit(rot_surf, rot_surf.get_rect(center=r.center))
            return

        pygame.draw.rect(surface, self.color, r, border_radius=4)
        border = (255, 140, 50) if self.spotted_roar_timer > 0 else (
            (255, 235, 110) if self.ambush_timer > 0 else (255, 215, 220)
        )
        pygame.draw.rect(surface, border, r, width=2, border_radius=4)

        eye_x = int(r.centerx + self.dir_x * 11)
        eye_y = int(r.centery + self.dir_y * 11)
        pygame.draw.circle(surface, (255, 240, 120), (eye_x, eye_y), 3)
