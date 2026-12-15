import math
import os
import random
import sys
import pygame
from config import (
    FPS, COLOR_BACKGROUND, INTERACTION_DISTANCE,
    LOCKER_LOCKOUT_TIME, VENT_COOLDOWN,
    COLOR_TRASH_BAG, VENT_FADE_DURATION, VENT_TRAVEL_BASE_DURATION,
    get_resource_path,
)
from world.save_manager import SaveConfigManager, DisplayManager
from world.menu import MenuManager, LoadingScreen, friendly_key_name
from world.dev_auth import DevAuthManager
from world.updater import UpdateChecker
from world.i18n import t as tr
from world.map import GameMap
from world.lighting import LightingSystem
from world.clock import ShiftClock
from world.night_manager import NightManager
from world.ui import UIManager
from world.interactables import (
    InteractableObject, Generator, Door, Locker, VentilationDuct,
    SurveillanceCamera, SecurityTerminal,
)
from world.minigames import GeneratorMinigame, HeartbeatMinigame, LockerStealthMinigame
from world.sound_system import SoundSystem
from entities.player import Player
from entities.enemy import Entity
from brain.telemetry import PlayerTelemetry
from brain.global_agent import GlobalAgent
from brain.local_agent import VolatileAgent

pygame.init()
pygame.font.init()
dev_auth = DevAuthManager()

# Initialize persistence, adaptive display, and window
save_mgr = SaveConfigManager()
display_mgr = DisplayManager()
logical_w, logical_h = display_mgr.apply_resolution(save_mgr.config["resolution_index"])
screen = display_mgr.logical_canvas
pygame.display.set_caption("PRAESCIO")
_icon_path = get_resource_path("assets", "icon.png")
if os.path.exists(_icon_path):
    try:
        pygame.display.set_icon(pygame.image.load(_icon_path))
    except Exception:
        pass
fps_clock = pygame.time.Clock()

clock_font = pygame.font.SysFont("Arial", 18, bold=True)
qte_font = pygame.font.SysFont("Arial", 16, bold=True)

lighting = LightingSystem()
lighting.update_resolution(logical_w, logical_h)
night_manager = NightManager()
ui = UIManager()
ui.update_resolution(logical_w, logical_h)

qte_minigame = GeneratorMinigame()
heartbeat_minigame = HeartbeatMinigame()
locker_stealth_minigame = LockerStealthMinigame()
telemetry = PlayerTelemetry()
sound_system = SoundSystem()
sound_system.apply_volumes(
    save_mgr.config["master_volume"],
    save_mgr.config["sfx_volume"],
    save_mgr.config["music_volume"],
)

global_agent = GlobalAgent()
volatile_agent = VolatileAgent(global_agent)

updater = UpdateChecker()
menu = MenuManager(save_mgr, sound_system=sound_system, updater=updater)
loading_screen = LoadingScreen(sound_system=sound_system)

LIGHT_DROP_ITEMS = {"FLASHLIGHT", "REPAIR_KIT", "CAMERA_FUSE", "PADLOCK"}

app_state = "MENU"  # "MENU", "PLAYING", "PAUSED"

game_map = None
player = None
entity = None
shift_clock = None
main_generator = None

forcing_door = None
current_locker = None
selected_vent = None
vent_transport_cooldown = 0.0

cameras_active = False
active_camera_idx = 0
gas_wave_phase = 0.0
gas_active = False

camera_x = 0.0
camera_y = 0.0

popup_message = ""
popup_time_left = 0.0
restart_wait_timer = 0.0
debug_panel_mode = "NONE"  # "NONE", "TELEMETRY" ([F3]), "MONSTER_AI" ([F2]/[TAB])
vent_transition = None
vent_fade_alpha = 0
vent_fade_text = ""
capture_processed = False
shift_transition_scheduled = False
cctv_static_timer = 0.0
SWITCH_STATIC_DURATION = 0.28
monster_frozen = False
running = True
holding_interact = False
panel_sound_timer = 0.0
last_locker_grunt = None


def focus_camera_on_player_now():
    global camera_x, camera_y
    if player and game_map:
        camera_x = float(max(0, min(player.rect.centerx - logical_w // 2, game_map.total_width - logical_w)))
        camera_y = float(max(0, min(player.rect.centery - logical_h // 2, game_map.total_height - logical_h)))


def prepare_shift(night_number, reset_volatile_ai=False):
    """Executed during the black loading screen (with cache warm-up and GC)."""
    global game_map, player, entity, shift_clock, main_generator
    global forcing_door, current_locker, selected_vent
    global vent_transport_cooldown, cameras_active, active_camera_idx
    global gas_wave_phase, gas_active, camera_x, camera_y
    global popup_message, popup_time_left, restart_wait_timer
    global vent_transition, vent_fade_alpha, vent_fade_text
    global capture_processed, shift_transition_scheduled, cctv_static_timer
    global holding_interact, panel_sound_timer

    game_map = GameMap()
    # Warm up minimap base during loading to avoid frame hitch on first F2/F3
    ui._prepare_minimap_base(game_map)

    player = Player(game_map.player_spawn[0], game_map.player_spawn[1])
    shift_clock = ShiftClock()
    night_manager.start_night(night_number, game_map)
    telemetry.reset_night(night_number, game_map)
    sound_system.reset()

    if reset_volatile_ai:
        volatile_agent.reset(global_agent)
    else:
        volatile_agent.inspected_sectors.clear()
        volatile_agent.last_clue_pos = None
        volatile_agent.clue_age = 999.0

    entity = Entity.create_far_from_spawn(game_map, volatile_agent)
    main_generator = next((obj for obj in game_map.interactables if isinstance(obj, Generator)), None)

    forcing_door = None
    current_locker = None
    selected_vent = None
    locker_stealth_minigame.cancel()
    heartbeat_minigame.active = False
    qte_minigame.active = False
    vent_transport_cooldown = 0.0
    cameras_active = False
    active_camera_idx = 0
    gas_wave_phase = 0.0
    gas_active = False
    restart_wait_timer = 0.0
    vent_transition = None
    vent_fade_alpha = 0
    vent_fade_text = ""
    capture_processed = False
    shift_transition_scheduled = False
    cctv_static_timer = 0.0
    holding_interact = False
    panel_sound_timer = 0.0

    focus_camera_on_player_now()
    popup_message = ""
    popup_time_left = 0.0


# =============================================================================
# MAIN MENU, SETTINGS, AND PAUSE CALLBACKS
# =============================================================================

def action_new_game():
    global app_state
    save_mgr.delete_run_save()
    save_mgr.save_night_progress(1)
    global_agent.reset_global_memory()
    app_state = "PLAYING"
    loading_screen.start(
        tr("load.noite", n=1),
        "00:00 AM",
        lambda: prepare_shift(1, reset_volatile_ai=True),
    )


def action_continue_game():
    global app_state
    saved_night = save_mgr.load_saved_night()
    app_state = "PLAYING"
    loading_screen.start(
        tr("load.noite", n=saved_night),
        "00:00 AM",
        lambda: prepare_shift(saved_night, reset_volatile_ai=True),
    )


def action_reset_run():
    save_mgr.delete_run_save()


def action_apply_settings(new_cfg):
    global screen, logical_w, logical_h, debug_panel_mode, monster_frozen
    res_changed = (new_cfg["resolution_index"] != save_mgr.config["resolution_index"])
    lang_changed = (new_cfg.get("language") != save_mgr.config.get("language"))
    save_mgr.save_config(new_cfg)

    if lang_changed:
        ui._text_cache.clear()
        night_manager._hud_cache.clear()

    sound_system.apply_volumes(
        new_cfg["master_volume"],
        new_cfg["sfx_volume"],
        new_cfg["music_volume"],
    )

    if not new_cfg["devbox_active"]:
        debug_panel_mode = "NONE"
        monster_frozen = False

    if res_changed:
        logical_w, logical_h = display_mgr.apply_resolution(new_cfg["resolution_index"])
        screen = display_mgr.logical_canvas
        lighting.update_resolution(logical_w, logical_h)
        ui.update_resolution(logical_w, logical_h)
        if game_map is not None:
            focus_camera_on_player_now()


def action_quit():
    global running
    sound_system.stop_all_loops(fade_ms=40)
    running = False


def action_resume_pause():
    global app_state
    app_state = "PLAYING"
    menu.current_screen = "MAIN"


def action_return_menu():
    global app_state, debug_panel_mode, monster_frozen
    sound_system.stop_all_loops(fade_ms=80)
    app_state = "MENU"
    menu.current_screen = "MAIN"
    debug_panel_mode = "NONE"
    monster_frozen = False


MENU_CALLBACKS = {
    "on_new_game": action_new_game,
    "on_continue": action_continue_game,
    "on_reset_run": action_reset_run,
    "on_apply_settings": action_apply_settings,
    "on_quit": action_quit,
    "on_resume_pause": action_resume_pause,
    "on_return_menu": action_return_menu,
}


# =============================================================================
# MAIN APPLICATION LOOP
# =============================================================================

while running:
    dt = min(fps_clock.tick(FPS) / 1000.0, 0.05)
    mouse_pos = display_mgr.convert_mouse(pygame.mouse.get_pos())
    ctrls = save_mgr.config["controls"]
    devbox_active = dev_auth.active
    if not devbox_active:
        debug_panel_mode = "NONE"
        monster_frozen = False

    menu.update(dt)
    if loading_screen.active:
        loading_screen.update(dt, ui_ref=ui)

    # -------------------------------------------------------------------------
    # 1. STATE: MAIN MENU
    # -------------------------------------------------------------------------
    if app_state == "MENU" and not loading_screen.active:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            else:
                ev_pos = display_mgr.convert_mouse(event.pos) if hasattr(event, "pos") else mouse_pos
                if not dev_auth.handle_event(event, ev_pos):
                    menu.handle_event(event, ev_pos, MENU_CALLBACKS, pause_mode=False)

        menu.draw(screen, mouse_pos, MENU_CALLBACKS, global_agent=global_agent, pause_mode=False)
        dev_auth.draw(screen, mouse_pos)
        display_mgr.present_frame()
        continue

    # -------------------------------------------------------------------------
    # 2. STATE: BLOCKING LOADING SCREEN TRANSITION
    # -------------------------------------------------------------------------
    if loading_screen.blocking_game:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            else:
                ev_pos = display_mgr.convert_mouse(event.pos) if hasattr(event, "pos") else mouse_pos
                loading_screen.handle_event(event, ev_pos)

        if loading_screen.phase == "FADE_OUT" and game_map is not None and player is not None:
            camera_offset = (-round(camera_x), -round(camera_y))
            player_room = game_map.get_current_room(player.rect.center)
            screen.fill(COLOR_BACKGROUND)
            game_map.draw(screen, camera_offset, player_room)
            entity.draw(screen, camera_offset, player_room, game_map)
            player.draw(screen, camera_offset)
            lighting.apply_room_masking(screen, game_map.rooms, player_room, camera_offset)
            ui.draw_end_screens(
                screen, player, shift_clock, night_manager,
                entity=entity, global_agent=global_agent,
            )
        elif loading_screen.phase == "FADE_OUT":
            menu.draw(screen, mouse_pos, MENU_CALLBACKS, global_agent=global_agent, pause_mode=False)

        loading_screen.draw(screen, mouse_pos)
        display_mgr.present_frame()
        continue

    # -------------------------------------------------------------------------
    # 3. STATE: PAUSED IN-GAME
    # -------------------------------------------------------------------------
    if app_state == "PAUSED":
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            else:
                ev_pos = display_mgr.convert_mouse(event.pos) if hasattr(event, "pos") else mouse_pos
                if not dev_auth.handle_event(event, ev_pos):
                    menu.handle_event(event, ev_pos, MENU_CALLBACKS, pause_mode=True)

        camera_offset = (-round(camera_x), -round(camera_y))
        player_room = game_map.get_current_room(player.rect.center)
        screen.fill(COLOR_BACKGROUND)
        game_map.draw(screen, camera_offset, player_room)
        entity.draw(screen, camera_offset, player_room, game_map)
        player.draw(screen, camera_offset)
        lighting.apply_room_masking(screen, game_map.rooms, player_room, camera_offset)
        menu.draw(screen, mouse_pos, MENU_CALLBACKS, global_agent=global_agent, pause_mode=True)
        dev_auth.draw(screen, mouse_pos)
        display_mgr.present_frame()
        continue

    # -------------------------------------------------------------------------
    # 4. STATE: PLAYING (REAL-TIME SIMULATION)
    # -------------------------------------------------------------------------
    power_on = main_generator.is_on if main_generator else False
    gas_wave_phase += 2.5 * dt

    if night_manager.check_gas_incident(dt):
        telemetry.record_event("GAS_TRIGGERED")
        popup_message = tr("pop.gas_alerta")
        popup_time_left = 4.0

    vents_clear = game_map.all_vents_operational()
    prev_gas = gas_active
    gas_active = night_manager.gas_triggered and (not vents_clear or not power_on)

    if prev_gas and not gas_active and night_manager.gas_triggered:
        popup_message = tr("pop.gas_normalizado")
        popup_time_left = 2.5

    if vent_transport_cooldown > 0:
        vent_transport_cooldown = max(0.0, vent_transport_cooldown - dt)

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            continue

        ev_pos = display_mgr.convert_mouse(event.pos) if hasattr(event, "pos") else mouse_pos
        if dev_auth.handle_event(event, ev_pos):
            continue

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 3:
                click_allowed = (
                    not shift_clock.victory
                    and not player.dead_from_gas
                    and not entity.captured_player
                    and not cameras_active
                    and not player.hidden
                    and vent_transition is None
                    and not locker_stealth_minigame.active
                )
                if click_allowed:
                    light_res = player.toggle_flashlight()
                    if light_res == "ON":
                        telemetry.record_event("FLASHLIGHT_TOGGLED", on=True)
                        sound_system.emit_sound("FLASHLIGHT_ON", player.rect.centerx, player.rect.centery)
                    elif light_res == "OFF":
                        telemetry.record_event("FLASHLIGHT_TOGGLED", on=False)
                        sound_system.emit_sound("FLASHLIGHT_OFF", player.rect.centerx, player.rect.centery)
                    elif light_res == "NO_FLASHLIGHT":
                        popup_message = tr("pop.sel_lanterna")
                        popup_time_left = 1.6

        elif event.type == pygame.KEYUP:
            if event.key == ctrls["interact"]:
                holding_interact = False
                night_manager.active_task = None
                sound_system.set_loop("PANEL", "PANEL_REPAIR", False)

        elif event.type == pygame.KEYDOWN:
            # Exclusive DevOptions hotkeys
            if devbox_active:
                if event.key in (pygame.K_F2, pygame.K_TAB):
                    debug_panel_mode = "NONE" if debug_panel_mode == "MONSTER_AI" else "MONSTER_AI"
                    continue

                if event.key == pygame.K_F3:
                    debug_panel_mode = "NONE" if debug_panel_mode == "TELEMETRY" else "TELEMETRY"
                    continue

                if event.key == pygame.K_F4:
                    prepare_shift(night_manager.current_night, reset_volatile_ai=False)
                    popup_message = tr("pop.dev_mapa", topo=game_map.current_topology)
                    popup_time_left = 2.5
                    continue

                if event.key == pygame.K_F5:
                    monster_frozen = not monster_frozen
                    popup_message = tr("pop.dev_congelado") if monster_frozen else tr("pop.dev_descongelado")
                    popup_time_left = 2.0
                    continue

            if vent_transition is not None:
                continue

            # Block all actions during first-person locker evasion minigame
            if locker_stealth_minigame.active:
                continue

            if devbox_active and event.key == pygame.K_z and ctrls["minigame_action"] != pygame.K_z:
                shift_clock.current_hour = 6
                shift_clock.elapsed_time = shift_clock.total_duration
                popup_message = tr("pop.dev_6am")
                popup_time_left = 2.5
                continue

            if cameras_active:
                if event.key in (pygame.K_ESCAPE, ctrls["cameras"]):
                    cameras_active = False
                    focus_camera_on_player_now()
                    sound_system.play_ui_sfx("CCTV_STATIC")
                elif pygame.K_1 <= event.key <= pygame.K_4:
                    channel = event.key - pygame.K_1
                    if channel < len(game_map.cameras):
                        if channel != active_camera_idx:
                            telemetry.record_event("CAMERA_SWITCHED", channel=channel + 1)
                            cctv_static_timer = SWITCH_STATIC_DURATION
                            sound_system.play_ui_sfx("CCTV_STATIC")
                        active_camera_idx = channel
                continue

            if selected_vent:
                if event.key == pygame.K_ESCAPE:
                    selected_vent.open = False
                    sound_system.emit_sound("VENT_CLOSE", selected_vent.rect.centerx, selected_vent.rect.centery)
                    selected_vent = None
                    continue
                elif pygame.K_1 <= event.key <= pygame.K_4:
                    target_idx = event.key - pygame.K_1
                    if target_idx < len(game_map.vents):
                        target_vent = game_map.vents[target_idx]
                        if target_vent != selected_vent:
                            if target_vent.broken:
                                popup_message = tr("pop.duto_danificado", id=target_vent.identifier)
                                popup_time_left = 2.0
                            elif target_vent.monster_inside:
                                popup_message = tr("pop.duto_obstruido")
                                popup_time_left = 2.0
                            else:
                                vent_dist = math.hypot(
                                    target_vent.rect.centerx - selected_vent.rect.centerx,
                                    target_vent.rect.centery - selected_vent.rect.centery,
                                )
                                travel_dur = VENT_TRAVEL_BASE_DURATION + min(0.45, vent_dist / 2200.0)
                                vent_transition = {
                                    "phase": "FADE_OUT",
                                    "timer": 0.0,
                                    "origin": selected_vent,
                                    "dest": target_vent,
                                    "travel_dur": travel_dur,
                                }
                                sound_system.emit_sound(
                                    "VENT_ENTER",
                                    selected_vent.rect.centerx,
                                    selected_vent.rect.centery,
                                )
                                telemetry.record_event(
                                    "VENT_USED",
                                    origin=selected_vent.identifier,
                                    dest=target_vent.identifier,
                                )
                                selected_vent = None
                    continue

            # ESC opens Pause Menu during gameplay
            if event.key == pygame.K_ESCAPE:
                if qte_minigame.active:
                    qte_minigame.active = False
                elif forcing_door is not None:
                    forcing_door = None
                elif not shift_clock.victory and not player.dead_from_gas and not entity.captured_player:
                    app_state = "PAUSED"
                    menu.current_screen = "PAUSE"
                    holding_interact = False
                    night_manager.active_task = None
                    sound_system.stop_all_loops(fade_ms=80)
                continue

            if qte_minigame.active:
                if event.key == ctrls["minigame_action"]:
                    res = qte_minigame.attempt_hit()
                    gx = main_generator.rect.centerx if main_generator else player.rect.centerx
                    gy = main_generator.rect.centery if main_generator else player.rect.centery
                    if res == "COMPLETED":
                        telemetry.record_event("GENERATOR_STARTED")
                        sound_system.emit_sound("GENERATOR_ON", gx, gy)
                    elif res == "FAIL":
                        sound_system.emit_sound("GENERATOR_FAIL", gx, gy)
                continue

            if heartbeat_minigame.active:
                if event.key == ctrls["minigame_action"]:
                    heart_res = heartbeat_minigame.attempt_breathe()
                    if heart_res == "CALMED":
                        if current_locker:
                            current_locker.hidden_time = 0.0
                    elif heart_res == "EJECTED":
                        telemetry.record_event("PANIC_EJECTED")
                        if current_locker:
                            current_locker.exit(player)
                        sound_system.emit_sound("LOCKER_PANIC", player.rect.centerx, player.rect.centery)
                        player.locker_lockout_timer = LOCKER_LOCKOUT_TIME
                        current_locker = None
                        popup_message = tr("pop.panico_armarios")
                        popup_time_left = 3.0
                continue

            if forcing_door:
                if event.key == ctrls["minigame_action"]:
                    res = forcing_door.apply_force_effort()
                    if res == "FORCED":
                        telemetry.record_event("DOOR_ACTION", action="FORCED")
                        sound_system.set_loop("DOOR_FORCE", "DOOR_FORCE_LOOP", False, fade_ms=40)
                        sound_system.emit_sound(
                            "DOOR_BROKEN",
                            forcing_door.rect.centerx,
                            forcing_door.rect.centery,
                        )
                        forcing_door = None
                continue

            if not shift_clock.victory and not player.dead_from_gas and not entity.captured_player:
                if event.key == ctrls["flashlight"]:
                    light_res = player.toggle_flashlight()
                    if light_res == "ON":
                        telemetry.record_event("FLASHLIGHT_TOGGLED", on=True)
                        sound_system.emit_sound("FLASHLIGHT_ON", player.rect.centerx, player.rect.centery)
                    elif light_res == "OFF":
                        telemetry.record_event("FLASHLIGHT_TOGGLED", on=False)
                        sound_system.emit_sound("FLASHLIGHT_OFF", player.rect.centerx, player.rect.centery)
                    elif light_res == "NO_FLASHLIGHT":
                        popup_message = tr("pop.sel_lanterna")
                        popup_time_left = 1.6
                    continue

                if event.key == ctrls["mask"]:
                    mask_res = player.toggle_mask()
                    if mask_res == "EQUIPPED":
                        telemetry.record_event("MASK_EQUIPPED")
                        sound_system.play_ui_sfx("MASK_ON")
                    elif mask_res == "UNEQUIPPED":
                        sound_system.play_ui_sfx("MASK_OFF")
                    elif mask_res == "NO_MASK":
                        popup_message = tr("pop.sem_mascara")
                        popup_time_left = 2.0
                    elif mask_res == "FILTER_EMPTY":
                        popup_message = tr("pop.filtro_esgotado")
                        popup_time_left = 2.2
                    continue

                if event.key == ctrls["cameras"]:
                    held_item = player.selected_item()
                    if held_item and held_item.name == "TABLET":
                        if not power_on:
                            popup_message = tr("pop.sem_energia")
                            popup_time_left = 2.0
                        else:
                            cameras_active = True
                            cctv_static_timer = SWITCH_STATIC_DURATION
                            sound_system.play_ui_sfx("CCTV_STATIC")
                            telemetry.record_event("CCTV_OPENED", via="TABLET")
                        continue
                    else:
                        popup_message = tr("pop.req_tablet")
                        popup_time_left = 1.8

                if player.hidden and event.key == ctrls["interact"]:
                    if current_locker:
                        sound_system.emit_sound("LOCKER_EXIT", current_locker.rect.centerx, current_locker.rect.centery)
                        current_locker.exit(player)
                        current_locker = None
                    continue

                if pygame.K_1 <= event.key <= pygame.K_5:
                    player.active_slot = event.key - pygame.K_1

                elif event.key == ctrls["drop_item"]:
                    dropped_item = player.drop_active_item()
                    if dropped_item:
                        drop_pos = game_map.find_safe_drop_position(
                            player.rect.center,
                            dropped_item.rect.width,
                            dropped_item.rect.height,
                        )
                        dropped_item.rect.center = drop_pos
                        game_map.interactables.append(dropped_item)
                        game_map.register_dynamic_interactable(dropped_item)
                        drop_sfx = "DROP_LIGHT" if dropped_item.name in LIGHT_DROP_ITEMS else "DROP_HEAVY"
                        sound_system.emit_sound(drop_sfx, drop_pos[0], drop_pos[1])

                elif event.key == ctrls["interact"]:
                    holding_interact = True
                    selected_item = player.selected_item()

                    if night_manager.incinerator and night_manager.incinerator.is_near(player.rect.center, INTERACTION_DISTANCE):
                        if selected_item and selected_item.name == "TRASH_BAG":
                            player.drop_active_item()
                            night_manager.incinerator.has_trash = True
                            night_manager.record_progress("TRASH")
                            telemetry.record_event("TASK_COMPLETED", task_type="TRASH")
                            sound_system.emit_sound(
                                "TRASH",
                                night_manager.incinerator.rect.centerx,
                                night_manager.incinerator.rect.centery,
                            )
                            continue
                        elif any(it.name == "TRASH_BAG" for it in player.inventory):
                            popup_message = tr("pop.sel_lixo")
                            popup_time_left = 1.8
                            continue

                    interacted_task = False
                    for task_obj in night_manager.physical_tasks:
                        if not task_obj.completed and task_obj.rect.inflate(30, 30).collidepoint(player.rect.center):
                            if task_obj.task_type == "PANEL":
                                night_manager.active_task = task_obj

                            elif task_obj.task_type == "DOCUMENT":
                                task_obj.completed = True
                                night_manager.record_progress("DOCUMENT")
                                telemetry.record_event("TASK_COMPLETED", task_type="DOCUMENT")
                                sound_system.play_ui_sfx("DOCUMENT_PICKUP")

                            elif task_obj.task_type == "OIL":
                                if selected_item and selected_item.name == "SQUEEGEE":
                                    task_obj.completed = True
                                    night_manager.record_progress("OIL")
                                    telemetry.record_event("TASK_COMPLETED", task_type="OIL")
                                    sound_system.emit_sound("MOP", task_obj.rect.centerx, task_obj.rect.centery)
                                else:
                                    popup_message = tr("pop.req_rodo")
                                    popup_time_left = 1.8

                            elif task_obj.task_type == "VALVE":
                                if task_obj.sequence_order == night_manager.expected_valve:
                                    task_obj.completed = True
                                    night_manager.expected_valve += 1
                                    night_manager.record_progress("VALVE")
                                    telemetry.record_event("TASK_COMPLETED", task_type="VALVE")
                                    sound_system.emit_sound("VALVE", task_obj.rect.centerx, task_obj.rect.centery)
                                else:
                                    popup_message = tr("pop.valvula_errada", n=night_manager.expected_valve)
                                    popup_time_left = 2.0

                            elif task_obj.task_type == "TRASH":
                                if player.can_collect():
                                    task_obj.completed = True
                                    bag = InteractableObject(task_obj.rect.x, task_obj.rect.y, 0.5, 0.5, "TRASH_BAG", COLOR_TRASH_BAG, collectible=True)
                                    player.add_item(bag)
                                    telemetry.record_event("ITEM_COLLECTED", name="TRASH_BAG", obj_id=id(bag))
                                    sound_system.emit_sound("TRASH", task_obj.rect.centerx, task_obj.rect.centery)
                                else:
                                    popup_message = tr("pop.inv_cheio")
                                    popup_time_left = 1.6

                            interacted_task = True
                            break

                    if interacted_task:
                        continue

                    px_j, py_j = player.rect.center
                    inter_room = game_map.get_current_room((px_j, py_j))
                    candidates = [
                        obj for obj in game_map.interactables
                        if obj.is_near((px_j, py_j), INTERACTION_DISTANCE)
                        and (isinstance(obj, Door) or game_map.get_current_room(obj.rect.center) == inter_room)
                    ]
                    candidates.sort(key=lambda o: (o.rect.centerx - px_j) ** 2 + (o.rect.centery - py_j) ** 2)

                    for obj in candidates:
                        if isinstance(obj, SecurityTerminal):
                            if not power_on:
                                popup_message = tr("pop.sem_energia")
                                popup_time_left = 2.0
                            else:
                                cameras_active = True
                                cctv_static_timer = SWITCH_STATIC_DURATION
                                sound_system.play_ui_sfx("CCTV_STATIC")
                                telemetry.record_event("CCTV_OPENED", via="TERMINAL")
                            break

                        elif isinstance(obj, SurveillanceCamera):
                            if obj.broken:
                                if selected_item and selected_item.name == "CAMERA_FUSE":
                                    obj.repair()
                                    player.drop_active_item()
                                    telemetry.record_event("CAMERA_REPAIRED")
                                    sound_system.emit_sound("CAMERA_REPAIRED", obj.rect.centerx, obj.rect.centery)
                                else:
                                    popup_message = tr("pop.req_fusivel")
                                    popup_time_left = 2.0
                            break

                        elif isinstance(obj, VentilationDuct):
                            if obj.broken:
                                if selected_item and selected_item.name == "REPAIR_KIT":
                                    obj.repair()
                                    player.drop_active_item()
                                    telemetry.record_event("VENT_REPAIRED")
                                    sound_system.emit_sound("VENT_REPAIRED", obj.rect.centerx, obj.rect.centery)
                                else:
                                    popup_message = tr("pop.req_kit")
                                    popup_time_left = 2.0
                            elif vent_transport_cooldown == 0.0:
                                obj.open = True
                                sound_system.emit_sound("VENT_OPEN", obj.rect.centerx, obj.rect.centery)
                                selected_vent = obj
                            break

                        elif isinstance(obj, Locker):
                            if player.locker_lockout_timer > 0:
                                popup_message = tr("pop.armarios_bloq", seg=int(player.locker_lockout_timer))
                                popup_time_left = 1.8
                            else:
                                saw_enter = entity.saw_player_enter_locker(obj, game_map, power_on)
                                obj.enter(player)
                                current_locker = obj
                                telemetry.record_event("LOCKER_ENTERED")
                                sound_system.emit_sound("LOCKER_ENTER", obj.rect.centerx, obj.rect.centery)
                                if saw_enter:
                                    entity.register_seen_locker(obj, game_map)
                            break

                        elif isinstance(obj, Door):
                            if selected_item and selected_item.name == "PADLOCK" and not obj.open and not obj.locked:
                                obj.lock()
                                player.drop_active_item()
                                telemetry.record_event("DOOR_ACTION", action="LOCKED")
                                sound_system.emit_sound("DOOR_LOCK", obj.rect.centerx, obj.rect.centery)
                            elif obj.locked:
                                forcing_door = obj
                                sound_system.emit_sound("DOOR_FORCE", obj.rect.centerx, obj.rect.centery, play_audio=False)
                            else:
                                res = obj.toggle()
                                telemetry.record_event("DOOR_ACTION", action=res)
                                door_sfx = "DOOR_OPEN" if res == "OPENED" else "DOOR_CLOSE"
                                sound_system.emit_sound(door_sfx, obj.rect.centerx, obj.rect.centery)
                            break

                        elif isinstance(obj, Generator):
                            if not obj.is_on:
                                qte_minigame.start(obj)
                            break

                        elif obj.collectible:
                            if player.can_collect():
                                game_map.interactables.remove(obj)
                                player.add_item(obj)
                                telemetry.record_event("ITEM_COLLECTED", name=obj.name, obj_id=id(obj))
                                sound_system.play_ui_sfx("ITEM_PICKUP")
                            else:
                                popup_message = tr("pop.inv_cheio")
                                popup_time_left = 1.6
                            break

    # -------------------------------------------------------------------------
    # SHIFT PHYSICS & LOGIC UPDATE
    # -------------------------------------------------------------------------
    if not shift_clock.victory and not player.dead_from_gas and not entity.captured_player:
        if vent_transition is not None:
            vent_transition["timer"] += dt
            v_phase = vent_transition["phase"]
            if v_phase == "FADE_OUT":
                prog = min(1.0, vent_transition["timer"] / VENT_FADE_DURATION)
                vent_fade_alpha = int(255 * prog)
                vent_fade_text = ""
                if prog >= 1.0:
                    vent_transition["phase"] = "TRAVEL"
                    vent_transition["timer"] = 0.0
            elif v_phase == "TRAVEL":
                vent_fade_alpha = 255
                v_orig = vent_transition["origin"]
                v_dest = vent_transition["dest"]
                vent_fade_text = ""
                if vent_transition["timer"] >= vent_transition["travel_dur"]:
                    v_orig.transport_to(v_dest, player)
                    v_orig.open_temporarily(0.6)
                    v_dest.open_temporarily(0.95)
                    focus_camera_on_player_now()
                    sound_system.emit_sound("VENT_OPEN", v_dest.rect.centerx, v_dest.rect.centery)
                    sound_system.emit_sound("VENT_EXIT", v_dest.rect.centerx, v_dest.rect.centery)
                    vent_transition["phase"] = "FADE_IN"
                    vent_transition["timer"] = 0.0
            elif v_phase == "FADE_IN":
                prog = min(1.0, vent_transition["timer"] / VENT_FADE_DURATION)
                vent_fade_alpha = int(255 * (1.0 - prog))
                vent_fade_text = ""
                if prog >= 1.0:
                    vent_transport_cooldown = VENT_COOLDOWN
                    vent_fade_alpha = 0
                    vent_transition = None

        if holding_interact and night_manager.active_task:
            active_task = night_manager.active_task
            if not active_task.rect.inflate(40, 40).collidepoint(player.rect.center):
                active_task.progress = 0.0
                night_manager.active_task = None
                sound_system.set_loop("PANEL", "PANEL_REPAIR", False)
            else:
                res_t = active_task.interact(dt)
                if res_t == "PROGRESS":
                    sound_system.set_loop("PANEL", "PANEL_REPAIR", True)
                    panel_sound_timer -= dt
                    if panel_sound_timer <= 0.0:
                        sound_system.emit_sound(
                            "PANEL_REPAIR", active_task.rect.centerx, active_task.rect.centery,
                            play_audio=False,
                        )
                        panel_sound_timer = 0.60
                elif res_t == "COMPLETED":
                    sound_system.set_loop("PANEL", "PANEL_REPAIR", False, fade_ms=60)
                    night_manager.record_progress("PANEL")
                    telemetry.record_event("TASK_COMPLETED", task_type="PANEL")
                    sound_system.emit_sound("PANEL_DONE", active_task.rect.centerx, active_task.rect.centery)
                    panel_sound_timer = 0.0
                    night_manager.active_task = None
        else:
            sound_system.set_loop("PANEL", "PANEL_REPAIR", False)

        dice_event, _ = night_manager.update_dice(dt)
        if dice_event == "VENT_BREAK":
            v_id = game_map.break_random_vent(player_pos=player.rect.center)
            if v_id:
                v_obj = next((v for v in game_map.vents if v.identifier == v_id), None)
                if v_obj:
                    sound_system.emit_sound(
                        "VENT_BROKEN", v_obj.rect.centerx, v_obj.rect.centery,
                        origin="WORLD", listener_pos=player.rect.center,
                    )
                popup_message = tr("pop.falha_duto", id=v_id)
                popup_time_left = 3.0
        elif dice_event == "CAMERA_BREAK":
            c_id = game_map.break_random_camera()
            if c_id:
                c_obj = next((c for c in game_map.cameras if c.identifier == c_id), None)
                if c_obj:
                    sound_system.emit_sound(
                        "CAMERA_BROKEN", c_obj.rect.centerx, c_obj.rect.centery,
                        origin="WORLD", listener_pos=player.rect.center,
                    )
                popup_message = tr("pop.sinal_perdido_cam", cam=f"CAM {c_id}")
                popup_time_left = 2.8
        elif dice_event == "GENERATOR_TRIP":
            if main_generator and main_generator.is_on:
                main_generator.turn_off()
                telemetry.record_event("GENERATOR_TRIPPED")
                sound_system.emit_sound(
                    "GENERATOR_TRIP", main_generator.rect.centerx, main_generator.rect.centery,
                    origin="WORLD",
                )
                popup_message = tr("pop.gerador_desarmado")
                popup_time_left = 3.0

        gas_status = player.update_gas(dt, gas_active)
        if gas_status == "FILTER_DEPLETED":
            sound_system.play_ui_sfx("MASK_OFF")
            popup_message = tr("pop.filtro_esgotado")
            popup_time_left = 2.8

        if cameras_active and not power_on:
            cameras_active = False
            focus_camera_on_player_now()
            popup_message = tr("pop.sinal_sem_energia")
            popup_time_left = 2.5

        if selected_vent and not selected_vent.is_near(player.rect.center, INTERACTION_DISTANCE):
            selected_vent.open = False
            sound_system.emit_sound("VENT_CLOSE", selected_vent.rect.centerx, selected_vent.rect.centery)
            selected_vent = None

        for vent_obj in game_map.vents:
            if vent_obj.update(dt) == "CLOSED":
                sound_system.emit_sound(
                    "VENT_CLOSE", vent_obj.rect.centerx, vent_obj.rect.centery,
                    origin="WORLD", listener_pos=player.rect.center,
                )

        for map_obj in game_map.interactables:
            if isinstance(map_obj, Locker):
                map_obj.update_animation(dt)

        if entity.checking_locker and not locker_stealth_minigame.active and player.hidden:
            heartbeat_minigame.active = False
            locker_stealth_minigame.start(current_locker)

        if locker_stealth_minigame.active:
            if locker_stealth_minigame.consume_grunt_event():
                grunt_opts = [
                    k for k in ("MONSTER_LOCKER_1", "MONSTER_LOCKER_2", "MONSTER_LOCKER_3", "MONSTER_LOCKER_4")
                    if k != last_locker_grunt
                ]
                last_locker_grunt = random.choice(grunt_opts)
                sound_system.play_ui_sfx(last_locker_grunt)
            stealth_res = locker_stealth_minigame.update(dt, mouse_pos=mouse_pos, screen_size=(logical_w, logical_h))
            if stealth_res == "CAUGHT":
                entity.finish_locker_check(caught=True)
                sound_system.emit_sound("MONSTER_ROAR", entity.rect.centerx, entity.rect.centery, origin="ENTITY")
            elif stealth_res == "SURVIVED":
                entity.finish_locker_check(caught=False)
                if current_locker:
                    current_locker.hidden_time = 0.0

        if current_locker and player.hidden and not locker_stealth_minigame.active:
            locker_status = current_locker.update(dt)
            if locker_status == "START_PANIC" and not heartbeat_minigame.active:
                heartbeat_minigame.start(current_locker)

        if heartbeat_minigame.active and not locker_stealth_minigame.active:
            panic_res = heartbeat_minigame.update(dt)
            if panic_res == "EJECTED":
                telemetry.record_event("PANIC_EJECTED")
                if current_locker:
                    current_locker.exit(player)
                sound_system.emit_sound("LOCKER_PANIC", player.rect.centerx, player.rect.centery)
                player.locker_lockout_timer = LOCKER_LOCKOUT_TIME
                current_locker = None
                popup_message = tr("pop.panico_armarios")
                popup_time_left = 3.0

        if forcing_door:
            forcing_door.update(dt)
            if not forcing_door.is_near(player.rect.center, INTERACTION_DISTANCE):
                forcing_door = None

        repairing_panel = holding_interact and night_manager.active_task is not None
        in_vent = vent_transition is not None
        if qte_minigame.active:
            qte_minigame.update(dt)
            player.update(dt, [], can_move=False, controls=ctrls)
        else:
            can_move = (
                not forcing_door
                and not player.hidden
                and not cameras_active
                and not repairing_panel
                and not in_vent
                and not locker_stealth_minigame.active
            )
            if can_move:
                nearby_obs = game_map.get_nearby_obstacles(player.rect)
                player.update(dt, nearby_obs, can_move=True, controls=ctrls)
            else:
                player.update(dt, [], can_move=False, controls=ctrls)

        actually_moving = player.current_noise_radius > 0.0 and not player.hidden and not in_vent
        sound_system.update_player_steps(dt, player, actually_moving)
        sound_system.update(dt)

        held_ent_item = player.selected_item()
        world_flashlight_on = (
            held_ent_item is not None
            and held_ent_item.name == "FLASHLIGHT"
            and player.flashlight_on
            and not player.hidden
            and not cameras_active
            and not in_vent
        )
        p_screen_x = player.rect.centerx - round(camera_x)
        p_screen_y = player.rect.centery - round(camera_y)
        flashlight_angle = math.atan2(mouse_pos[1] - p_screen_y, mouse_pos[0] - p_screen_x)

        real_hidden = player.hidden
        if in_vent and vent_transition["phase"] == "TRAVEL":
            player.hidden = True
        if not monster_frozen:
            entity.update(
                dt, player, game_map, sound_system, telemetry,
                power_on, world_flashlight_on, flashlight_angle,
                night_manager=night_manager,
            )
        if in_vent:
            player.hidden = real_hidden

        entity_notice = entity.consume_notification()
        if entity_notice:
            if entity_notice == tr("pop.gas_alerta"):
                telemetry.record_event("GAS_TRIGGERED")
            popup_message = entity_notice
            popup_time_left = 4.2

        if entity.captured_player and not capture_processed:
            capture_processed = True
            cameras_active = False
            selected_vent = None
            qte_minigame.active = False
            heartbeat_minigame.active = False
            locker_stealth_minigame.cancel()
            forcing_door = None
            global_agent.consolidate_capture(volatile_agent, telemetry)

        if main_generator:
            gen_status = main_generator.update(dt)
            if gen_status == "TRIPPED":
                telemetry.record_event("GENERATOR_TRIPPED")
                sound_system.emit_sound(
                    "GENERATOR_TRIP", main_generator.rect.centerx, main_generator.rect.centery,
                    origin="WORLD",
                )
                popup_message = tr("pop.gerador_desarmado")
                popup_time_left = 3.0

        time_event = shift_clock.update(dt)
        if time_event == "VICTORY":
            if not night_manager.all_tasks_completed():
                shift_clock.victory = False
                popup_message = tr("pop.hora_extra")
                popup_time_left = 3.5

        if shift_clock.current_hour >= 6 and night_manager.all_tasks_completed() and not shift_clock.victory:
            shift_clock.victory = True
    else:
        sound_system.stop_all_loops(fade_ms=100)

    sound_system.set_loop(
        "CCTV",
        "CCTV_LOOP",
        cameras_active
        and not shift_clock.victory
        and not player.dead_from_gas
        and not entity.captured_player,
    )
    sound_system.set_loop(
        "DOOR_FORCE",
        "DOOR_FORCE_LOOP",
        forcing_door is not None
        and not cameras_active
        and not shift_clock.victory
        and not player.dead_from_gas
        and not entity.captured_player,
    )
    sound_system.set_loop(
        "MASK",
        "MASK_BREATHING",
        player.wearing_mask
        and not shift_clock.victory
        and not player.dead_from_gas
        and not entity.captured_player,
    )

    # Continuous spatial hiss on open/unturned valves
    open_valves = [t_obj for t_obj in night_manager.physical_tasks if t_obj.task_type == "VALVE" and not t_obj.completed]
    nearest_valve = None
    if open_valves and not shift_clock.victory and not player.dead_from_gas and not entity.captured_player:
        nearest_valve = min(
            open_valves,
            key=lambda v: (v.rect.centerx - player.rect.centerx) ** 2 + (v.rect.centery - player.rect.centery) ** 2,
        )
    sound_system.update_spatial_loop(
        "VALVE",
        "VALVE_PRESSURE",
        active=(nearest_valve is not None),
        source_pos=(nearest_valve.rect.center if nearest_valve else None),
        listener_pos=player.rect.center,
        max_range=460.0,
    )

    # -------------------------------------------------------------------------
    # END-OF-NIGHT / DEATH TRANSITIONS -> SAVE + LOADING SCREEN
    # -------------------------------------------------------------------------
    if shift_clock.victory and not shift_transition_scheduled:
        restart_wait_timer += dt
        if restart_wait_timer >= 2.0:
            shift_transition_scheduled = True
            next_night = night_manager.current_night + 1
            save_mgr.save_night_progress(next_night)
            loading_screen.start(
                tr("load.noite", n=next_night),
                "00:00 AM",
                lambda n=next_night: prepare_shift(n, reset_volatile_ai=False),
            )

    elif entity.captured_player and not shift_transition_scheduled:
        restart_wait_timer += dt
        if restart_wait_timer >= 2.2:
            shift_transition_scheduled = True
            retry_night = night_manager.current_night
            save_mgr.save_night_progress(retry_night)
            loading_screen.start(
                tr("load.noite", n=retry_night),
                "00:00 AM",
                lambda n=retry_night: prepare_shift(n, reset_volatile_ai=True),
            )

    elif player.dead_from_gas and not shift_transition_scheduled:
        restart_wait_timer += dt
        if restart_wait_timer >= 2.2:
            shift_transition_scheduled = True
            retry_night = night_manager.current_night
            save_mgr.save_night_progress(retry_night)
            loading_screen.start(
                tr("load.noite", n=retry_night),
                "00:00 AM",
                lambda n=retry_night: prepare_shift(n, reset_volatile_ai=True),
            )

    if popup_time_left > 0:
        popup_time_left -= dt
    if cctv_static_timer > 0:
        cctv_static_timer = max(0.0, cctv_static_timer - dt)

    if cameras_active and len(game_map.cameras) > active_camera_idx:
        focus_cam = game_map.cameras[active_camera_idx]
        camera_x = float(focus_cam.rect.centerx - logical_w // 2)
        camera_y = float(focus_cam.rect.centery - logical_h // 2)
    else:
        target_cam_x = player.rect.centerx - logical_w // 2
        target_cam_y = player.rect.centery - logical_h // 2
        smooth = min(1.0, 7.0 * dt)
        camera_x += (target_cam_x - camera_x) * smooth
        camera_y += (target_cam_y - camera_y) * smooth

    camera_x = max(0, min(camera_x, game_map.total_width - logical_w))
    camera_y = max(0, min(camera_y, game_map.total_height - logical_h))
    camera_offset = (-round(camera_x), -round(camera_y))

    cur_item = player.selected_item()
    holding_flashlight = cur_item is not None and cur_item.name == "FLASHLIGHT"
    if not holding_flashlight and player.flashlight_on:
        player.flashlight_on = False
        sound_system.emit_sound("FLASHLIGHT_OFF", player.rect.centerx, player.rect.centery)

    flashlight_active = (
        holding_flashlight
        and player.flashlight_on
        and not player.hidden
        and not cameras_active
        and vent_transition is None
    )

    player_screen_pos = (
        player.rect.centerx + camera_offset[0],
        player.rect.centery + camera_offset[1],
    )

    player_room = game_map.get_current_room(player.rect.center)
    if not shift_clock.victory and not player.dead_from_gas and not entity.captured_player and not monster_frozen:
        telemetry.update(
            dt, player, game_map, player_room,
            flashlight_active, cameras_active, power_on,
        )

    if cameras_active and len(game_map.cameras) > active_camera_idx:
        visible_room = game_map.get_current_room(game_map.cameras[active_camera_idx].rect.center)
    else:
        visible_room = player_room

    # -------------------------------------------------------------------------
    # WORLD & ADAPTIVE UI RENDERING
    # -------------------------------------------------------------------------
    screen.fill(COLOR_BACKGROUND)
    game_map.draw(screen, camera_offset, visible_room)

    vis_rect = pygame.Rect(-camera_offset[0] - 64, -camera_offset[1] - 64, logical_w + 128, logical_h + 128)

    if night_manager.incinerator:
        inc_room = night_manager.incinerator.room_ref
        if inc_room == visible_room and vis_rect.colliderect(night_manager.incinerator.rect):
            night_manager.incinerator.draw(screen, camera_offset)

    for task_obj in night_manager.physical_tasks:
        if (not task_obj.completed or task_obj.task_type in ("DOCUMENT", "VALVE")) and task_obj.room_ref == visible_room and vis_rect.colliderect(task_obj.rect):
            task_obj.draw(screen, camera_offset, ui.font_slot)

    if debug_panel_mode == "MONSTER_AI":
        sound_system.draw_world_waves(screen, camera_offset)
    entity.draw(screen, camera_offset, visible_room, game_map)
    player.draw(screen, camera_offset)

    if not cameras_active:
        lighting.render_darkness_and_flashlight(screen, player_screen_pos, mouse_pos, flashlight_active, power_on)
    lighting.apply_room_masking(screen, game_map.rooms, visible_room, camera_offset)

    if (
        not cameras_active
        and not player.hidden
        and vent_transition is None
        and not qte_minigame.active
        and not heartbeat_minigame.active
        and not locker_stealth_minigame.active
        and forcing_door is None
        and selected_vent is None
        and not shift_clock.victory
        and not player.dead_from_gas
        and not entity.captured_player
    ):
        ui.draw_proximity_indicators(
            screen, camera_offset, game_map, night_manager, player,
            visible_room, ctrls, power_on, vent_cooldown=vent_transport_cooldown,
        )

    if gas_active and not cameras_active:
        ui.draw_gas_fog(screen, gas_wave_phase)

    if player.wearing_mask and not cameras_active:
        ui.draw_mask_overlay(screen)

    if not cameras_active:
        ui.draw_inventory(screen, player)
        night_manager.draw_hud(screen, ui.font_slot)
        if not player.dead_from_gas and not entity.captured_player:
            ui.draw_broken_vent_arrow(screen, player, player_screen_pos, game_map.vents)
            if selected_vent is None and any(it.name == "RADAR" for it in player.inventory):
                ui.draw_tactical_radar(screen, game_map, player, entity)

    shift_clock.draw(screen, clock_font)

    status_end_y = 130
    if not cameras_active and not player.dead_from_gas:
        status_y = max(68, night_manager.get_hud_height())
        status_end_y = ui.draw_status_bars(screen, player, gas_active, y_base=status_y)

    if cameras_active:
        static_intens = cctv_static_timer / SWITCH_STATIC_DURATION
        ui.draw_cctv_overlay(screen, game_map.cameras[active_camera_idx], transition_intensity=static_intens)

    if vent_fade_alpha > 0:
        ui.draw_vent_transition(screen, vent_fade_alpha, vent_fade_text)

    if devbox_active:
        if debug_panel_mode == "TELEMETRY":
            ui.draw_debug_hud(
                screen, fps_clock.get_fps(), game_map, player, player_room,
                telemetry=telemetry, flashlight_active=flashlight_active,
                mouse_pos=mouse_pos, player_screen_pos=player_screen_pos,
                left_anchor_y=status_end_y,
            )
        elif debug_panel_mode == "MONSTER_AI":
            ui.draw_monster_ai_panel(
                screen, fps_clock.get_fps(), game_map, entity, global_agent,
                power_on, left_anchor_y=status_end_y,
            )

    qte_key_label = friendly_key_name(ctrls["minigame_action"])

    if selected_vent and not cameras_active:
        ui.draw_vent_menu(screen, selected_vent, game_map.vents)

    if forcing_door and not cameras_active:
        ui.draw_door_force_bar(screen, forcing_door, key_label=qte_key_label)

    if qte_minigame.active and not cameras_active:
        qte_minigame.draw(screen, qte_font, key_label=qte_key_label)

    if heartbeat_minigame.active and not cameras_active and not locker_stealth_minigame.active:
        heartbeat_minigame.draw(screen, qte_font, key_label=qte_key_label)

    if locker_stealth_minigame.active and not cameras_active:
        locker_stealth_minigame.draw(screen, qte_font)

    if popup_time_left > 0:
        ui.draw_popup(screen, popup_message)

    ui.draw_end_screens(
        screen, player, shift_clock, night_manager,
        entity=entity, global_agent=global_agent,
    )

    if loading_screen.active:
        loading_screen.draw(screen, mouse_pos)

    def _toggle_ai():
        global debug_panel_mode
        debug_panel_mode = "NONE" if debug_panel_mode == "MONSTER_AI" else "MONSTER_AI"

    def _toggle_tel():
        global debug_panel_mode
        debug_panel_mode = "NONE" if debug_panel_mode == "TELEMETRY" else "TELEMETRY"

    def _new_map():
        global popup_message, popup_time_left
        prepare_shift(night_manager.current_night, reset_volatile_ai=False)
        popup_message = tr("pop.dev_mapa", topo=game_map.current_topology)
        popup_time_left = 2.5

    def _toggle_freeze():
        global monster_frozen, popup_message, popup_time_left
        monster_frozen = not monster_frozen
        popup_message = tr("pop.dev_congelado") if monster_frozen else tr("pop.dev_descongelado")
        popup_time_left = 2.0

    def _skip_6am():
        global popup_message, popup_time_left
        shift_clock.current_hour = 6
        shift_clock.elapsed_time = shift_clock.total_duration
        popup_message = tr("pop.dev_6am")
        popup_time_left = 2.5

    ingame_dev_actions = [
        ("F2", tr("dev.btn_ia"), _toggle_ai),
        ("F3", tr("dev.btn_tel"), _toggle_tel),
        ("F4", tr("dev.btn_mapa"), _new_map),
        ("F5", tr("dev.btn_freeze"), _toggle_freeze),
        ("Z", tr("dev.btn_6am"), _skip_6am),
    ]
    dev_auth.draw(screen, mouse_pos, dev_actions=ingame_dev_actions)

    display_mgr.present_frame()

pygame.quit()
sys.exit()
