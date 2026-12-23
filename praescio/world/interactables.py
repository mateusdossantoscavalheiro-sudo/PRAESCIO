import math
import random
import pygame
from config import (
    TILE_SIZE, COLOR_GENERATOR, COLOR_GENERATOR_ON,
    COLOR_DOOR, COLOR_DOOR_OPEN, COLOR_DOOR_LOCKED,
    DOOR_FORCE_DECAY_PER_SEC, DOOR_FORCE_CLICK_GAIN,
    COLOR_LOCKER, COLOR_LOCKER_OCCUPIED, LOCKER_SAFE_TIME,
    COLOR_VENT, COLOR_VENT_BROKEN, COLOR_CAMERA, COLOR_BROKEN_CAMERA, COLOR_TERMINAL,
)
from world.sprites import SpriteManager

# Maps English wall directions to existing PNG asset suffixes on disk
_WALL_DIR_SPRITE = {
    "up": "cima",
    "down": "baixo",
    "left": "esquerda",
    "right": "direita",
}


class InteractableObject:
    def __init__(self, x, y, width_tiles, height_tiles, name, color, collectible=False):
        self.name = name
        self.color = color
        self.collectible = collectible
        self.rect = pygame.Rect(
            x, y,
            round(width_tiles * TILE_SIZE),
            round(height_tiles * TILE_SIZE),
        )

    def is_near(self, center_point, max_dist):
        dx = self.rect.centerx - center_point[0]
        dy = self.rect.centery - center_point[1]
        return math.hypot(dx, dy) <= max_dist

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        if self.collectible:
            item_surf = SpriteManager.get_item_sprite(self.name, max(render_rect.width, 28))
            if item_surf is not None:
                pos_x = render_rect.centerx - item_surf.get_width() // 2
                pos_y = render_rect.centery - item_surf.get_height() // 2
                surface.blit(item_surf, (pos_x, pos_y))
                return
            pygame.draw.rect(surface, self.color, render_rect)
            pygame.draw.rect(surface, (255, 255, 255), render_rect, width=2, border_radius=4)
        else:
            pygame.draw.rect(surface, self.color, render_rect)
            pygame.draw.rect(surface, (255, 255, 255), render_rect, width=2)


class Generator(InteractableObject):
    def __init__(self, x, y):
        super().__init__(x, y, 2, 1, "GENERATOR", COLOR_GENERATOR, collectible=False)
        self.is_on = False
        self.running_time = 0.0
        self.charge_duration = 50.0

    def turn_on(self):
        self.is_on = True
        self.color = COLOR_GENERATOR_ON
        self.running_time = 0.0
        self.charge_duration = random.uniform(40.0, 60.0)

    def turn_off(self):
        self.is_on = False
        self.color = COLOR_GENERATOR
        self.running_time = 0.0

    def update(self, dt):
        if self.is_on:
            self.running_time += dt
            if self.running_time >= self.charge_duration:
                self.turn_off()
                return "TRIPPED"
        return None

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        filename = "gerador_ligado.png" if self.is_on else "gerador_desligado.png"
        surf = SpriteManager.get_structure_sprite(filename)
        if surf is not None:
            px = render_rect.centerx - surf.get_width() // 2
            py = render_rect.bottom - surf.get_height()
            surface.blit(surf, (px, py))
            return
        super().draw(surface, camera_offset)


class Door(InteractableObject):
    _rot_cache = {}

    def __init__(self, x, y, orientation="horizontal"):
        super().__init__(x, y, 1, 1, "DOOR", COLOR_DOOR, collectible=False)
        self.open = False
        self.locked = False
        self.force_progress = 0.0
        self.orientation = orientation

    def toggle(self, blocking_rects=None):
        if self.locked:
            return "LOCKED"
        if self.open and blocking_rects:
            for r in blocking_rects:
                if self.rect.colliderect(r):
                    return "BLOCKED"
        self.open = not self.open
        self.color = COLOR_DOOR_OPEN if self.open else COLOR_DOOR
        return "OPENED" if self.open else "CLOSED"

    def lock(self):
        if not self.open:
            self.locked = True
            self.color = COLOR_DOOR_LOCKED
            self.force_progress = 0.0
            return True
        return False

    def apply_force_effort(self):
        self.force_progress += DOOR_FORCE_CLICK_GAIN
        if self.force_progress >= 100.0:
            self.locked = False
            self.open = True
            self.color = COLOR_DOOR_OPEN
            self.force_progress = 0.0
            return "FORCED"
        return "PROGRESS"

    def update(self, dt):
        if self.locked and self.force_progress > 0:
            self.force_progress = max(0.0, self.force_progress - DOOR_FORCE_DECAY_PER_SEC * dt)

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        if self.open:
            filename = "porta_aberta.png"
        elif self.locked:
            filename = "porta_trancada.png"
        else:
            filename = "porta_fechada.png"

        surf = SpriteManager.get_structure_sprite(filename)
        if surf is not None:
            if self.orientation == "vertical":
                rot_key = (filename, "V")
                surf_v = Door._rot_cache.get(rot_key)
                if surf_v is None:
                    surf_v = pygame.transform.rotate(surf, 90)
                    Door._rot_cache[rot_key] = surf_v
                surf = surf_v
            surface.blit(surf, (render_rect.centerx - surf.get_width() // 2, render_rect.centery - surf.get_height() // 2))
            return

        if self.open:
            jamb = pygame.Rect(render_rect.x, render_rect.y, 8, render_rect.height)
            pygame.draw.rect(surface, self.color, jamb)
            pygame.draw.rect(surface, (150, 150, 150), jamb, width=1)
        else:
            pygame.draw.rect(surface, self.color, render_rect)
            border_color = (255, 200, 50) if self.locked else (220, 220, 220)
            pygame.draw.rect(surface, border_color, render_rect, width=2)


class Locker(InteractableObject):
    def __init__(self, x, y, exit_pos=None):
        super().__init__(x, y, 1, 2, "LOCKER", COLOR_LOCKER, collectible=False)
        self.occupied = False
        self.hidden_time = 0.0
        self.total_uses = 0
        self.exit_pos = exit_pos
        self._player_entry_pos = None
        self.variant = random.choice((1, 2))
        self.open = False
        self.close_timer = 0.0

    def open_temporarily(self, duration=0.45):
        self.open = True
        self.close_timer = max(self.close_timer, duration)

    def update_animation(self, dt):
        if self.close_timer > 0.0:
            self.close_timer -= dt
            if self.close_timer <= 0.0:
                self.close_timer = 0.0
                self.open = False

    def enter(self, player):
        self.occupied = True
        self.hidden_time = 0.0
        self.total_uses += 1
        self.color = COLOR_LOCKER_OCCUPIED
        self.open_temporarily(0.45)
        self._player_entry_pos = player.rect.center
        player.hidden = True
        if hasattr(player, "set_center"):
            player.set_center(*self.rect.center)
        else:
            player.rect.center = self.rect.center

    def exit(self, player):
        self.occupied = False
        self.hidden_time = 0.0
        self.color = COLOR_LOCKER
        self.open_temporarily(0.55)
        player.hidden = False
        dest = self._player_entry_pos or self.exit_pos or self.rect.center
        if hasattr(player, "set_center"):
            player.set_center(dest[0], dest[1])
        else:
            player.rect.center = (round(dest[0]), round(dest[1]))

    def update(self, dt):
        if self.occupied:
            self.hidden_time += dt
            if self.hidden_time >= LOCKER_SAFE_TIME:
                return "START_PANIC"
        return None

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        state = "aberto" if self.open else "fechado"
        surf = SpriteManager.get_structure_sprite(f"armario_{self.variant}_{state}.png")
        if surf is not None:
            # Keep locker body anchored on the same X when the door swings right
            px = render_rect.x + (render_rect.width - 37) // 2
            py = render_rect.bottom - surf.get_height()
            surface.blit(surf, (px, py))
            return
        super().draw(surface, camera_offset)


class VentilationDuct(InteractableObject):
    def __init__(self, x, y, identifier):
        super().__init__(x, y, 1, 1, f"VENT {identifier}", COLOR_VENT, collectible=False)
        self.identifier = identifier
        self.next_vent = None
        self.broken = False
        self.monster_inside = False
        self.variant = random.choice(("novo", "gasto"))
        self.open = False
        self.close_timer = 0.0

    def open_temporarily(self, duration=0.95):
        self.open = True
        self.close_timer = max(self.close_timer, duration)

    def update(self, dt):
        if self.close_timer > 0.0:
            self.close_timer -= dt
            if self.close_timer <= 0.0:
                self.close_timer = 0.0
                self.open = False
                return "CLOSED"
        return None

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        state = "aberto" if self.open else "fechado"
        surf = SpriteManager.get_structure_sprite(f"duto_{self.variant}_{state}.png")
        if surf is not None:
            px = render_rect.centerx - surf.get_width() // 2
            py = render_rect.bottom - surf.get_height()
            surface.blit(surf, (px, py))
            if self.broken:
                pygame.draw.rect(surface, (235, 70, 70), render_rect, width=2, border_radius=4)
            return
        super().draw(surface, camera_offset)

    def break_vent(self):
        self.broken = True
        self.color = COLOR_VENT_BROKEN

    def repair(self):
        self.broken = False
        self.color = COLOR_VENT

    def transport_to(self, dest_vent, player):
        if dest_vent.broken:
            return "DEST_BROKEN"
        if dest_vent.monster_inside:
            return "DANGER"

        if hasattr(player, "set_center"):
            player.set_center(*dest_vent.rect.center)
        else:
            player.rect.center = dest_vent.rect.center
        return "SUCCESS"


class SurveillanceCamera(InteractableObject):
    def __init__(self, x, y, identifier, wall_dir="up"):
        super().__init__(x, y, 1, 1, f"CAM {identifier}", COLOR_CAMERA, collectible=False)
        self.identifier = identifier
        self.wall_dir = wall_dir
        self.broken = False

    def break_camera(self):
        self.broken = True
        self.color = COLOR_BROKEN_CAMERA

    def repair(self):
        self.broken = False
        self.color = COLOR_CAMERA

    _LED_OFFSETS = {
        "up": (2, 14),
        "down": (4, -10),
        "left": (16, 4),
        "right": (-16, 4),
    }

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        state = "off" if self.broken else "on"
        sprite_dir = _WALL_DIR_SPRITE.get(self.wall_dir, "cima")
        surf = SpriteManager.get_structure_sprite(f"cam_{sprite_dir}_{state}.png")
        if surf is not None:
            surface.blit(surf, (render_rect.centerx - surf.get_width() // 2, render_rect.centery - surf.get_height() // 2))
            if not self.broken:
                ox, oy = self._LED_OFFSETS.get(self.wall_dir, (0, 0))
                lx, ly = render_rect.centerx + ox, render_rect.centery + oy
                pulse = 0.72 + 0.28 * math.sin(pygame.time.get_ticks() * 0.006)
                halo = pygame.Surface((18, 18), pygame.SRCALPHA)
                pygame.draw.circle(halo, (40, 255, 110, int(95 * pulse)), (9, 9), 8)
                pygame.draw.circle(halo, (130, 255, 175, int(190 * pulse)), (9, 9), 4)
                surface.blit(halo, (lx - 9, ly - 9))
                pygame.draw.circle(surface, (215, 255, 225), (lx, ly), 2)
            return
        super().draw(surface, camera_offset)


class SecurityTerminal(InteractableObject):
    """Fixed PC in the security office for accessing CCTV without holding the tablet."""

    def __init__(self, x, y):
        super().__init__(x, y, 2, 1, "SECURITY TERMINAL", COLOR_TERMINAL, collectible=False)

    def draw(self, surface, camera_offset):
        render_rect = self.rect.move(camera_offset)
        surf = SpriteManager.get_structure_sprite("terminal_seguranca.png")
        if surf is not None:
            px = render_rect.centerx - surf.get_width() // 2
            py = render_rect.bottom - surf.get_height()
            surface.blit(surf, (px, py))
            return
        super().draw(surface, camera_offset)
