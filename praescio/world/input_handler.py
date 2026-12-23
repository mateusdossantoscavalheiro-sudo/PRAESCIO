from config import INTERACTION_DISTANCE, COLOR_TRASH_BAG
from world.i18n import t as tr
from world.interactables import (
    InteractableObject, Generator, Door, Locker,
    VentilationDuct, SurveillanceCamera, SecurityTerminal,
)


def handle_interact_press(
    player, entity, game_map, night_manager, telemetry, sound_system, qte_minigame,
    power_on, vent_transport_cooldown, switch_static_duration
):
    """Handle the player's primary Interact key press against tasks, structures, and collectibles.
    Returns a dict of updated session fields (popup_message, popup_time_left, cameras_active, etc.).
    """
    updates = {}
    selected_item = player.selected_item()

    # 1. Incinerator bin (Trash Bag disposal)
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
            return updates
        if any(it.name == "TRASH_BAG" for it in player.inventory):
            updates["popup_message"] = tr("pop.sel_lixo")
            updates["popup_time_left"] = 1.8
            return updates

    # 2. Physical shift tasks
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
                    updates["popup_message"] = tr("pop.req_rodo")
                    updates["popup_time_left"] = 1.8

            elif task_obj.task_type == "VALVE":
                if task_obj.sequence_order == night_manager.expected_valve:
                    task_obj.completed = True
                    night_manager.expected_valve += 1
                    night_manager.record_progress("VALVE")
                    telemetry.record_event("TASK_COMPLETED", task_type="VALVE")
                    sound_system.emit_sound("VALVE", task_obj.rect.centerx, task_obj.rect.centery)
                else:
                    updates["popup_message"] = tr("pop.valvula_errada", n=night_manager.expected_valve)
                    updates["popup_time_left"] = 2.0

            elif task_obj.task_type == "TRASH":
                if player.can_collect():
                    task_obj.completed = True
                    bag = InteractableObject(
                        task_obj.rect.x, task_obj.rect.y, 0.5, 0.5,
                        "TRASH_BAG", COLOR_TRASH_BAG, collectible=True,
                    )
                    player.add_item(bag)
                    telemetry.record_event("ITEM_COLLECTED", name="TRASH_BAG", obj_id=id(bag))
                    sound_system.emit_sound("TRASH", task_obj.rect.centerx, task_obj.rect.centery)
                else:
                    updates["popup_message"] = tr("pop.inv_cheio")
                    updates["popup_time_left"] = 1.6
            return updates

    # 3. Map interactables & collectibles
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
                updates["popup_message"] = tr("pop.sem_energia")
                updates["popup_time_left"] = 2.0
            else:
                updates["cameras_active"] = True
                updates["cctv_static_timer"] = switch_static_duration
                sound_system.play_ui_sfx("CCTV_STATIC")
                telemetry.record_event("CCTV_OPENED", via="TERMINAL")
            break

        if isinstance(obj, SurveillanceCamera):
            if obj.broken:
                if selected_item and selected_item.name == "CAMERA_FUSE":
                    obj.repair()
                    player.drop_active_item()
                    telemetry.record_event("CAMERA_REPAIRED")
                    sound_system.emit_sound("CAMERA_REPAIRED", obj.rect.centerx, obj.rect.centery)
                else:
                    updates["popup_message"] = tr("pop.req_fusivel")
                    updates["popup_time_left"] = 2.0
            break

        if isinstance(obj, VentilationDuct):
            if obj.broken:
                if selected_item and selected_item.name == "REPAIR_KIT":
                    obj.repair()
                    player.drop_active_item()
                    telemetry.record_event("VENT_REPAIRED")
                    sound_system.emit_sound("VENT_REPAIRED", obj.rect.centerx, obj.rect.centery)
                else:
                    updates["popup_message"] = tr("pop.req_kit")
                    updates["popup_time_left"] = 2.0
            elif vent_transport_cooldown == 0.0:
                obj.open = True
                sound_system.emit_sound("VENT_OPEN", obj.rect.centerx, obj.rect.centery)
                updates["selected_vent"] = obj
            break

        if isinstance(obj, Locker):
            if player.locker_lockout_timer > 0:
                updates["popup_message"] = tr("pop.armarios_bloq", seg=int(player.locker_lockout_timer))
                updates["popup_time_left"] = 1.8
            else:
                saw_enter = entity.saw_player_enter_locker(obj, game_map, power_on)
                obj.enter(player)
                updates["current_locker"] = obj
                telemetry.record_event("LOCKER_ENTERED")
                sound_system.emit_sound("LOCKER_ENTER", obj.rect.centerx, obj.rect.centery)
                if saw_enter:
                    entity.register_seen_locker(obj, game_map)
            break

        if isinstance(obj, Door):
            if selected_item and selected_item.name == "PADLOCK" and not obj.open and not obj.locked:
                obj.lock()
                player.drop_active_item()
                telemetry.record_event("DOOR_ACTION", action="LOCKED")
                sound_system.emit_sound("DOOR_LOCK", obj.rect.centerx, obj.rect.centery)
            elif obj.locked:
                updates["forcing_door"] = obj
                sound_system.emit_sound("DOOR_FORCE", obj.rect.centerx, obj.rect.centery, play_audio=False)
            else:
                res = obj.toggle(blocking_rects=(player.rect, entity.rect))
                if res == "BLOCKED":
                    updates["popup_message"] = tr("pop.porta_bloqueada")
                    updates["popup_time_left"] = 1.4
                else:
                    telemetry.record_event("DOOR_ACTION", action=res)
                    door_sfx = "DOOR_OPEN" if res == "OPENED" else "DOOR_CLOSE"
                    sound_system.emit_sound(door_sfx, obj.rect.centerx, obj.rect.centery)
            break

        if isinstance(obj, Generator):
            if not obj.is_on:
                qte_minigame.start(obj)
            break

        if obj.collectible:
            if player.can_collect():
                game_map.interactables.remove(obj)
                player.add_item(obj)
                telemetry.record_event("ITEM_COLLECTED", name=obj.name, obj_id=id(obj))
                sound_system.play_ui_sfx("ITEM_PICKUP")
            else:
                updates["popup_message"] = tr("pop.inv_cheio")
                updates["popup_time_left"] = 1.6
            break

    return updates
