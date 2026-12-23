import math
import random
from collections import deque
import pygame
from config import (
    TILE_SIZE, MAP_WIDTH_TILES, MAP_HEIGHT_TILES,
    COLOR_FLOOR, COLOR_WALL, COLOR_WALL_BORDER,
    COLOR_MASK, COLOR_FLASHLIGHT, COLOR_PADLOCK, COLOR_REPAIR_KIT,
    COLOR_TABLET, COLOR_FUSE, COLOR_RADAR,
)
from world.interactables import (
    InteractableObject, Generator, Door, Locker,
    VentilationDuct, SurveillanceCamera, SecurityTerminal,
)
from world.sprites import SpriteManager


class RoomModule:
    def __init__(self, module_id, bounds, door_tile, door_tiles=None):
        self.module_id = module_id
        self.bounds = bounds
        self.door_x, self.door_y = door_tile
        self.door_tiles = list(door_tiles) if door_tiles else [door_tile]

        self.inner_rects = []
        for (bx, by, bw, bh) in bounds:
            r = pygame.Rect(
                (bx + 1) * TILE_SIZE,
                (by + 1) * TILE_SIZE,
                (bw - 2) * TILE_SIZE,
                (bh - 2) * TILE_SIZE,
            )
            self.inner_rects.append(r)

        main_b = bounds[0]
        self.bx, self.by, self.bw, self.bh = main_b
        self.center_x = main_b[0] + main_b[2] // 2
        self.center_y = main_b[1] + main_b[3] // 2
        self.inner_area = (self.bw - 2) * (self.bh - 2)

        # Precomputed internal zones (populated by the generator)
        self.floor_tiles = []
        self.wall_anchor_tiles = []  # list of (tx, ty, wall_face)
        self.door_clearance_tiles = set()

    def contains_player(self, player_pos):
        return any(r.collidepoint(player_pos) for r in self.inner_rects)


class GameMap:
    TOPOLOGIES = ("DOUBLE_GRID", "PERIMETER_RING", "ASYMMETRIC_WING", "H_BUNKER")

    def __init__(self):
        self.width_tiles = MAP_WIDTH_TILES
        self.height_tiles = MAP_HEIGHT_TILES
        self.total_width = self.width_tiles * TILE_SIZE
        self.total_height = self.height_tiles * TILE_SIZE

        self.grid = []
        self.walls = []
        self.interactables = []
        self.doors = []
        self.vents = []
        self.cameras = []
        self.rooms = []
        self.player_spawn = (200, 200)
        self.spawn_tile = (2, 2)
        self.current_topology = "DOUBLE_GRID"

        # Spatial structures for safe placement and performance
        self.occupied_tiles = set()
        self.occupied_rects = []
        self.door_block_tiles = set()
        self.corridor_tiles = []
        self.corridor_intersection_tiles = []
        self.reachable_tiles = set()
        self._tile_to_room = {}
        self._tile_rect_cache = {}
        self._obj_room_cache = {}

        self.static_surface = pygame.Surface((self.total_width, self.total_height))
        self.generate_puzzle_map()

    # =========================================================================
    # 1. PROCEDURAL ARCHITECTURAL GENERATION WITH RULES & BFS VALIDATION
    # =========================================================================

    def generate_puzzle_map(self):
        for attempt in range(12):
            topology = random.choice(self.TOPOLOGIES) if attempt < 10 else "DOUBLE_GRID"
            if self._try_generate_map(topology):
                return

        # Deterministic guaranteed fallback (never fails)
        self._try_generate_map("DOUBLE_GRID", no_variation=True)

    def _try_generate_map(self, topology, no_variation=False):
        self.current_topology = topology
        self.grid = [[0 for _ in range(self.width_tiles)] for _ in range(self.height_tiles)]

        # Closed outer perimeter
        for x in range(self.width_tiles):
            self.grid[0][x] = 1
            self.grid[self.height_tiles - 1][x] = 1
        for y in range(self.height_tiles):
            self.grid[y][0] = 1
            self.grid[y][self.width_tiles - 1] = 1

        self.rooms.clear()
        self.doors.clear()
        self.vents.clear()
        self.cameras.clear()
        self.interactables.clear()
        self.occupied_tiles.clear()
        self.occupied_rects.clear()
        self.door_block_tiles.clear()
        self.corridor_tiles.clear()
        self.corridor_intersection_tiles.clear()
        self.reachable_tiles.clear()
        self._tile_to_room.clear()
        self._obj_room_cache.clear()

        # 1. Generate room lots for the selected topology
        lots = self._get_topology_lots(topology, no_variation=no_variation)

        # Random X/Y mirroring to multiply structural variety
        if not no_variation:
            flip_x = random.choice([False, True])
            flip_y = random.choice([False, True])
            lots = self._mirror_lots(lots, flip_x, flip_y)

        # 2. Smart room role assignment (A1 spacious, G1 distant from A1)
        assigned_roles = self._assign_room_roles(lots)

        # 3. Build room walls first (no doors yet)
        for lot in lots:
            x, y, w, h = lot["rect"]
            for px in range(x, x + w):
                self.grid[y][px] = 1
                self.grid[y + h - 1][px] = 1
            for py in range(y, y + h):
                self.grid[py][x] = 1
                self.grid[py][x + w - 1] = 1
            for py in range(y + 1, y + h - 1):
                for px in range(x + 1, x + w - 1):
                    self.grid[py][px] = 0

        # Track tiles belonging to rooms (walls + interior) to identify open corridors
        room_tiles_set = set()
        for lot in lots:
            x, y, w, h = lot["rect"]
            for py in range(y, y + h):
                for px in range(x, x + w):
                    room_tiles_set.add((px, py))

        # 4. Carve valid doors opening exclusively into open corridors
        for idx, lot in enumerate(lots):
            room_id = assigned_roles[idx]
            room_rect = lot["rect"]
            door_count = 2 if (lot.get("hub", False) and room_id != "A1") else 1
            door_tiles = self._pick_valid_doors(room_rect, room_tiles_set, door_count)

            if not door_tiles:
                return False

            bx, by, bw, bh = room_rect
            for (px_d, py_d) in door_tiles:
                self.grid[py_d][px_d] = 0
                is_vertical = (px_d == bx or px_d == bx + bw - 1)
                door = Door(px_d * TILE_SIZE, py_d * TILE_SIZE, orientation="vertical" if is_vertical else "horizontal")
                self.doors.append(door)
                self.interactables.append(door)

            module = RoomModule(room_id, [room_rect], door_tiles[0], door_tiles)
            self.rooms.append(module)

            for py in range(by + 1, by + bh - 1):
                for px in range(bx + 1, bx + bw - 1):
                    self._tile_to_room[(px, py)] = module

        # 5. Optional tactical pillars only in wide corridors (never block paths)
        if not no_variation:
            self._insert_tactical_pillars(room_tiles_set)

        # 6. Classify room interiors, door clearance zones, and open corridors
        self._analyze_spatial_geometry(room_tiles_set)

        # 7. Place safe player spawn inside A1
        room_a1 = next(r for r in self.rooms if r.module_id == "A1")
        if not self._set_player_spawn(room_a1):
            return False

        # 8. Mandatory BFS validation: all rooms, doors, and corridors must be reachable
        if not self._validate_bfs_connectivity():
            return False

        # 9. Rule-based distribution of interactables, cameras, vents, lockers, and items
        self._place_elements()

        # 10. Wall collider merging + static surface pre-rendering
        self._build_walls_and_render_static()
        self.invalidate_interactables_cache()
        return True

    def _get_topology_lots(self, topology, no_variation=False):
        """Return 9 rectangular room lots (x, y, w, h) guaranteeing:
        - Zero overlap between rooms.
        - Corridors always >= 2 tiles wide.
        - Edge rooms flush against outer walls (zero dead gaps).
        """
        def rand_dim(vmin, vmax):
            return vmax if no_variation else random.randint(vmin, vmax)

        def rand_shift(start, span, size, anchor="free"):
            if no_variation or size >= span:
                if anchor == "end":
                    return start + span - size
                return start
            if anchor == "start":
                return start
            if anchor == "end":
                return start + span - size
            return random.randint(start, start + span - size)

        lots = []

        if topology == "DOUBLE_GRID":
            x_bands = [(0, 12, "start"), (15, 14, "free"), (32, 12, "end")]
            y_bands = [(0, 9, "start"), (12, 8, "free"), (23, 9, "end")]
            for r_idx, (ys, yspan, yanc) in enumerate(y_bands):
                for c_idx, (xs, xspan, xanc) in enumerate(x_bands):
                    w = rand_dim(9, min(11, xspan))
                    h = rand_dim(7 if yspan >= 9 else 6, min(8, yspan))
                    rx = rand_shift(xs, xspan, w, xanc)
                    ry = rand_shift(ys, yspan, h, yanc)
                    lots.append({
                        "rect": (rx, ry, w, h),
                        "hub": (r_idx == 1 and c_idx == 1),
                    })

        elif topology == "PERIMETER_RING":
            x_bands = [(4, 10), (17, 10), (30, 10)]
            y_bands = [(3, 7), (12, 7), (21, 8)]
            for r_idx, (ys, yspan) in enumerate(y_bands):
                for c_idx, (xs, xspan) in enumerate(x_bands):
                    w = rand_dim(8, xspan)
                    h = rand_dim(6, yspan)
                    rx = rand_shift(xs, xspan, w, "free")
                    ry = rand_shift(ys, yspan, h, "free")
                    lots.append({
                        "rect": (rx, ry, w, h),
                        "hub": (r_idx == 1 and c_idx == 1),
                    })

        elif topology == "ASYMMETRIC_WING":
            north_x = [(0, 9, "start"), (11, 9, "free"), (22, 9, "free"), (33, 11, "end")]
            for xs, xspan, xanc in north_x:
                w = rand_dim(8, min(9, xspan))
                h = rand_dim(6, 7)
                rx = rand_shift(xs, xspan, w, xanc)
                ry = rand_shift(3, 7, h, "free")
                lots.append({"rect": (rx, ry, w, h), "hub": False})

            mid_x = [(0, 12, "start"), (15, 14, "free"), (32, 12, "end")]
            for c_idx, (xs, xspan, xanc) in enumerate(mid_x):
                w = rand_dim(9, min(12, xspan))
                h = rand_dim(7, 8)
                rx = rand_shift(xs, xspan, w, xanc)
                ry = rand_shift(13, 8, h, "free")
                lots.append({"rect": (rx, ry, w, h), "hub": (c_idx == 1)})

            south_x = [(4, 15, "free"), (25, 15, "free")]
            for xs, xspan, xanc in south_x:
                w = rand_dim(11, 14)
                h = rand_dim(7, 8)
                rx = rand_shift(xs, xspan, w, xanc)
                ry = 32 - h
                lots.append({"rect": (rx, ry, w, h), "hub": True})

        else:  # "H_BUNKER"
            y_wings = [(3, 7), (12, 8), (22, 7)]
            for ys, yspan in y_wings:
                w_w = rand_dim(8, 11)
                h_w = rand_dim(6, yspan)
                lots.append({"rect": (0, rand_shift(ys, yspan, h_w, "free"), w_w, h_w), "hub": False})

                w_e = rand_dim(8, 11)
                h_e = rand_dim(6, yspan)
                lots.append({"rect": (44 - w_e, rand_shift(ys, yspan, h_e, "free"), w_e, h_e), "hub": False})

            h_g1 = rand_dim(6, 8)
            h_g2 = rand_dim(6, 8)
            lots.append({"rect": (14, rand_shift(3, 8, h_g1, "free"), 7, h_g1), "hub": False})
            lots.append({"rect": (23, rand_shift(3, 8, h_g2, "free"), 7, h_g2), "hub": False})

            w_s = rand_dim(11, 14)
            h_s = rand_dim(7, 9)
            rx_s = rand_shift(15, 14, w_s, "free")
            ry_s = rand_shift(20, 9, h_s, "free")
            lots.append({"rect": (rx_s, ry_s, w_s, h_s), "hub": True})

        return lots

    def _mirror_lots(self, lots, flip_x, flip_y):
        result = []
        for lot in lots:
            x, y, w, h = lot["rect"]
            if flip_x:
                x = self.width_tiles - (x + w)
            if flip_y:
                y = self.height_tiles - (y + h)
            result.append({"rect": (x, y, w, h), "hub": lot.get("hub", False)})
        return result

    def _assign_room_roles(self, lots):
        """Role rules:
        - A1 (Security): spacious room (inner area >= 30 tiles) and non-central hub.
        - G1 (Generator): one of the 3 rooms farthest from A1 with adequate space.
        - Remaining rooms: randomly assigned.
        """
        indices = list(range(len(lots)))

        def inner_area(i):
            _, _, w, h = lots[i]["rect"]
            return (w - 2) * (h - 2)

        def center(i):
            x, y, w, h = lots[i]["rect"]
            return (x + w / 2.0, y + h / 2.0)

        a1_candidates = [i for i in indices if inner_area(i) >= 30 and not lots[i].get("hub", False)]
        if not a1_candidates:
            a1_candidates = [i for i in indices if inner_area(i) >= 24]
        if not a1_candidates:
            a1_candidates = indices

        idx_a1 = random.choice(a1_candidates)
        ca1 = center(idx_a1)

        remaining = [i for i in indices if i != idx_a1]
        remaining.sort(key=lambda i: math.hypot(center(i)[0] - ca1[0], center(i)[1] - ca1[1]), reverse=True)

        g1_candidates = [i for i in remaining[:4] if inner_area(i) >= 24]
        if not g1_candidates:
            g1_candidates = remaining[:3]
        idx_g1 = random.choice(g1_candidates)

        other_indices = [i for i in remaining if i != idx_g1]
        other_roles = ["M1", "M2", "M3", "P1", "G2", "P3", "G3"]
        random.shuffle(other_roles)

        roles = {idx_a1: "A1", idx_g1: "G1"}
        for i, role in zip(other_indices, other_roles):
            roles[i] = role
        return roles

    def _pick_valid_doors(self, room_rect, room_tiles_set, door_count=1):
        """Find door candidates on room walls opening into free corridors."""
        x, y, w, h = room_rect
        candidates_by_face = {"N": [], "S": [], "E": [], "W": []}

        def is_valid_corridor(tx, ty):
            if tx <= 0 or tx >= self.width_tiles - 1 or ty <= 0 or ty >= self.height_tiles - 1:
                return False
            if self.grid[ty][tx] != 0:
                return False
            return (tx, ty) not in room_tiles_set

        margin_x = 2 if w >= 9 else 1
        for px in range(x + margin_x, x + w - margin_x):
            if is_valid_corridor(px, y - 1) and (is_valid_corridor(px, y - 2) or is_valid_corridor(px - 1, y - 1) or is_valid_corridor(px + 1, y - 1)):
                candidates_by_face["N"].append((px, y))
            if is_valid_corridor(px, y + h) and (is_valid_corridor(px, y + h + 1) or is_valid_corridor(px - 1, y + h) or is_valid_corridor(px + 1, y + h)):
                candidates_by_face["S"].append((px, y + h - 1))

        margin_y = 2 if h >= 8 else 1
        for py in range(y + margin_y, y + h - margin_y):
            if is_valid_corridor(x - 1, py) and (is_valid_corridor(x - 2, py) or is_valid_corridor(x - 1, py - 1) or is_valid_corridor(x - 1, py + 1)):
                candidates_by_face["W"].append((x, py))
            if is_valid_corridor(x + w, py) and (is_valid_corridor(x + w + 1, py) or is_valid_corridor(x + w, py - 1) or is_valid_corridor(x + w, py + 1)):
                candidates_by_face["E"].append((x + w - 1, py))

        valid_faces = [f for f, cands in candidates_by_face.items() if cands]
        if not valid_faces:
            return []

        random.shuffle(valid_faces)
        chosen = []
        used_faces = []

        if door_count >= 2:
            opposite_pairs = [("N", "S"), ("E", "W")]
            random.shuffle(opposite_pairs)
            for f1, f2 in opposite_pairs:
                if f1 in valid_faces and f2 in valid_faces:
                    used_faces = [f1, f2]
                    break

        if not used_faces:
            used_faces = valid_faces[:door_count]

        for face in used_faces:
            cands = candidates_by_face[face]
            mid_idx = len(cands) // 2
            window = cands[max(0, mid_idx - 1): min(len(cands), mid_idx + 2)]
            chosen.append(random.choice(window))

        return chosen

    def _insert_tactical_pillars(self, room_tiles_set):
        """Insert 1-2 small pillars ONLY in wide corridor spaces with 2-tile clearance all around."""
        doors_set = {d for r in self.rooms for d in r.door_tiles}
        candidates = []

        for y in range(3, self.height_tiles - 4):
            for x in range(3, self.width_tiles - 4):
                valid = True
                for dy in range(-2, 4):
                    for dx in range(-2, 4):
                        tx, ty = x + dx, y + dy
                        if self.grid[ty][tx] != 0 or (tx, ty) in room_tiles_set or (tx, ty) in doors_set:
                            valid = False
                            break
                    if not valid:
                        break
                if valid:
                    candidates.append((x, y))

        random.shuffle(candidates)
        placed_pillars = []
        max_pillars = random.randint(1, 2)

        for (px, py) in candidates:
            if len(placed_pillars) >= max_pillars:
                break
            if any(abs(px - ox) < 6 and abs(py - oy) < 6 for (ox, oy) in placed_pillars):
                continue

            style = random.choice([(2, 2), (2, 1), (1, 2)])
            for dy in range(style[1]):
                for dx in range(style[0]):
                    self.grid[py + dy][px + dx] = 1
            placed_pillars.append((px, py))

    def _analyze_spatial_geometry(self, room_tiles_set):
        """Precompute door clearance zones, wall anchors inside rooms, and corridor intersections."""
        self.door_block_tiles.clear()
        for room in self.rooms:
            room.door_clearance_tiles.clear()
            for (px, py) in room.door_tiles:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        self.door_block_tiles.add((px + dx, py + dy))
                        room.door_clearance_tiles.add((px + dx, py + dy))

        for room in self.rooms:
            bx, by, bw, bh = room.bounds[0]
            room.floor_tiles.clear()
            room.wall_anchor_tiles.clear()

            for ty in range(by + 1, by + bh - 1):
                for tx in range(bx + 1, bx + bw - 1):
                    if self.grid[ty][tx] != 0:
                        continue
                    if (tx, ty) in room.door_clearance_tiles:
                        continue

                    room.floor_tiles.append((tx, ty))

                    adj_walls = []
                    if ty == by + 1:
                        adj_walls.append("N")
                    if ty == by + bh - 2:
                        adj_walls.append("S")
                    if tx == bx + 1:
                        adj_walls.append("W")
                    if tx == bx + bw - 2:
                        adj_walls.append("E")

                    if len(adj_walls) == 1:
                        room.wall_anchor_tiles.append((tx, ty, adj_walls[0]))

        self.corridor_tiles.clear()
        self.corridor_intersection_tiles.clear()

        for ty in range(1, self.height_tiles - 1):
            for tx in range(1, self.width_tiles - 1):
                if self.grid[ty][tx] != 0:
                    continue
                if (tx, ty) in room_tiles_set:
                    continue
                if (tx, ty) in self.door_block_tiles:
                    continue

                self.corridor_tiles.append((tx, ty))

                free_cardinal = 0
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = tx + dx, ty + dy
                    if self.grid[ny][nx] == 0 and (nx, ny) not in room_tiles_set:
                        free_cardinal += 1
                if free_cardinal >= 3:
                    free_diag = sum(
                        1 for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1))
                        if self.grid[ty + dy][tx + dx] == 0 and (tx + dx, ty + dy) not in room_tiles_set
                    )
                    if free_diag >= 2:
                        self.corridor_intersection_tiles.append((tx, ty))

    def _set_player_spawn(self, room_a1):
        """Place the player in the open center of Security Room A1."""
        cx, cy = room_a1.center_x, room_a1.center_y
        candidates = sorted(
            room_a1.floor_tiles,
            key=lambda tile: (tile[0] - cx) ** 2 + (tile[1] - cy) ** 2,
        )
        if not candidates:
            return False

        tx, ty = candidates[0]
        self.spawn_tile = (tx, ty)
        player_size = int(TILE_SIZE * 0.7)
        offset = (TILE_SIZE - player_size) // 2
        self.player_spawn = (tx * TILE_SIZE + offset, ty * TILE_SIZE + offset)

        self.occupied_tiles.add((tx, ty))
        spawn_rect = pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
        self.occupied_rects.append(spawn_rect.inflate(36, 36))
        return True

    def _validate_bfs_connectivity(self):
        """Guarantee via BFS that 100% of rooms, doors, and corridors connect to spawn."""
        visited = {self.spawn_tile}
        queue = deque([self.spawn_tile])

        while queue:
            x, y = queue.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < self.width_tiles and 0 <= ny < self.height_tiles:
                    if (nx, ny) not in visited and self.grid[ny][nx] == 0:
                        visited.add((nx, ny))
                        queue.append((nx, ny))

        self.reachable_tiles = visited

        for room in self.rooms:
            for d_tile in room.door_tiles:
                if d_tile not in visited:
                    return False
            if not room.floor_tiles or not any(tile in visited for tile in room.floor_tiles):
                return False

        self.corridor_tiles = [tile for tile in self.corridor_tiles if tile in visited]
        self.corridor_intersection_tiles = [tile for tile in self.corridor_intersection_tiles if tile in visited]

        return len(self.corridor_tiles) >= 30

    # =========================================================================
    # 2. SMART RULE-BASED SPAWNING (ZERO OVERLAP)
    # =========================================================================

    def _are_rect_tiles_free(self, tx, ty, w_tiles, h_tiles, room=None, allow_door_block=False):
        for dy in range(h_tiles):
            for dx in range(w_tiles):
                cx, cy = tx + dx, ty + dy
                if cx <= 0 or cx >= self.width_tiles - 1 or cy <= 0 or cy >= self.height_tiles - 1:
                    return False
                if self.grid[cy][cx] != 0:
                    return False
                if (cx, cy) not in self.reachable_tiles:
                    return False
                if (cx, cy) in self.occupied_tiles:
                    return False
                if not allow_door_block and (cx, cy) in self.door_block_tiles:
                    return False
                if room is not None:
                    bx, by, bw, bh = room.bounds[0]
                    if not (bx + 1 <= cx <= bx + bw - 2 and by + 1 <= cy <= by + bh - 2):
                        return False
        return True

    def _find_free_exit_tiles(self, tx, ty, w_tiles, h_tiles, room):
        bx, by, bw, bh = room.bounds[0]
        adjacent = []
        for dy in range(h_tiles):
            adjacent.append((tx - 1, ty + dy))
            adjacent.append((tx + w_tiles, ty + dy))
        for dx in range(w_tiles):
            adjacent.append((tx + dx, ty - 1))
            adjacent.append((tx + dx, ty + h_tiles))

        free = []
        for (ax, ay) in adjacent:
            if bx + 1 <= ax <= bx + bw - 2 and by + 1 <= ay <= by + bh - 2:
                if self.grid[ay][ax] == 0 and (ax, ay) in self.reachable_tiles and (ax, ay) not in self.occupied_tiles:
                    free.append((ax, ay))
        return free

    def get_strict_wall_position(self, room):
        """Return (px, py, wall_dir) on a free tile guaranteed to touch a wall, or (None, None, None)."""
        candidates = [(tx, ty) for (tx, ty, _) in room.wall_anchor_tiles]
        extras = [tile for tile in room.floor_tiles if tile not in set(candidates)]
        for margin in (16, 4):
            for group in (candidates, extras):
                items = list(group)
                random.shuffle(items)
                for (tx, ty) in items:
                    if (tx, ty) in self.occupied_tiles:
                        continue
                    w_dir = self._adjacent_wall_direction(tx, ty)
                    if w_dir is None:
                        continue
                    px = tx * TILE_SIZE
                    py = ty * TILE_SIZE
                    cand_rect = pygame.Rect(px, py, TILE_SIZE, TILE_SIZE)
                    if any(cand_rect.colliderect(r.inflate(margin, margin)) for r in self.occupied_rects):
                        continue
                    self._reserve_space(tx, ty, 1, 1, cand_rect, margin_px=12)
                    return px, py, w_dir
        return None, None, None

    def _adjacent_wall_direction(self, tx, ty):
        """Return ('up', 'down', 'left', or 'right') of an adjacent wall tile, or None."""
        checks = (
            ("up", 0, -1),
            ("down", 0, 1),
            ("left", -1, 0),
            ("right", 1, 0),
        )
        available = []
        for dir_name, dx, dy in checks:
            nx, ny = tx + dx, ty + dy
            if 0 <= nx < self.width_tiles and 0 <= ny < self.height_tiles:
                if self.grid[ny][nx] == 1:
                    available.append(dir_name)
        return available[0] if available else None

    def _reserve_space(self, tx, ty, w_tiles, h_tiles, rect_px, margin_px=24, extra_areas=None):
        for dy in range(h_tiles):
            for dx in range(w_tiles):
                self.occupied_tiles.add((tx + dx, ty + dy))
        block = rect_px.inflate(margin_px, margin_px)
        self.occupied_rects.append(block)
        if extra_areas is not None:
            extra_areas.append(block)

    def _get_safe_internal_position(self, room, width_tiles, height_tiles, occupied_areas=None, preference="any"):
        width_px = round(width_tiles * TILE_SIZE)
        height_px = round(height_tiles * TILE_SIZE)
        w_cells = max(1, math.ceil(width_tiles))
        h_cells = max(1, math.ceil(height_tiles))

        extra_areas = occupied_areas if occupied_areas is not None else []

        anchors = [(tx, ty) for (tx, ty, _) in room.wall_anchor_tiles]
        open_floor = [tile for tile in room.floor_tiles if tile not in set(anchors)]
        all_floor = list(room.floor_tiles)

        if preference == "wall":
            groups = [anchors, open_floor, all_floor]
        elif preference == "center":
            groups = [open_floor, anchors, all_floor]
        else:
            groups = [all_floor]

        for col_margin in (24, 6):
            for group in groups:
                candidates = list(group)
                random.shuffle(candidates)
                for (tx, ty) in candidates:
                    if not self._are_rect_tiles_free(tx, ty, w_cells, h_cells, room=room):
                        continue

                    if (w_cells > 1 or h_cells > 1) and not self._find_free_exit_tiles(tx, ty, w_cells, h_cells, room):
                        continue

                    px = tx * TILE_SIZE + (w_cells * TILE_SIZE - width_px) // 2
                    py = ty * TILE_SIZE + (h_cells * TILE_SIZE - height_px) // 2
                    cand_rect = pygame.Rect(px, py, width_px, height_px)

                    if any(cand_rect.colliderect(a) for a in self.occupied_rects):
                        continue
                    if extra_areas and any(cand_rect.colliderect(a) for a in extra_areas):
                        continue

                    self._reserve_space(tx, ty, w_cells, h_cells, cand_rect, margin_px=col_margin, extra_areas=occupied_areas)
                    return px, py

        bx, by, bw, bh = room.bounds[0]
        fallback_free = [
            (tx, ty)
            for ty in range(by + 1, by + bh - 1)
            for tx in range(bx + 1, bx + bw - 1)
            if self._are_rect_tiles_free(tx, ty, w_cells, h_cells, room=room, allow_door_block=True)
        ]
        if fallback_free:
            tx, ty = random.choice(fallback_free)
            px = tx * TILE_SIZE + (w_cells * TILE_SIZE - width_px) // 2
            py = ty * TILE_SIZE + (h_cells * TILE_SIZE - height_px) // 2
            cand_rect = pygame.Rect(px, py, width_px, height_px)
            self._reserve_space(tx, ty, w_cells, h_cells, cand_rect, margin_px=4, extra_areas=occupied_areas)
            return px, py

        return room.center_x * TILE_SIZE, room.center_y * TILE_SIZE

    def get_internal_position(self, room, width_tiles, height_tiles, occupied_areas=None, preference="any"):
        """Public helper used by night_manager.py."""
        return self._get_safe_internal_position(
            room, width_tiles, height_tiles,
            occupied_areas=occupied_areas,
            preference=preference,
        )

    def get_safe_corridor_position(self, width_tiles=0.5, height_tiles=0.5, avoid_point=None, min_dist_tiles=0):
        """Pick a verified reachable open corridor tile away from walls and doors."""
        width_px = round(width_tiles * TILE_SIZE)
        height_px = round(height_tiles * TILE_SIZE)

        candidates = [tile for tile in self.corridor_tiles if tile not in self.occupied_tiles]
        if not candidates:
            candidates = list(self.corridor_tiles)

        if avoid_point is not None and min_dist_tiles > 0:
            ex_t = avoid_point[0] / TILE_SIZE
            ey_t = avoid_point[1] / TILE_SIZE
            filtered = [
                tile for tile in candidates
                if math.hypot(tile[0] - ex_t, tile[1] - ey_t) >= min_dist_tiles
            ]
            if filtered:
                candidates = filtered

        random.shuffle(candidates)
        for (tx, ty) in candidates:
            px = tx * TILE_SIZE + (TILE_SIZE - width_px) // 2
            py = ty * TILE_SIZE + (TILE_SIZE - height_px) // 2
            cand_rect = pygame.Rect(px, py, width_px, height_px)
            if any(cand_rect.colliderect(a) for a in self.occupied_rects):
                continue
            self._reserve_space(tx, ty, 1, 1, cand_rect, margin_px=12)
            return px, py

        tx, ty = random.choice(self.corridor_tiles)
        return (
            tx * TILE_SIZE + (TILE_SIZE - width_px) // 2,
            ty * TILE_SIZE + (TILE_SIZE - height_px) // 2,
        )

    def _select_spread_rooms(self, candidates, count):
        """Select N rooms maximizing spatial spread across the facility."""
        if len(candidates) <= count:
            return list(candidates)

        chosen = [random.choice(candidates)]
        remaining = [r for r in candidates if r not in chosen]

        while len(chosen) < count and remaining:
            best = max(
                remaining,
                key=lambda r: min(
                    math.hypot(r.center_x - c.center_x, r.center_y - c.center_y)
                    for c in chosen
                ),
            )
            chosen.append(best)
            remaining.remove(best)

        return chosen

    def _name_corridor_quadrant(self, tx, ty):
        horiz = "WEST" if tx < self.width_tiles * 0.35 else ("EAST" if tx > self.width_tiles * 0.65 else "CENTRAL")
        vert = "NORTH" if ty < self.height_tiles * 0.4 else ("SOUTH" if ty > self.height_tiles * 0.6 else "MID")
        if vert == "MID":
            return f"{horiz} HALL"
        if horiz == "CENTRAL":
            return f"{vert} HALL"
        return f"{vert}-{horiz} HALL"

    def _place_elements(self):
        self.vents.clear()
        self.cameras.clear()
        self.interactables = [d for d in self.interactables if isinstance(d, Door)]

        for d in self.doors:
            self.occupied_rects.append(d.rect.inflate(48, 48))

        room_map = {r.module_id: r for r in self.rooms}
        non_spawn_rooms = [r for r in self.rooms if r.module_id != "A1"]

        # 1. Security Room (A1): Wall terminal, Flashlight, and Tablet
        r_a1 = room_map["A1"]
        tx, ty = self._get_safe_internal_position(r_a1, 2, 1, preference="wall")
        self.interactables.append(SecurityTerminal(tx, ty))

        lx, ly = self._get_safe_internal_position(r_a1, 0.5, 0.5, preference="center")
        self.interactables.append(InteractableObject(lx, ly, 0.5, 0.5, "FLASHLIGHT", COLOR_FLASHLIGHT, collectible=True))

        tab_x, tab_y = self._get_safe_internal_position(r_a1, 0.5, 0.5, preference="center")
        self.interactables.append(InteractableObject(tab_x, tab_y, 0.5, 0.5, "TABLET", COLOR_TABLET, collectible=True))

        # 2. Generator (in G1 against a wall)
        r_gen = room_map["G1"]
        gx, gy = self._get_safe_internal_position(r_gen, 2, 1, preference="wall")
        self.interactables.append(Generator(gx, gy))

        # 3. Ventilation Ducts (4 spread-out rooms)
        vent_rooms = self._select_spread_rooms(non_spawn_rooms, 4)
        letters = ["A", "B", "C", "D"]
        for i, r in enumerate(vent_rooms):
            vx, vy = self._get_safe_internal_position(r, 1, 1, preference="center")
            vent = VentilationDuct(vx, vy, letters[i])
            self.vents.append(vent)
            self.interactables.append(vent)

        for i in range(len(self.vents)):
            self.vents[i].next_vent = self.vents[(i + 1) % len(self.vents)]

        # 4. CCTV Cameras (4 distinct strategic wall-mounted points)
        c1_x, c1_y = self._get_safe_internal_position(r_gen, 1, 1, preference="wall")
        dir_c1 = self._adjacent_wall_direction(c1_x // TILE_SIZE, c1_y // TILE_SIZE)
        if dir_c1 is not None:
            cam1 = SurveillanceCamera(c1_x, c1_y, "1 (GENERATOR)", wall_dir=dir_c1)
            self.cameras.append(cam1)
            self.interactables.append(cam1)

        corridor_pool = [
            tile for tile in self.corridor_intersection_tiles
            if self._adjacent_wall_direction(tile[0], tile[1]) is not None
        ]
        if len(corridor_pool) < 2:
            corridor_pool = [
                tile for tile in self.corridor_tiles
                if self._adjacent_wall_direction(tile[0], tile[1]) is not None
            ]
        if corridor_pool:
            t_cam2 = random.choice(corridor_pool)
            t_cam3 = max(corridor_pool, key=lambda tile: math.hypot(tile[0] - t_cam2[0], tile[1] - t_cam2[1]))
            corridor_pairs = [(2, t_cam2)] if t_cam3 == t_cam2 else [(2, t_cam2), (3, t_cam3)]
            for cam_num, (cx_t, cy_t) in corridor_pairs:
                dir_c = self._adjacent_wall_direction(cx_t, cy_t)
                if dir_c is None:
                    continue
                cx_px, cy_px = cx_t * TILE_SIZE, cy_t * TILE_SIZE
                zone_label = self._name_corridor_quadrant(cx_t, cy_t)
                cam = SurveillanceCamera(cx_px, cy_px, f"{cam_num} ({zone_label})", wall_dir=dir_c)
                self.cameras.append(cam)
                self.interactables.append(cam)
                self._reserve_space(cx_t, cy_t, 1, 1, cam.rect, margin_px=24)

        other_rooms = [r for r in non_spawn_rooms if r != r_gen]
        other_rooms.sort(
            key=lambda r: math.hypot(r.center_x - r_gen.center_x, r.center_y - r_gen.center_y),
            reverse=True,
        )
        cam4_room = random.choice(other_rooms[:3])
        c4_x, c4_y = self._get_safe_internal_position(cam4_room, 1, 1, preference="wall")
        dir_c4 = self._adjacent_wall_direction(c4_x // TILE_SIZE, c4_y // TILE_SIZE)
        if dir_c4 is not None:
            cam4 = SurveillanceCamera(c4_x, c4_y, f"4 (SECTOR {cam4_room.module_id})", wall_dir=dir_c4)
            self.cameras.append(cam4)
            self.interactables.append(cam4)

        # 5. Lockers (3 spread rooms outside A1/G1 with guaranteed clear exit)
        locker_rooms = self._select_spread_rooms([r for r in non_spawn_rooms if r != r_gen], 3)
        for r in locker_rooms:
            ax, ay = self._get_safe_internal_position(r, 1, 2, preference="wall")
            tx_a, ty_a = ax // TILE_SIZE, ay // TILE_SIZE
            exits = self._find_free_exit_tiles(tx_a, ty_a, 1, 2, r)
            exit_pos = None
            if exits:
                stx, sty = exits[0]
                exit_pos = (stx * TILE_SIZE + TILE_SIZE // 2, sty * TILE_SIZE + TILE_SIZE // 2)
            self.interactables.append(Locker(ax, ay, exit_pos=exit_pos))

        # 6. Gas Mask and Padlock in distinct rooms
        item_candidates = list(non_spawn_rooms)
        item_candidates.sort(key=lambda r: math.hypot(r.center_x - r_a1.center_x, r.center_y - r_a1.center_y))
        mid_start = max(0, len(item_candidates) // 4)
        mid_end = max(mid_start + 1, (len(item_candidates) * 3) // 4)
        mask_room = random.choice(item_candidates[mid_start:mid_end])
        mx, my = self._get_safe_internal_position(mask_room, 0.5, 0.5, preference="center")
        self.interactables.append(InteractableObject(mx, my, 0.5, 0.5, "GAS_MASK", COLOR_MASK, collectible=True))

        padlock_room = random.choice([r for r in non_spawn_rooms if r != mask_room])
        pad_x, pad_y = self._get_safe_internal_position(padlock_room, 0.5, 0.5, preference="center")
        self.interactables.append(InteractableObject(pad_x, pad_y, 0.5, 0.5, "PADLOCK", COLOR_PADLOCK, collectible=True))

        # 7. Tactical Radar (distinct room outside A1)
        radar_rooms = [r for r in non_spawn_rooms if r not in (mask_room, padlock_room)]
        radar_room = random.choice(radar_rooms if radar_rooms else non_spawn_rooms)
        rad_x, rad_y = self._get_safe_internal_position(radar_room, 0.5, 0.5, preference="center")
        self.interactables.append(InteractableObject(rad_x, rad_y, 0.5, 0.5, "RADAR", COLOR_RADAR, collectible=True))

    def find_safe_drop_position(self, center_pos, width_px, height_px):
        """Find a free floor spot near center_pos that does not collide with walls or fixed objects."""
        blockers = [
            obj.rect.inflate(14, 14)
            for obj in self.interactables
            if not getattr(obj, "collectible", False)
        ]
        cx, cy = center_pos

        radii = (0, 34, 48, 64, 84)
        directions = (
            (1, 0), (-1, 0), (0, 1), (0, -1),
            (0.71, 0.71), (-0.71, 0.71), (0.71, -0.71), (-0.71, -0.71),
        )
        for radius in radii:
            offsets = [(0, 0)] if radius == 0 else [(int(dx * radius), int(dy * radius)) for dx, dy in directions]
            for ox, oy in offsets:
                px = int(cx + ox - width_px // 2)
                py = int(cy + oy - height_px // 2)
                cand = pygame.Rect(px, py, width_px, height_px)
                tx = cand.centerx // TILE_SIZE
                ty = cand.centery // TILE_SIZE
                if not (1 <= tx < self.width_tiles - 1 and 1 <= ty < self.height_tiles - 1):
                    continue
                if self.grid[ty][tx] != 0:
                    continue
                if any(cand.colliderect(p) for p in self.get_nearby_obstacles(cand)):
                    continue
                if any(cand.colliderect(b) for b in blockers):
                    continue
                return cand.center
        return (int(cx), int(cy))

    def get_nearby_corridor_position(self, ref_pos, width_tiles=0.5, height_tiles=0.5, min_dist_tiles=4.0, max_dist_tiles=10.0):
        """Pick an open corridor near the player (neither adjacent nor across the entire map)."""
        width_px = round(width_tiles * TILE_SIZE)
        height_px = round(height_tiles * TILE_SIZE)
        rx = ref_pos[0] / TILE_SIZE
        ry = ref_pos[1] / TILE_SIZE

        candidates = [
            tile for tile in self.corridor_tiles
            if tile not in self.occupied_tiles
            and min_dist_tiles <= math.hypot(tile[0] - rx, tile[1] - ry) <= max_dist_tiles
        ]
        if not candidates:
            candidates = sorted(
                [tile for tile in self.corridor_tiles if math.hypot(tile[0] - rx, tile[1] - ry) >= 3.0],
                key=lambda tile: math.hypot(tile[0] - rx, tile[1] - ry),
            )[:12]
        if not candidates:
            return self.get_safe_corridor_position(width_tiles, height_tiles)

        random.shuffle(candidates)
        for (tx, ty) in candidates:
            px = tx * TILE_SIZE + (TILE_SIZE - width_px) // 2
            py = ty * TILE_SIZE + (TILE_SIZE - height_px) // 2
            cand_rect = pygame.Rect(px, py, width_px, height_px)
            if any(cand_rect.colliderect(a) for a in self.occupied_rects):
                continue
            self._reserve_space(tx, ty, 1, 1, cand_rect, margin_px=10)
            return px, py

        tx, ty = candidates[0]
        return (
            tx * TILE_SIZE + (TILE_SIZE - width_px) // 2,
            ty * TILE_SIZE + (TILE_SIZE - height_px) // 2,
        )

    def break_specific_vent(self, chosen_vent, player_pos=None):
        if chosen_vent is None or chosen_vent.broken:
            return None
        chosen_vent.break_vent()
        if player_pos is not None:
            kx, ky = self.get_nearby_corridor_position(player_pos, 0.5, 0.5, min_dist_tiles=4.0, max_dist_tiles=10.0)
        else:
            kx, ky = self.get_safe_corridor_position(
                0.5, 0.5,
                avoid_point=chosen_vent.rect.center,
                min_dist_tiles=6,
            )
        kit = InteractableObject(kx, ky, 0.5, 0.5, "REPAIR_KIT", COLOR_REPAIR_KIT, collectible=True)
        self.interactables.append(kit)
        self._obj_room_cache[id(kit)] = None
        return chosen_vent.identifier

    def break_random_vent(self, player_pos=None):
        working_vents = [v for v in self.vents if not v.broken]
        if not working_vents:
            return None
        return self.break_specific_vent(random.choice(working_vents), player_pos=player_pos)

    def break_specific_camera(self, chosen_cam):
        if chosen_cam is None or chosen_cam.broken:
            return None
        chosen_cam.break_camera()
        fx, fy = self.get_safe_corridor_position(
            0.5, 0.5,
            avoid_point=chosen_cam.rect.center,
            min_dist_tiles=6,
        )
        fuse = InteractableObject(fx, fy, 0.5, 0.5, "CAMERA_FUSE", COLOR_FUSE, collectible=True)
        self.interactables.append(fuse)
        self._obj_room_cache[id(fuse)] = None
        return chosen_cam.identifier

    def break_random_camera(self):
        working_cams = [c for c in self.cameras if not c.broken]
        if not working_cams:
            return None
        return self.break_specific_camera(random.choice(working_cams))

    def all_vents_operational(self):
        return all(not vent.broken for vent in self.vents)

    # =========================================================================
    # 3. FAST SPATIAL QUERIES & COLLISION / RENDERING OPTIMIZATION
    # =========================================================================

    def get_current_room(self, pos):
        """O(1) tile-indexed room lookup."""
        tx = int(pos[0] // TILE_SIZE)
        ty = int(pos[1] // TILE_SIZE)
        return self._tile_to_room.get((tx, ty), None)

    def invalidate_interactables_cache(self):
        """Rebuild precomputed room ownership map for interactables."""
        self._obj_room_cache.clear()
        for obj in self.interactables:
            if not isinstance(obj, Door):
                self._obj_room_cache[id(obj)] = self.get_current_room(obj.rect.center)

    def register_dynamic_interactable(self, obj):
        """Update room cache for a newly dropped or spawned item."""
        self._obj_room_cache[id(obj)] = self.get_current_room(obj.rect.center)

    def get_all_obstacles(self):
        obstacles = list(self.walls)
        for d in self.doors:
            if not d.open:
                obstacles.append(d.rect)
        return obstacles

    def get_nearby_obstacles(self, target_rect):
        """O(1) local spatial query for movement physics (Player / Entity)."""
        min_tx = max(0, (target_rect.left // TILE_SIZE) - 1)
        max_tx = min(self.width_tiles - 1, (target_rect.right // TILE_SIZE) + 1)
        min_ty = max(0, (target_rect.top // TILE_SIZE) - 1)
        max_ty = min(self.height_tiles - 1, (target_rect.bottom // TILE_SIZE) + 1)

        obstacles = []
        grid = self.grid
        tile_rects = self._tile_rect_cache

        for ty in range(min_ty, max_ty + 1):
            row = grid[ty]
            for tx in range(min_tx, max_tx + 1):
                if row[tx] == 1:
                    obstacles.append(tile_rects[(tx, ty)])

        search_area = target_rect.inflate(TILE_SIZE * 2, TILE_SIZE * 2)
        for d in self.doors:
            if not d.open and search_area.colliderect(d.rect):
                obstacles.append(d.rect)

        return obstacles

    def _build_walls_and_render_static(self):
        surf = pygame.Surface((self.total_width, self.total_height))
        if pygame.display.get_surface() is not None:
            surf = surf.convert()
        surf.fill(COLOR_FLOOR)

        # Render industrial concrete floor tiles with deterministic 90-degree rotations + 1x3 hazard strips
        floor_base = SpriteManager.get_structure_sprite("chao_base.png")
        floor_vars = [SpriteManager.get_structure_sprite(f"chao_var_{i}.png") for i in range(1, 8)]
        floor_vars = [f for f in floor_vars if f is not None]
        floor_faixa = SpriteManager.get_structure_sprite("chao_faixa.png")

        if floor_base is not None:
            base_rots = [pygame.transform.rotate(floor_base, a) for a in (0, 90, 180, 270)]
            vars_rots = [[pygame.transform.rotate(fv, a) for a in (0, 90, 180, 270)] for fv in floor_vars]

            hazard_strips = {}
            if floor_faixa is not None:
                faixa_h = floor_faixa
                faixa_v = pygame.transform.rotate(floor_faixa, 90)
                for door in self.doors:
                    dx = door.rect.x // TILE_SIZE
                    dy = door.rect.y // TILE_SIZE
                    if door.orientation == "horizontal":
                        for oy in (-1, 1):
                            ty = dy + oy
                            if 0 <= ty < self.height_tiles and 1 <= dx < self.width_tiles - 1:
                                if all(self.grid[ty][dx + ox] == 0 for ox in (-1, 0, 1)):
                                    for ox in (-1, 0, 1):
                                        hazard_strips.setdefault((dx + ox, ty), faixa_h)
                                    break
                    else:
                        for ox in (-1, 1):
                            tx = dx + ox
                            if 0 <= tx < self.width_tiles and 1 <= dy < self.height_tiles - 1:
                                if all(self.grid[dy + oy][tx] == 0 for oy in (-1, 0, 1)):
                                    for oy in (-1, 0, 1):
                                        hazard_strips.setdefault((tx, dy + oy), faixa_v)
                                    break

            for y in range(self.height_tiles):
                row = self.grid[y]
                for x in range(self.width_tiles):
                    if row[x] == 0:
                        px, py = x * TILE_SIZE, y * TILE_SIZE
                        if (x, y) in hazard_strips:
                            surf.blit(hazard_strips[(x, y)], (px, py))
                        else:
                            fh = ((x * 2654435761) ^ (y * 2246822519)) & 0xFFFFFFFF
                            rot_idx = (fh >> 8) & 3
                            if vars_rots and (fh % 100) >= 82:
                                tile_surf = vars_rots[(fh // 100) % len(vars_rots)][rot_idx]
                            else:
                                tile_surf = base_rots[rot_idx]
                            surf.blit(tile_surf, (px, py))

        self.walls.clear()
        self._tile_rect_cache.clear()

        def _load_wall_set(base_name, var_prefix):
            b = SpriteManager.get_structure_sprite(base_name)
            vs = [SpriteManager.get_structure_sprite(f"{var_prefix}_{i}.png") for i in range(1, 9)]
            return b, [v for v in vs if v is not None]

        wall_base, wall_vars = _load_wall_set("parede_base.png", "parede_var")
        wall_top_base, wall_top_vars = _load_wall_set("parede_top_base.png", "parede_top_var")
        wall_v_base, wall_v_vars = _load_wall_set("parede_v_base.png", "parede_v_var")
        wall_vr_base, wall_vr_vars = _load_wall_set("parede_v_right_base.png", "parede_v_right_var")

        corner_se = SpriteManager.get_structure_sprite("parede_canto_se.png")
        corner_sd = SpriteManager.get_structure_sprite("parede_canto_sd.png")
        corner_ie = SpriteManager.get_structure_sprite("parede_canto_ie.png")
        corner_id = SpriteManager.get_structure_sprite("parede_canto_id.png")

        jamb_h_esq = SpriteManager.get_structure_sprite("batente_h_esq.png")
        jamb_h_dir = SpriteManager.get_structure_sprite("batente_h_dir.png")
        jamb_ht_esq = SpriteManager.get_structure_sprite("batente_h_top_esq.png")
        jamb_ht_dir = SpriteManager.get_structure_sprite("batente_h_top_dir.png")
        jamb_v_topo = SpriteManager.get_structure_sprite("batente_v_topo.png")
        jamb_v_base = SpriteManager.get_structure_sprite("batente_v_base.png")
        jamb_vr_topo = SpriteManager.get_structure_sprite("batente_v_r_topo.png")
        jamb_vr_base = SpriteManager.get_structure_sprite("batente_v_r_base.png")

        # Identify which face of a room each perimeter tile belongs to so the inner rail faces inward
        room_side = {}
        for rm in self.rooms:
            for (bx, by, bw, bh) in rm.bounds:
                for x in range(bx + 1, bx + bw - 1):
                    room_side.setdefault((x, by), "top")
                    room_side.setdefault((x, by + bh - 1), "bot")
                for y in range(by + 1, by + bh - 1):
                    room_side.setdefault((bx, y), "left")
                    room_side.setdefault((bx + bw - 1, y), "right")

        door_jambs = {}
        for door in self.doors:
            dx = door.rect.x // TILE_SIZE
            dy = door.rect.y // TILE_SIZE
            if door.orientation == "horizontal":
                on_top = room_side.get((dx - 1, dy)) == "top" or room_side.get((dx + 1, dy)) == "top"
                jl = jamb_ht_esq if (on_top and jamb_ht_esq is not None) else jamb_h_esq
                jr = jamb_ht_dir if (on_top and jamb_ht_dir is not None) else jamb_h_dir
                if jl is not None:
                    door_jambs[(dx - 1, dy)] = jl
                if jr is not None:
                    door_jambs[(dx + 1, dy)] = jr
            else:
                on_right = room_side.get((dx, dy - 1)) == "right" or room_side.get((dx, dy + 1)) == "right"
                jt = jamb_vr_topo if (on_right and jamb_vr_topo is not None) else jamb_v_topo
                jb = jamb_vr_base if (on_right and jamb_vr_base is not None) else jamb_v_base
                if jt is not None:
                    door_jambs[(dx, dy - 1)] = jt
                if jb is not None:
                    door_jambs[(dx, dy + 1)] = jb

        for y in range(self.height_tiles):
            row = self.grid[y]
            run_start = None
            for x in range(self.width_tiles):
                if row[x] == 1:
                    px = x * TILE_SIZE
                    py = y * TILE_SIZE
                    block = pygame.Rect(px, py, TILE_SIZE, TILE_SIZE)
                    self._tile_rect_cache[(x, y)] = block
                    has_left = x > 0 and row[x - 1] == 1
                    has_right = x + 1 < self.width_tiles and row[x + 1] == 1
                    has_up = y > 0 and self.grid[y - 1][x] == 1
                    has_down = y + 1 < self.height_tiles and self.grid[y + 1][x] == 1
                    is_vertical = (has_up or has_down) and not (has_left or has_right)

                    jamb_surf = door_jambs.get((x, y))
                    corner_surf = None
                    if jamb_surf is None:
                        if not has_left and not has_up and has_right and has_down:
                            corner_surf = corner_se
                        elif not has_right and not has_up and has_left and has_down:
                            corner_surf = corner_sd
                        elif not has_left and not has_down and has_right and has_up:
                            corner_surf = corner_ie
                        elif not has_right and not has_down and has_left and has_up:
                            corner_surf = corner_id

                    side = room_side.get((x, y))
                    if side is None:
                        if is_vertical:
                            if x + 1 < self.width_tiles and row[x + 1] == 0:
                                side = "left"
                            elif x > 0 and row[x - 1] == 0:
                                side = "right"
                        else:
                            if y + 1 < self.height_tiles and self.grid[y + 1][x] == 0:
                                side = "top"
                            elif y > 0 and self.grid[y - 1][x] == 0:
                                side = "bot"

                    if jamb_surf is not None:
                        surf.blit(jamb_surf, (px, py))
                    elif corner_surf is not None:
                        surf.blit(corner_surf, (px, py))
                    elif is_vertical and wall_v_base is not None:
                        b_use, v_use = (wall_vr_base, wall_vr_vars) if (side == "right" and wall_vr_base is not None) else (wall_v_base, wall_v_vars)
                        h = ((x * 73856093) ^ (y * 19349663)) & 0xFFFFFFFF
                        if v_use and (h % 100) >= 75:
                            tile_surf = v_use[(h // 100) % len(v_use)]
                        else:
                            tile_surf = b_use
                        surf.blit(tile_surf, (px, py))
                    elif wall_base is not None:
                        b_use, v_use = (wall_top_base, wall_top_vars) if (side == "top" and wall_top_base is not None) else (wall_base, wall_vars)
                        h = ((x * 73856093) ^ (y * 19349663)) & 0xFFFFFFFF
                        if v_use and (h % 100) >= 75:
                            tile_surf = v_use[(h // 100) % len(v_use)]
                        else:
                            tile_surf = b_use
                        surf.blit(tile_surf, (px, py))
                    else:
                        pygame.draw.rect(surf, COLOR_WALL, block)
                        pygame.draw.rect(surf, COLOR_WALL_BORDER, block, width=2)
                    if run_start is None:
                        run_start = x
                else:
                    if run_start is not None:
                        self.walls.append(pygame.Rect(
                            run_start * TILE_SIZE,
                            y * TILE_SIZE,
                            (x - run_start) * TILE_SIZE,
                            TILE_SIZE,
                        ))
                        run_start = None
            if run_start is not None:
                self.walls.append(pygame.Rect(
                    run_start * TILE_SIZE,
                    y * TILE_SIZE,
                    (self.width_tiles - run_start) * TILE_SIZE,
                    TILE_SIZE,
                ))

        self.static_surface = surf

    def draw(self, surface, camera_offset, current_room):
        cam_x, cam_y = camera_offset
        screen_w, screen_h = surface.get_size()

        view_x = max(0, -cam_x)
        view_y = max(0, -cam_y)
        dest_x = max(0, cam_x)
        dest_y = max(0, cam_y)
        area_w = min(screen_w - dest_x, self.total_width - view_x)
        area_h = min(screen_h - dest_y, self.total_height - view_y)

        if area_w > 0 and area_h > 0:
            surface.blit(
                self.static_surface,
                (dest_x, dest_y),
                area=pygame.Rect(view_x, view_y, area_w, area_h),
            )

        vis_rect = pygame.Rect(-cam_x - 64, -cam_y - 64, screen_w + 128, screen_h + 128)
        room_cache = self._obj_room_cache

        for obj in self.interactables:
            if not vis_rect.colliderect(obj.rect):
                continue

            if isinstance(obj, Door):
                obj.draw(surface, camera_offset)
                continue

            obj_id = id(obj)
            if obj_id in room_cache:
                obj_room = room_cache[obj_id]
            else:
                obj_room = self.get_current_room(obj.rect.center)
                room_cache[obj_id] = obj_room

            if current_room is not None:
                if obj_room != current_room:
                    continue
            else:
                if obj_room is not None:
                    continue

            obj.draw(surface, camera_offset)
