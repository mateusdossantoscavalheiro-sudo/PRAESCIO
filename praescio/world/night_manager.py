import random
import pygame
from config import (
    TILE_SIZE,
    COLOR_OIL_SPILL, COLOR_VALVE_INACTIVE,
    COLOR_SQUEEGEE, COLOR_TRASH_BAG, COLOR_INCINERATOR,
)
from world.interactables import InteractableObject
from world.sprites import SpriteManager
from world.i18n import t

_WALL_DIR_SPRITE = {
    "up": "cima",
    "down": "baixo",
    "left": "esquerda",
    "right": "direita",
}


class InteractiveTask:
    def __init__(self, x, y, name, task_type, sequence_order=0, room_ref=None, wall_dir="up"):
        if task_type == "DOCUMENT":
            self.rect = pygame.Rect(x, y, TILE_SIZE * 2, TILE_SIZE)
        elif task_type in ("VALVE", "PANEL"):
            self.rect = pygame.Rect(x, y, TILE_SIZE, TILE_SIZE)
        else:
            self.rect = pygame.Rect(x, y, 30, 30)
        self.name = name
        self.task_type = task_type  # 'PANEL', 'DOCUMENT', 'OIL', 'VALVE', 'TRASH'
        self.sequence_order = sequence_order
        self.room_ref = room_ref
        self.wall_dir = wall_dir
        self.completed = False
        self.progress = 0.0
        self.required_time = 2.0
        self.oil_variant = random.randint(1, 3) if task_type == "OIL" else 1
        self.desk_variant = random.randint(1, 3) if task_type == "DOCUMENT" else 1

    def interact(self, dt):
        """Advance continuous hold task (electrical panel) over time."""
        if self.task_type == "PANEL":
            self.progress += dt
            if self.progress >= self.required_time:
                self.completed = True
                return "COMPLETED"
            return "PROGRESS"
        return None

    def draw(self, surface, camera_offset, font):
        if self.completed and self.task_type not in ("DOCUMENT", "VALVE", "PANEL"):
            return

        r = self.rect.move(camera_offset)

        if self.task_type == "PANEL":
            p_state = "fechado" if self.completed else "aberto"
            p_dir = _WALL_DIR_SPRITE.get(self.wall_dir, "cima")
            p_surf = SpriteManager.get_structure_sprite(f"painel_{p_dir}_{p_state}.png")
            if p_surf is not None:
                surface.blit(p_surf, (r.centerx - p_surf.get_width() // 2, r.centery - p_surf.get_height() // 2))
            else:
                pygame.draw.rect(surface, (230, 180, 40), r, border_radius=4)
                pygame.draw.rect(surface, (255, 255, 255), r, width=2, border_radius=4)
        elif self.task_type == "DOCUMENT":
            suffix = "vazia" if self.completed else "doc"
            desk_surf = SpriteManager.get_structure_sprite(f"mesa_{self.desk_variant}_{suffix}.png")
            if desk_surf is not None:
                px = r.centerx - desk_surf.get_width() // 2
                py = r.bottom - desk_surf.get_height()
                surface.blit(desk_surf, (px, py))
            else:
                pygame.draw.rect(surface, (235, 235, 245), r, border_radius=3)
                pygame.draw.rect(surface, (150, 150, 160), r, width=1, border_radius=3)
        elif self.task_type == "OIL":
            oil_surf = SpriteManager.get_structure_sprite(f"oleo_{self.oil_variant}.png")
            if oil_surf is not None:
                surface.blit(oil_surf, (r.centerx - oil_surf.get_width() // 2, r.centery - oil_surf.get_height() // 2))
            else:
                pygame.draw.circle(surface, COLOR_OIL_SPILL, r.center, 18)
                pygame.draw.circle(surface, (50, 55, 60), r.center, 18, width=2)
        elif self.task_type == "VALVE":
            v_state = "apertada" if self.completed else "solta"
            v_dir = _WALL_DIR_SPRITE.get(self.wall_dir, "cima")
            v_surf = SpriteManager.get_structure_sprite(f"valvula_{v_dir}_{v_state}.png")
            if v_surf is not None:
                surface.blit(v_surf, (r.centerx - v_surf.get_width() // 2, r.centery - v_surf.get_height() // 2))
            else:
                pygame.draw.circle(surface, COLOR_VALVE_INACTIVE, r.center, 14)
                pygame.draw.circle(surface, (240, 240, 240), r.center, 14, width=2)
        elif self.task_type == "TRASH":
            trash_surf = SpriteManager.get_item_sprite("TRASH_BAG", max(r.width, 32))
            if trash_surf is not None:
                pos_x = r.centerx - trash_surf.get_width() // 2
                pos_y = r.centery - trash_surf.get_height() // 2
                surface.blit(trash_surf, (pos_x, pos_y))
            else:
                pygame.draw.rect(surface, COLOR_TRASH_BAG, r, border_radius=6)
                pygame.draw.rect(surface, (110, 110, 120), r, width=2, border_radius=6)


class IncineratorBin:
    def __init__(self, x, y, room_ref=None):
        self.rect = pygame.Rect(x, y, 36, 36)
        self.name = "INCINERATOR"
        self.room_ref = room_ref
        self.has_trash = False

    def is_near(self, point, dist):
        cx, cy = self.rect.center
        px, py = point
        return ((cx - px) ** 2 + (cy - py) ** 2) <= (dist ** 2)

    def draw(self, surface, camera_offset):
        r = self.rect.move(camera_offset)
        filename = "lixeira_cheia.png" if self.has_trash else "lixeira_vazia.png"
        surf = SpriteManager.get_structure_sprite(filename)
        if surf is not None:
            px = r.centerx - surf.get_width() // 2
            py = r.bottom - surf.get_height()
            surface.blit(surf, (px, py))
            return
        pygame.draw.rect(surface, COLOR_INCINERATOR, r, border_radius=4)
        pygame.draw.rect(surface, (255, 255, 255), r, width=2, border_radius=4)


class ShiftObjective:
    def __init__(self, task_type, i18n_key, target_count):
        self.task_type = task_type
        self.i18n_key = i18n_key
        self.target_count = target_count
        self.completed_count = 0

    @property
    def completed(self):
        return self.completed_count >= self.target_count


class NightManager:
    def __init__(self):
        self.current_night = 1
        self.dice_timer = 20.0

        # Dynamic toxic gas attributes
        self.gas_triggered = False
        self.gas_check_timer = 120.0

        self.objectives = []
        self.physical_tasks = []
        self.active_task = None
        self.expected_valve = 1
        self.incinerator = None
        self._hud_cache = {}

        self.start_night(1)

    def _hud_txt(self, font, text, color):
        key = (id(font), text, color)
        surf = self._hud_cache.get(key)
        if surf is None:
            if len(self._hud_cache) >= 128:
                self._hud_cache.clear()
            surf = font.render(text, True, color)
            self._hud_cache[key] = surf
        return surf

    def start_night(self, night_number, game_map=None):
        self.current_night = night_number
        self.dice_timer = random.uniform(25.0, 40.0)
        self.gas_triggered = False
        self.gas_check_timer = random.uniform(90.0, 300.0)

        self.objectives.clear()
        self.physical_tasks.clear()
        self.active_task = None
        self.expected_valve = 1

        if self.current_night <= 2:
            task_count = 1
        elif self.current_night <= 4:
            task_count = 2
        elif self.current_night == 5:
            task_count = 3
        else:
            task_count = 4

        possible_pool = [
            ("PANEL", "task.PAINEL", min(6, 3 + (self.current_night // 2))),
            ("DOCUMENT", "task.DOCUMENTO", min(7, 4 + (self.current_night // 2))),
            ("OIL", "task.OLEO", min(5, 2 + (self.current_night // 2))),
            ("VALVE", "task.VALVULA", min(7, 3 + (self.current_night // 2))),
            ("TRASH", "task.LIXO", min(5, 2 + (self.current_night // 2))),
        ]

        if self.current_night == 1:
            selected = [random.choice(possible_pool[:2])]
        else:
            random.shuffle(possible_pool)
            selected = possible_pool[:task_count]

        for task_type, i18n_key, total in selected:
            self.objectives.append(ShiftObjective(task_type, i18n_key, total))

        if game_map is not None:
            self.spawn_map_elements(game_map)

    def spawn_map_elements(self, game_map):
        self.physical_tasks.clear()
        available_rooms = [r for r in game_map.rooms if r.module_id != "A1"]

        # Incinerator always against a free wall in Security Room (A1)
        security_room = next(r for r in game_map.rooms if r.module_id == "A1")
        ix, iy = game_map.get_internal_position(security_room, 0.75, 0.75, preference="wall")
        self.incinerator = IncineratorBin(ix, iy, room_ref=security_room)

        needs_squeegee = False
        room_load = {r.module_id: 0 for r in available_rooms}

        for obj in self.objectives:
            if obj.task_type == "OIL":
                needs_squeegee = True

            pref = "wall" if obj.task_type in ("PANEL", "VALVE") else "center"

            sorted_rooms = list(available_rooms)
            random.shuffle(sorted_rooms)
            sorted_rooms.sort(key=lambda r: room_load[r.module_id])

            last_room = None
            created_for_obj = 0
            for i in range(obj.target_count):
                room = sorted_rooms[i % len(sorted_rooms)]
                if obj.task_type == "VALVE" and room == last_room and len(sorted_rooms) > 1:
                    room = sorted_rooms[(i + 1) % len(sorted_rooms)]

                wall_dir = "up"
                if obj.task_type in ("VALVE", "PANEL"):
                    tx, ty, w_dir = game_map.get_strict_wall_position(room)
                    if w_dir is None:
                        for alt_room in sorted_rooms:
                            tx, ty, w_dir = game_map.get_strict_wall_position(alt_room)
                            if w_dir is not None:
                                room = alt_room
                                break
                    if w_dir is None:
                        continue
                    wall_dir = w_dir
                elif obj.task_type == "DOCUMENT":
                    tx, ty = game_map.get_internal_position(room, 2, 1, preference="center")
                else:
                    tx, ty = game_map.get_internal_position(room, 0.65, 0.65, preference=pref)

                last_room = room
                room_load[room.module_id] += 1
                created_for_obj += 1
                order = created_for_obj if obj.task_type == "VALVE" else 0
                phys_task = InteractiveTask(
                    tx, ty,
                    f"{obj.task_type}_{created_for_obj}",
                    obj.task_type,
                    sequence_order=order,
                    room_ref=room,
                    wall_dir=wall_dir,
                )
                self.physical_tasks.append(phys_task)

            if created_for_obj > 0:
                obj.target_count = created_for_obj

        if needs_squeegee:
            rx, ry = game_map.get_internal_position(security_room, 0.5, 0.5, preference="center")
            squeegee = InteractableObject(rx, ry, 0.5, 0.5, "SQUEEGEE", COLOR_SQUEEGEE, collectible=True)
            game_map.interactables.append(squeegee)
            if hasattr(game_map, "register_dynamic_interactable"):
                game_map.register_dynamic_interactable(squeegee)

    def update_dice(self, dt):
        self.dice_timer -= dt
        if self.dice_timer <= 0:
            self.dice_timer = random.uniform(25.0, 40.0)
            roll = random.randint(1, 6)
            danger_threshold = max(2, 7 - self.current_night)
            if roll >= danger_threshold:
                systems = ["VENT_BREAK", "CAMERA_BREAK", "GENERATOR_TRIP"]
                weights = [35, 35, 30]
                event = random.choices(systems, weights=weights, k=1)[0]
                return event, roll
        return None, None

    def check_gas_incident(self, dt):
        if self.gas_triggered:
            return False

        self.gas_check_timer -= dt
        if self.gas_check_timer <= 0:
            chances = {1: 0.10, 2: 0.30, 3: 0.55, 4: 0.75}
            prob = chances.get(self.current_night, 0.90)

            if random.random() < prob:
                self.gas_triggered = True
                return True
            else:
                self.gas_check_timer = random.uniform(80.0, 160.0)

        return False

    def record_progress(self, task_type):
        for o in self.objectives:
            if o.task_type == task_type:
                o.completed_count += 1
                break

    def all_tasks_completed(self):
        return all(o.completed for o in self.objectives)

    def get_hud_height(self):
        """Return safe Y coordinate below the objectives list (prevents HUD overlap)."""
        return 36 + len(self.objectives) * 18 + 26

    def draw_hud(self, surface, font):
        night_txt = self._hud_txt(font, t("night.hud_noite", n=self.current_night), (240, 215, 60))
        surface.blit(night_txt, (20, 16))

        for idx, obj in enumerate(self.objectives):
            color = (80, 220, 120) if obj.completed else (225, 230, 240)
            loc_desc = t(obj.i18n_key)
            task_txt = self._hud_txt(font, f"• {loc_desc}: {obj.completed_count}/{obj.target_count}", color)
            surface.blit(task_txt, (20, 36 + idx * 18))

        if self.active_task and not self.active_task.completed:
            sw, sh = surface.get_size()
            cx = sw // 2 - 80
            cy = sh // 2 + 40
            pct = min(1.0, self.active_task.progress / self.active_task.required_time)
            pygame.draw.rect(surface, (30, 30, 35), (cx, cy, 160, 16), border_radius=4)
            pygame.draw.rect(surface, (230, 180, 50), (cx, cy, int(160 * pct), 16), border_radius=4)
            pygame.draw.rect(surface, (255, 255, 255), (cx, cy, 160, 16), width=1, border_radius=4)
