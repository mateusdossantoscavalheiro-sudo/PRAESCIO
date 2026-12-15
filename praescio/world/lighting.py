import math
import pygame
from config import (
    SCREEN_WIDTH, SCREEN_HEIGHT, TILE_SIZE, DARKNESS_OPACITY,
    MIN_VISION_RADIUS, FLASHLIGHT_RANGE, FLASHLIGHT_CONE_ANGLE,
)


class LightingSystem:
    def __init__(self):
        self._half_cone_rad = math.radians(FLASHLIGHT_CONE_ANGLE / 2.0)
        self._cone_steps = 16
        self.darkness_mask = None
        self._screen_rect = None
        self.update_resolution(SCREEN_WIDTH, SCREEN_HEIGHT)

    def update_resolution(self, width, height):
        self.darkness_mask = pygame.Surface((width, height), pygame.SRCALPHA)
        if pygame.display.get_surface() is not None:
            self.darkness_mask = self.darkness_mask.convert_alpha()
        self._screen_rect = pygame.Rect(0, 0, width, height)

    def render_darkness_and_flashlight(self, target_surface, player_screen_pos, mouse_pos, flashlight_on, power_on):
        """Render the darkness fog and the player's flashlight cone."""
        if power_on:
            return

        sw, sh = target_surface.get_size()
        if self._screen_rect.width != sw or self._screen_rect.height != sh:
            self.update_resolution(sw, sh)

        mask = self.darkness_mask
        mask.fill((0, 0, 0, DARKNESS_OPACITY))
        px, py = player_screen_pos

        # Circular close-range vision around the player
        pygame.draw.circle(mask, (0, 0, 0, 0), (px, py), MIN_VISION_RADIUS)

        # Flashlight cone
        if flashlight_on:
            mx, my = mouse_pos
            base_angle = math.atan2(my - py, mx - px)
            half = self._half_cone_rad
            steps = self._cone_steps
            angle_step = (2.0 * half) / steps
            angle = base_angle - half

            cone_points = [(px, py)]
            cos = math.cos
            sin = math.sin
            reach = FLASHLIGHT_RANGE
            for _ in range(steps + 1):
                cone_points.append((px + cos(angle) * reach, py + sin(angle) * reach))
                angle += angle_step

            pygame.draw.polygon(mask, (0, 0, 0, 0), cone_points)

        target_surface.blit(mask, (0, 0))

    def apply_room_masking(self, target_surface, rooms, current_room, camera_offset):
        """Per-room occlusion with frustum culling:
        - Inside a room: black mask outside the room's bounding box.
        - In a hallway: mask only the interiors of visible rooms.
        """
        cam_x, cam_y = camera_offset
        sw, sh = target_surface.get_size()
        if self._screen_rect.width != sw or self._screen_rect.height != sh:
            self.update_resolution(sw, sh)

        if current_room is not None:
            min_bx = min(b[0] for b in current_room.bounds) * TILE_SIZE + cam_x
            min_by = min(b[1] for b in current_room.bounds) * TILE_SIZE + cam_y
            max_bx = max(b[0] + b[2] for b in current_room.bounds) * TILE_SIZE + cam_x
            max_by = max(b[1] + b[3] for b in current_room.bounds) * TILE_SIZE + cam_y

            top_h = max(0, min_by)
            if top_h > 0:
                pygame.draw.rect(target_surface, (0, 0, 0), (0, 0, sw, top_h))
            if max_by < sh:
                pygame.draw.rect(target_surface, (0, 0, 0), (0, max(0, max_by), sw, sh - max(0, max_by)))

            band_y = max(0, min_by)
            band_h = max(0, min(sh, max_by) - band_y)
            if band_h > 0:
                if min_bx > 0:
                    pygame.draw.rect(target_surface, (0, 0, 0), (0, band_y, min_bx, band_h))
                if max_bx < sw:
                    pygame.draw.rect(target_surface, (0, 0, 0), (max_bx, band_y, sw - max_bx, band_h))
        else:
            screen_rect = self._screen_rect
            for room in rooms:
                for inner_r in room.inner_rects:
                    screen_r = inner_r.move(cam_x, cam_y)
                    if screen_rect.colliderect(screen_r):
                        pygame.draw.rect(target_surface, (0, 0, 0), screen_r)
