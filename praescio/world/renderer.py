import pygame
from config import COLOR_BACKGROUND


class WorldRenderer:
    """Manages zoomed pixel-art world surface, camera centering, and layered lighting/HUD draw order."""

    def __init__(self):
        self._world_surface = None

    @staticmethod
    def get_world_zoom(logical_h):
        return max(1.18, min(1.85, logical_h / 520.0))

    def get_world_surface(self, logical_w, logical_h):
        z = self.get_world_zoom(logical_h)
        vw = max(320, round(logical_w / z))
        vh = max(240, round(logical_h / z))
        if self._world_surface is None or self._world_surface.get_size() != (vw, vh):
            self._world_surface = pygame.Surface((vw, vh)).convert()
        return self._world_surface, z

    def render_paused_world(
        self, screen, logical_w, logical_h, game_map, entity, player,
        lighting, camera_x, camera_y, paused_mouse_pos, cameras_active, power_on
    ):
        world_surf, world_zoom = self.get_world_surface(logical_w, logical_h)
        camera_offset = (-round(camera_x), -round(camera_y))
        player_room = game_map.get_current_room(player.rect.center)
        player_screen_pos = (player.rect.centerx + camera_offset[0], player.rect.centery + camera_offset[1])
        paused_world_mouse = (paused_mouse_pos[0] / world_zoom, paused_mouse_pos[1] / world_zoom)

        active_item = player.selected_item()
        flashlight_active = (
            player.flashlight_on
            and active_item is not None
            and active_item.name == "FLASHLIGHT"
            and not player.hidden
        )

        world_surf.fill(COLOR_BACKGROUND)
        game_map.draw(world_surf, camera_offset, player_room)
        entity.draw(world_surf, camera_offset, player_room, game_map)
        player.draw(world_surf, camera_offset, aim_pos=paused_world_mouse)
        lighting.apply_room_masking(world_surf, game_map.rooms, player_room, camera_offset)
        if not cameras_active:
            lighting.render_darkness_and_flashlight(
                world_surf, player_screen_pos, paused_world_mouse, flashlight_active, power_on,
                beam_origin=player.flashlight_tip_screen,
                game_map=game_map, camera_offset=camera_offset,
            )
        pygame.transform.scale(world_surf, (logical_w, logical_h), screen)

    def render_playing_world(
        self, screen, logical_w, logical_h, game_map, night_manager, entity, player,
        lighting, sound_system, ui, camera_offset, visible_room, player_screen_pos,
        mouse_pos, flashlight_active, power_on, cameras_active, debug_panel_mode,
        show_prompts, ctrls, vent_transport_cooldown
    ):
        world_surf, world_zoom = self.get_world_surface(logical_w, logical_h)
        view_w, view_h = world_surf.get_size()

        world_surf.fill(COLOR_BACKGROUND)
        game_map.draw(world_surf, camera_offset, visible_room)

        vis_rect = pygame.Rect(-camera_offset[0] - 64, -camera_offset[1] - 64, view_w + 128, view_h + 128)

        if night_manager.incinerator:
            inc_room = night_manager.incinerator.room_ref
            if inc_room == visible_room and vis_rect.colliderect(night_manager.incinerator.rect):
                night_manager.incinerator.draw(world_surf, camera_offset)

        for task_obj in night_manager.physical_tasks:
            if (
                (not task_obj.completed or task_obj.task_type in ("DOCUMENT", "VALVE", "PANEL"))
                and task_obj.room_ref == visible_room
                and vis_rect.colliderect(task_obj.rect)
            ):
                task_obj.draw(world_surf, camera_offset, ui.font_slot)

        if debug_panel_mode == "MONSTER_AI":
            sound_system.draw_world_waves(world_surf, camera_offset)
        world_mouse_pos = (mouse_pos[0] / world_zoom, mouse_pos[1] / world_zoom)
        entity.draw(world_surf, camera_offset, visible_room, game_map)
        player.draw(world_surf, camera_offset, aim_pos=world_mouse_pos)

        lighting.apply_room_masking(world_surf, game_map.rooms, visible_room, camera_offset)
        if not cameras_active:
            lighting.render_darkness_and_flashlight(
                world_surf, player_screen_pos, world_mouse_pos, flashlight_active, power_on,
                beam_origin=player.flashlight_tip_screen,
                game_map=game_map, camera_offset=camera_offset,
            )
        pygame.transform.scale(world_surf, (logical_w, logical_h), screen)

        if show_prompts:
            ui.draw_proximity_indicators(
                screen, camera_offset, game_map, night_manager, player,
                visible_room, ctrls, power_on, vent_cooldown=vent_transport_cooldown, zoom=world_zoom,
            )
