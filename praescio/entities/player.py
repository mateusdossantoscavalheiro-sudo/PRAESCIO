import pygame
from config import (
    TILE_SIZE, COLOR_PLAYER, PLAYER_WALK_SPEED,
    SPRINT_MULTIPLIER, MAX_STAMINA,
    STAMINA_DRAIN_PER_SEC, STAMINA_RECOVERY_PER_SEC,
    WALK_NOISE_RADIUS, SPRINT_NOISE_RADIUS,
    MAX_INVENTORY_SLOTS, MASK_FILTER_DURATION,
    SUFFOCATION_TIME_NO_MASK,
)


class Player:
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

    def update(self, dt, obstacles, can_move=True, controls=None):
        if self.locker_lockout_timer > 0:
            self.locker_lockout_timer = max(0.0, self.locker_lockout_timer - dt)

        # Recover from exhaustion once stamina reaches 25%
        if self.exhausted and self.stamina >= (self.max_stamina * 0.25):
            self.exhausted = False

        if not can_move:
            self.sprinting = False
            self.current_noise_radius = 0.0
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

        is_moving = (dx != 0.0 or dy != 0.0)
        wants_sprint = bool(keys[k_sprint] or (k_sprint == pygame.K_LSHIFT and keys[pygame.K_RSHIFT]))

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
        if is_moving:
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

    def draw(self, surface, camera_offset):
        if self.hidden:
            return
        r = self.rect.move(camera_offset)
        pygame.draw.rect(surface, self.color, r, border_radius=4)
        pygame.draw.rect(surface, (255, 255, 255), r, width=1, border_radius=4)
