import pygame
from config import (
    TILE_SIZE, COLOR_PLAYER, PLAYER_WALK_SPEED,
    SPRINT_MULTIPLIER, MAX_STAMINA,
    STAMINA_DRAIN_PER_SEC, STAMINA_RECOVERY_PER_SEC,
    WALK_NOISE_RADIUS, SPRINT_NOISE_RADIUS,
    MAX_INVENTORY_SLOTS, MASK_FILTER_DURATION,
    SUFFOCATION_TIME_NO_MASK,
)
from world.sprites import SpriteManager


class Player:
    # Per-frame lens/tip coordinates (rx, ry) normalized to the dedicated flashlight_*.png sprite.
    # For 'side', values assume facing RIGHT; they are mirrored automatically when flip_x=True.
    FLASHLIGHT_LENS_ANCHORS = {
        "front": {
            "idle": ((0.287, 0.643),),
            "walk": ((0.227, 0.649), (0.235, 0.651), (0.234, 0.650), (0.233, 0.649)),
            "run":  ((0.416, 0.397), (0.232, 0.558), (0.219, 0.548), (0.428, 0.412)),
        },
        "back": {
            "idle": ((0.726, 0.610),),
            "walk": ((0.886, 0.614), (0.886, 0.614), (0.890, 0.614), (0.890, 0.614)),
            "run":  ((0.906, 0.317), (0.862, 0.415), (0.902, 0.565), (0.858, 0.413)),
        },
        "side": {
            "idle": ((0.684, 0.535),),
            "walk": ((0.895, 0.558), (0.581, 0.642), (0.900, 0.550), (0.577, 0.641)),
            "run":  ((0.945, 0.416), (0.864, 0.447), (0.955, 0.414), (0.870, 0.428)),
        },
    }

    # Exact measured head X center (normalized) for dedicated flashlight_*.png sprites,
    # compensating for the flashlight extending sideways and shifting draw_rect.centerx.
    HEAD_X_FL = {
        "front": {
            "idle": (0.534,),
            "walk": (0.498, 0.500, 0.500, 0.498),
            "run":  (0.490, 0.508, 0.513, 0.495),
        },
        "back": {
            "idle": (0.478,),
            "walk": (0.470, 0.470, 0.470, 0.469),
            "run":  (0.512, 0.513, 0.465, 0.511),
        },
        "side": {
            "idle": (0.453,),
            "walk": (0.497, 0.534, 0.502, 0.533),
            "run":  (0.522, 0.523, 0.530, 0.515),
        },
    }

    def __init__(self, x, y):
        size = int(TILE_SIZE * 0.7)
        self.pos_x = float(x)
        self.pos_y = float(y)
        self.rect = pygame.Rect(round(self.pos_x), round(self.pos_y), size, size)
        self.color = COLOR_PLAYER

        # Stamina and Noise
        self.stamina = MAX_STAMINA
        self.max_stamina = MAX_STAMINA
        self.sprinting = False
        self.exhausted = False
        self.current_noise_radius = 0.0

        # State and Inventory
        self.inventory = []
        self.active_slot = 0
        self.hidden = False
        self.locker_lockout_timer = 0.0

        # Gas System
        self.wearing_mask = False
        self.filter_remaining = MASK_FILTER_DURATION
        self.suffocation_timer = SUFFOCATION_TIME_NO_MASK
        self.dead_from_gas = False

        # Flashlight
        self.flashlight_on = False

        # Directional sprite animation state
        self.dir_x = 0.0
        self.dir_y = 1.0
        self._is_moving = False
        self._scaled_anim_cache = {}
        self._mask_cache = {}
        self.flashlight_tip_screen = None
        self.flashlight_tip_world = None

    def toggle_flashlight(self):
        item = self.selected_item()
        if item and item.name == "FLASHLIGHT":
            self.flashlight_on = not self.flashlight_on
            return "ON" if self.flashlight_on else "OFF"
        self.flashlight_on = False
        return "NO_FLASHLIGHT"

    def can_collect(self):
        return len(self.inventory) < MAX_INVENTORY_SLOTS

    def add_item(self, item):
        if self.can_collect():
            self.inventory.append(item)
            return True
        return False

    def drop_active_item(self):
        if 0 <= self.active_slot < len(self.inventory):
            item = self.inventory.pop(self.active_slot)
            if self.active_slot >= len(self.inventory) and self.active_slot > 0:
                self.active_slot -= 1
            if item.name == "GAS_MASK" and not any(it.name == "GAS_MASK" for it in self.inventory):
                self.wearing_mask = False
            if item.name == "FLASHLIGHT" and not any(it.name == "FLASHLIGHT" for it in self.inventory):
                self.flashlight_on = False
            return item
        return None

    def selected_item(self):
        if 0 <= self.active_slot < len(self.inventory):
            return self.inventory[self.active_slot]
        return None

    def toggle_mask(self):
        if self.wearing_mask:
            self.wearing_mask = False
            return "UNEQUIPPED"

        has_mask = any(item.name == "GAS_MASK" for item in self.inventory)
        if not has_mask:
            return "NO_MASK"

        if self.filter_remaining <= 0:
            return "FILTER_EMPTY"

        self.wearing_mask = True
        return "EQUIPPED"

    def update_gas(self, dt, gas_active):
        if self.wearing_mask:
            self.filter_remaining = max(0.0, self.filter_remaining - dt)
            if self.filter_remaining <= 0:
                self.wearing_mask = False
                return "FILTER_DEPLETED"

        if gas_active and not self.wearing_mask:
            self.suffocation_timer = max(0.0, self.suffocation_timer - dt)
            if self.suffocation_timer <= 0:
                self.dead_from_gas = True
                return "DEATH"
        else:
            self.suffocation_timer = min(SUFFOCATION_TIME_NO_MASK, self.suffocation_timer + dt * 1.5)

        return None

    def set_topleft(self, x, y):
        self.pos_x = float(x)
        self.pos_y = float(y)
        self.rect.x = round(self.pos_x)
        self.rect.y = round(self.pos_y)

    def set_center(self, cx, cy):
        self.rect.center = (round(cx), round(cy))
        self.pos_x = float(self.rect.x)
        self.pos_y = float(self.rect.y)

    def update(self, dt, obstacles, can_move=True, controls=None, touch_input=None):
        if self.locker_lockout_timer > 0:
            self.locker_lockout_timer = max(0.0, self.locker_lockout_timer - dt)

        # Recover from exhaustion once stamina reaches 25%
        if self.exhausted and self.stamina >= (self.max_stamina * 0.25):
            self.exhausted = False

        if not can_move:
            self.sprinting = False
            self.current_noise_radius = 0.0
            self._is_moving = False
            self.stamina = min(self.max_stamina, self.stamina + STAMINA_RECOVERY_PER_SEC * dt)
            return

        keys = pygame.key.get_pressed()
        dx, dy = 0.0, 0.0

        k_up = controls["move_up"] if controls else pygame.K_w
        k_down = controls["move_down"] if controls else pygame.K_s
        k_left = controls["move_left"] if controls else pygame.K_a
        k_right = controls["move_right"] if controls else pygame.K_d
        k_sprint = controls["sprint"] if controls else pygame.K_LSHIFT

        if keys[k_up] or keys[pygame.K_UP]:
            dy -= 1.0
        if keys[k_down] or keys[pygame.K_DOWN]:
            dy += 1.0
        if keys[k_left] or keys[pygame.K_LEFT]:
            dx -= 1.0
        if keys[k_right] or keys[pygame.K_RIGHT]:
            dx += 1.0

        if touch_input is not None and (touch_input.move_x != 0.0 or touch_input.move_y != 0.0):
            dx = touch_input.move_x
            dy = touch_input.move_y

        is_moving = (dx != 0.0 or dy != 0.0)
        wants_sprint = bool(
            keys[k_sprint]
            or (k_sprint == pygame.K_LSHIFT and keys[pygame.K_RSHIFT])
            or (touch_input is not None and touch_input.sprinting)
        )

        # Sprint and Stamina management
        if is_moving and wants_sprint and not self.exhausted and self.stamina > 0.0:
            self.sprinting = True
            self.stamina = max(0.0, self.stamina - STAMINA_DRAIN_PER_SEC * dt)
            if self.stamina <= 0.0:
                self.exhausted = True
                self.sprinting = False
        else:
            self.sprinting = False
            self.stamina = min(self.max_stamina, self.stamina + STAMINA_RECOVERY_PER_SEC * dt)

        # Speed and Noise calculation with sub-pixel accumulation
        self._is_moving = is_moving
        if is_moving:
            self.dir_x = dx
            self.dir_y = dy
            mult = SPRINT_MULTIPLIER if self.sprinting else 1.0
            self.current_noise_radius = SPRINT_NOISE_RADIUS if self.sprinting else WALK_NOISE_RADIUS
            current_speed = PLAYER_WALK_SPEED * mult

            if dx != 0.0 and dy != 0.0:
                dx *= 0.70710678
                dy *= 0.70710678

            # X-axis movement & collision
            self.pos_x += dx * current_speed * dt
            self.rect.x = round(self.pos_x)
            for obs in obstacles:
                if self.rect.colliderect(obs):
                    if dx > 0:
                        self.rect.right = obs.left
                    elif dx < 0:
                        self.rect.left = obs.right
                    self.pos_x = float(self.rect.x)

            # Y-axis movement & collision
            self.pos_y += dy * current_speed * dt
            self.rect.y = round(self.pos_y)
            for obs in obstacles:
                if self.rect.colliderect(obs):
                    if dy > 0:
                        self.rect.bottom = obs.top
                    elif dy < 0:
                        self.rect.top = obs.bottom
                    self.pos_y = float(self.rect.y)
        else:
            self.current_noise_radius = 0.0

    def draw(self, surface, camera_offset, aim_pos=None):
        if self.hidden:
            self.flashlight_tip_screen = None
            self.flashlight_tip_world = None
            return
        r = self.rect.move(camera_offset)

        # Switch to flashlight sprites whenever the flashlight is in the hotbar/inventory
        has_flashlight = any(it.name == "FLASHLIGHT" for it in self.inventory)

        if not self._is_moving:
            anim_state = "idle"
            frame_idx = 0
        elif self.sprinting:
            anim_state = "run"
            frame_idx = (pygame.time.get_ticks() // 110) % 4
        else:
            anim_state = "walk"
            frame_idx = (pygame.time.get_ticks() // 160) % 4

        # Orient sprite toward mouse when aiming, otherwise movement dir
        if aim_pos is not None:
            look_dx = aim_pos[0] - r.centerx
            look_dy = aim_pos[1] - r.centery
            if look_dx == 0.0 and look_dy == 0.0:
                look_dx, look_dy = self.dir_x, self.dir_y
        else:
            look_dx, look_dy = self.dir_x, self.dir_y

        if abs(look_dx) > abs(look_dy):
            direction = "side"
            flip_x = look_dx < 0
        elif look_dy < 0:
            direction = "back"
            flip_x = False
        else:
            direction = "front"
            flip_x = False

        # Prefer dedicated flashlight-held player sprite when the flashlight is in the hotbar
        use_dedicated_fl = False
        base_sprite_name = f"idle_{direction}.png" if anim_state == "idle" else f"{anim_state}_{direction}_{frame_idx}.png"
        if has_flashlight:
            fl_dedicated = SpriteManager.get_character_sprite("player", f"flashlight_{base_sprite_name}")
            if fl_dedicated is not None:
                use_dedicated_fl = True

        cache_key = (anim_state, direction, flip_x, frame_idx, use_dedicated_fl)
        scaled_surf = self._scaled_anim_cache.get(cache_key)
        if scaled_surf is None:
            sprite_name = f"flashlight_{base_sprite_name}" if use_dedicated_fl else base_sprite_name
            raw_surf = SpriteManager.get_character_sprite("player", sprite_name)
            if raw_surf is None and anim_state == "run":
                fallback_name = f"walk_{direction}_{frame_idx}.png"
                raw_surf = SpriteManager.get_character_sprite("player", f"flashlight_{fallback_name}" if use_dedicated_fl else fallback_name)
            if raw_surf is not None:
                target_h = int(TILE_SIZE * 1.85)
                aspect = raw_surf.get_width() / max(1, raw_surf.get_height())
                target_w = max(1, int(target_h * aspect))
                scaled_surf = pygame.transform.smoothscale(raw_surf, (target_w, target_h))
                if flip_x:
                    scaled_surf = pygame.transform.flip(scaled_surf, True, False)
                self._scaled_anim_cache[cache_key] = scaled_surf

        if scaled_surf is not None:
            draw_rect = scaled_surf.get_rect(midbottom=(r.centerx, r.bottom + 4))

            # Compute flashlight lens tip (screen & world coordinates) from the dedicated sprite
            self.flashlight_tip_screen = None
            self.flashlight_tip_world = None
            if has_flashlight and use_dedicated_fl:
                lens_dir = self.FLASHLIGHT_LENS_ANCHORS[direction]
                lens_state = lens_dir.get(anim_state, lens_dir["idle"])
                lx, ly = lens_state[frame_idx % len(lens_state)]
                if flip_x:
                    lx = 1.0 - lx
                tip_sx = draw_rect.left + int(draw_rect.width * lx)
                tip_sy = draw_rect.top + int(draw_rect.height * ly)
                self.flashlight_tip_screen = (tip_sx, tip_sy)
                self.flashlight_tip_world = (tip_sx - camera_offset[0], tip_sy - camera_offset[1])

            surface.blit(scaled_surf, draw_rect)

            if self.wearing_mask:
                m_key = (direction, flip_x)
                mask_surf = self._mask_cache.get(m_key)
                if mask_surf is None:
                    raw_mask = SpriteManager.get_character_sprite("player", f"mask_{direction}.png")
                    if raw_mask is not None:
                        target_h = int(TILE_SIZE * 1.85)
                        if direction == "side":
                            h_ratio = 0.21
                        elif direction == "back":
                            h_ratio = 0.20
                        else:
                            h_ratio = 0.18
                        mask_h = max(8, int(target_h * h_ratio))
                        m_aspect = raw_mask.get_width() / max(1, raw_mask.get_height())
                        mask_w = max(1, int(mask_h * m_aspect))
                        mask_surf = pygame.transform.smoothscale(raw_mask, (mask_w, mask_h))
                        if flip_x:
                            mask_surf = pygame.transform.flip(mask_surf, True, False)
                        self._mask_cache[m_key] = mask_surf
                if mask_surf is not None:
                    if use_dedicated_fl:
                        hx_tbl = self.HEAD_X_FL[direction]
                        hx_list = hx_tbl.get(anim_state, hx_tbl["idle"])
                        hx = hx_list[frame_idx % len(hx_list)]
                        if flip_x:
                            hx = 1.0 - hx
                        head_cx = draw_rect.left + int(draw_rect.width * hx)
                        if direction == "back":
                            off_x = 0
                            y_ratio = 0.175
                        elif direction == "side":
                            off_x = -4 if flip_x else 4
                            y_ratio = 0.205
                        else:
                            off_x = 0
                            y_ratio = 0.215
                    else:
                        head_cx = draw_rect.centerx
                        if direction == "back":
                            off_x = 0
                            y_ratio = 0.16
                        elif direction == "side":
                            off_x = -5 if flip_x else 5
                            y_ratio = 0.21
                        else:
                            off_x = 0
                            y_ratio = 0.215
                    m_rect = mask_surf.get_rect(
                        center=(head_cx + off_x, draw_rect.top + int(draw_rect.height * y_ratio))
                    )
                    surface.blit(mask_surf, m_rect)
            return

        pygame.draw.rect(surface, self.color, r, border_radius=4)
        pygame.draw.rect(surface, (255, 255, 255), r, width=1, border_radius=4)
