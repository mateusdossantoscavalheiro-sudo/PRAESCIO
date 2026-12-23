import math
import pygame
from config import (
    SCREEN_WIDTH, SCREEN_HEIGHT, TILE_SIZE, DARKNESS_OPACITY,
    MIN_VISION_RADIUS, FLASHLIGHT_RANGE, FLASHLIGHT_CONE_ANGLE,
)


class LightingSystem:
    def __init__(self):
        self._half_cone_rad = math.radians(FLASHLIGHT_CONE_ANGLE / 2.0)
        self._cone_steps = 20
        self.darkness_mask = None
        self._screen_rect = None
        self._power_fog_surf = self._build_radial_glow(340, inner_r=145, max_alpha=255, color=(32, 36, 44))
        self._dark_glow_surf = self._build_radial_glow(MIN_VISION_RADIUS + 28, inner_r=max(10, MIN_VISION_RADIUS - 32), max_alpha=255, color=(0, 0, 0))
        self.update_resolution(SCREEN_WIDTH, SCREEN_HEIGHT)

    @staticmethod
    def _build_radial_glow(outer_r, inner_r=0, max_alpha=255, color=(0, 0, 0)):
        """Pre-render a smooth radial alpha cutout (0 at center -> max_alpha at outer_r)."""
        size = int(outer_r * 2)
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        r_col, g_col, b_col = color
        surf.fill((r_col, g_col, b_col, max_alpha))
        cx = outer_r
        cy = outer_r
        span = max(1.0, float(outer_r - inner_r))
        # Draw concentric rings from outside in with smoothstep alpha for zero banding
        for r in range(int(outer_r), -1, -2):
            if r <= inner_r:
                alpha = 0
            else:
                t = (r - inner_r) / span
                t = max(0.0, min(1.0, t))
                smooth = t * t * (3.0 - 2.0 * t)
                alpha = int(max_alpha * smooth)
            pygame.draw.circle(surf, (r_col, g_col, b_col, alpha), (cx, cy), r)
        return surf

    def update_resolution(self, width, height):
        self.darkness_mask = pygame.Surface((width, height), pygame.SRCALPHA)
        if pygame.display.get_surface() is not None:
            self.darkness_mask = self.darkness_mask.convert_alpha()
        self._screen_rect = pygame.Rect(0, 0, width, height)

    def render_darkness_and_flashlight(self, target_surface, player_screen_pos, mouse_pos, flashlight_on, power_on):
        """Render smooth atmospheric fog (power on) or pitch-black darkness + flashlight cone (power off)."""
        sw, sh = target_surface.get_size()
        if self._screen_rect.width != sw or self._screen_rect.height != sh:
            self.update_resolution(sw, sh)

        mask = self.darkness_mask
        px, py = int(player_screen_pos[0]), int(player_screen_pos[1])

        if power_on:
            # Atmospheric slate-grey mist: 100% opaque at distance, hides monsters, items & room masks
            mask.fill((32, 36, 44, 255))
            r_half = self._power_fog_surf.get_width() // 2
            mask.blit(self._power_fog_surf, (px - r_half, py - r_half), special_flags=pygame.BLEND_RGBA_MIN)
            target_surface.blit(mask, (0, 0))
            return

        # Power OFF: 100% pitch black outside player's small feathered vision & flashlight cone
        mask.fill((0, 0, 0, 255))

        # Smooth feathered close-range vision around the player
        r_half = self._dark_glow_surf.get_width() // 2
        mask.blit(self._dark_glow_surf, (px - r_half, py - r_half), special_flags=pygame.BLEND_RGBA_MIN)

        # Flashlight cone
        if flashlight_on:
            mx, my = mouse_pos
            base_angle = math.atan2(my - py, mx - px)
            half = self._half_cone_rad
            steps = self._cone_steps
            angle_step = (2.0 * half) / steps
            angle = base_angle - half

            cos = math.cos
            sin = math.sin
            reach = FLASHLIGHT_RANGE

            # Soft outer penumbra
            outer_pts = [(px, py)]
            a = base_angle - half * 1.18
            a_step = (2.0 * half * 1.18) / steps
            for _ in range(steps + 1):
                outer_pts.append((px + cos(a) * (reach * 1.08), py + sin(a) * (reach * 1.08)))
                a += a_step
            pygame.draw.polygon(mask, (0, 0, 0, 120), outer_pts)

            # Clear inner beam
            cone_points = [(px, py)]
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
