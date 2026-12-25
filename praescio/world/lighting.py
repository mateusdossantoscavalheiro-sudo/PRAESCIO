import math
import pygame
from config import (
    SCREEN_WIDTH, SCREEN_HEIGHT, TILE_SIZE, DARKNESS_OPACITY,
    MIN_VISION_RADIUS, FLASHLIGHT_RANGE, FLASHLIGHT_CONE_ANGLE,
)


class LightingSystem:
    def __init__(self):
        self._half_cone_rad = math.radians(FLASHLIGHT_CONE_ANGLE / 2.0)
        self._cone_steps = 28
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

    @staticmethod
    def _raycast_wall_dist(ox, oy, cos_a, sin_a, max_dist, game_map, closed_doors_set, wall_penetration=6.0):
        """Fast exact DDA grid raycast: jumps tile-to-tile with zero stair-stepping."""
        grid = game_map.grid
        w_t = game_map.width_tiles
        h_t = game_map.height_tiles
        ts = float(TILE_SIZE)

        tx = int(ox // ts)
        ty = int(oy // ts)

        if cos_a > 1e-6:
            step_x = 1
            t_delta_x = ts / cos_a
            t_max_x = ((tx + 1) * ts - ox) / cos_a
        elif cos_a < -1e-6:
            step_x = -1
            t_delta_x = -ts / cos_a
            t_max_x = (tx * ts - ox) / cos_a
        else:
            step_x = 0
            t_delta_x = 1e9
            t_max_x = 1e9

        if sin_a > 1e-6:
            step_y = 1
            t_delta_y = ts / sin_a
            t_max_y = ((ty + 1) * ts - oy) / sin_a
        elif sin_a < -1e-6:
            step_y = -1
            t_delta_y = -ts / sin_a
            t_max_y = (ty * ts - oy) / sin_a
        else:
            step_y = 0
            t_delta_y = 1e9
            t_max_y = 1e9

        dist = 0.0
        while dist < max_dist:
            if t_max_x < t_max_y:
                dist = t_max_x
                t_max_x += t_delta_x
                tx += step_x
            else:
                dist = t_max_y
                t_max_y += t_delta_y
                ty += step_y

            if dist >= max_dist:
                return max_dist
            if tx < 0 or tx >= w_t or ty < 0 or ty >= h_t:
                return dist
            if grid[ty][tx] == 1 or (tx, ty) in closed_doors_set:
                return min(max_dist, dist + wall_penetration)
        return max_dist

    def render_darkness_and_flashlight(
        self, target_surface, player_screen_pos, mouse_pos, flashlight_on, power_on,
        beam_origin=None, game_map=None, camera_offset=None,
    ):
        """Render smooth atmospheric fog (power on) or pitch-black darkness + wall-occluded flashlight cone (power off)."""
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

        # Flashlight cone (wall-occluded when game_map & camera_offset are provided)
        if flashlight_on:
            bx, by = (int(beam_origin[0]), int(beam_origin[1])) if beam_origin is not None else (px, py)
            mx, my = mouse_pos
            base_angle = math.atan2(my - by, mx - bx)
            half = self._half_cone_rad
            steps = self._cone_steps
            angle_step = (2.0 * half) / steps

            cos = math.cos
            sin = math.sin
            reach = FLASHLIGHT_RANGE

            use_raycast = game_map is not None and camera_offset is not None
            if use_raycast:
                closed_doors_set = {
                    (d.rect.centerx // TILE_SIZE, d.rect.centery // TILE_SIZE)
                    for d in game_map.doors if not d.open
                }
                # Raycast from player center -> lens tip so a tip slightly inside a wall doesn't leak through
                ox_w = px - camera_offset[0]
                oy_w = py - camera_offset[1]
                tip_wx = bx - camera_offset[0]
                tip_wy = by - camera_offset[1]
                tdx = tip_wx - ox_w
                tdy = tip_wy - oy_w
                tdist = math.hypot(tdx, tdy)
                if tdist > 1.0:
                    allowed = self._raycast_wall_dist(
                        ox_w, oy_w, tdx / tdist, tdy / tdist, tdist,
                        game_map, closed_doors_set, wall_penetration=0.0,
                    )
                    if allowed < tdist:
                        bx = int(px + (tdx / tdist) * max(0.0, allowed - 2.0))
                        by = int(py + (tdy / tdist) * max(0.0, allowed - 2.0))
                bx_w = bx - camera_offset[0]
                by_w = by - camera_offset[1]

            # Cast rays once across the inner cone and reuse hits for both penumbra & core beam
            inner_pts = [(bx, by)]
            outer_pts = [(bx, by)]
            outer_reach = reach * 1.08
            angle = base_angle - half
            # Slightly wider outer fan using the same ray count for soft edges
            a_out = base_angle - half * 1.14
            a_out_step = (2.0 * half * 1.14) / steps
            for _ in range(steps + 1):
                ca, sa = cos(angle), sin(angle)
                d = (
                    self._raycast_wall_dist(bx_w, by_w, ca, sa, outer_reach, game_map, closed_doors_set)
                    if use_raycast else outer_reach
                )
                d_inner = min(d, reach)
                inner_pts.append((bx + ca * d_inner, by + sa * d_inner))
                ca_o, sa_o = cos(a_out), sin(a_out)
                outer_pts.append((bx + ca_o * d, by + sa_o * d))
                angle += angle_step
                a_out += a_out_step
            pygame.draw.polygon(mask, (0, 0, 0, 115), outer_pts)
            pygame.draw.polygon(mask, (0, 0, 0, 0), inner_pts)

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
