import math
import random
from collections import deque


class VolatileAgent:
    """Volatile AI (Online MLP Neural Network 8 -> 6 -> 6 + Short-Term Sensory Memory).
    - Learns in real time during the player's current life.
    - NEVER receives player GPS coordinates: strictly operates on sight, sound, and deduced habits.
    - When it captures the player, transfers learning to GlobalAgent and resets.
    """

    INPUT_NAMES = (
        "SIGHT",     # 0: Sees player or flashlight cone
        "SOUND",     # 1: Intensity/freshness of heard noise
        "TRAIL",     # 2: Recent memory of last spatial clue
        "OUTAGE",    # 3: Generator off (darkness)
        "HAB_LGT",   # 4: Learned habit of sprinting/flashlight
        "HAB_G1",    # 5: Learned habit of Generator camping (>5s)
        "HAB_VNT",   # 6: Learned habit of vents/CCTV
        "SEARCH",    # 7: Search pressure (time without contact)
    )

    OUTPUT_NAMES = (
        "HUNT SIGHT",       # 0: Chase target or source of light cone
        "TRACK SOUND",      # 1: Move to the origin of a heard noise
        "GUARD GENERATOR",  # 2: Inspect / ambush Generator room (G1)
        "CUT ROUTE",        # 3: Intercept vent / intersection (can use vents!)
        "SET TRAP",         # 4: Fake sound lure to herd player or sabotage gear
        "SEARCH MAP",       # 5: Patrol unchecked rooms
    )

    N_IN = 8
    N_HID = 6
    N_OUT = 6

    def __init__(self, global_agent=None):
        self.recent_moves = deque(maxlen=5)
        self.recent_sounds_log = deque(maxlen=4)
        self.reset(global_agent)

    def reset(self, global_agent=None):
        """Clear volatile memory and initialize the neural network (assisted by Global AI if present)."""
        self.training_steps = 0
        self.last_reward = 0.0
        self.cumulative_reward = 0.0
        self.global_acceleration = global_agent.acceleration_factor if global_agent else 1.0
        self.learning_rate = 0.055 * min(1.8, self.global_acceleration)

        # Beliefs about player style (start low; Global AI gives an initial prior boost)
        if global_agent and global_agent.created:
            hp = global_agent.habit_priors
            self.beliefs = {
                "sprint_light": round(hp.get("sprint_light", 0.15) * 0.45, 3),
                "camping_g1": round(hp.get("camping_g1", 0.10) * 0.45, 3),
                "vents_cctv": round(hp.get("vents_cctv", 0.10) * 0.45, 3),
                "flees_sound": round(hp.get("flees_sound", 0.18) * 0.55, 3),
            }
        else:
            self.beliefs = {
                "sprint_light": 0.10,
                "camping_g1": 0.08,
                "vents_cctv": 0.08,
                "flees_sound": 0.12,
            }

        # Strict sensory state (zero omniscience)
        self.vision_state = "Nothing in sight"
        self.vision_level = 0.0         # 1.0 = sees player, 0.72 = sees flashlight cone, 0.0 = nothing
        self.sound_level = 0.0          # decays over time
        self.last_sound_desc = "Silence"
        self.last_sound_sector = "?"

        self.last_clue_pos = None       # (x, y) where last SEEN or HEARD
        self.last_clue_sector = None
        self.last_clue_reason = "No clues yet"
        self.clue_age = 999.0
        self.time_without_contact = 0.0
        self.remaining_local_searches = 0

        self.inspected_sectors = {}     # module_id: timestamp of monster's last physical visit
        self.observed_routes = {}       # sector: suspicion weight

        self.recent_moves.clear()
        self.recent_sounds_log.clear()

        # Live activations for rendering the Neural Network graph in [F2]
        self.current_inputs = [0.0] * self.N_IN
        self.current_hidden = [0.0] * self.N_HID
        self.current_probs = [1.0 / self.N_OUT] * self.N_OUT
        self.current_action_idx = 5
        self.current_action_name = self.OUTPUT_NAMES[5]
        self.current_target_desc = "Starting sweep"

        self._init_weights(global_agent)
        self.record_move("Volatile memory started -> SEARCH")

    def _init_weights(self, global_agent):
        """Initialize synapses W1 (6x8) and W2 (6x6) with basic sensory instincts
        (sight -> hunt, sound -> track, no clue -> search) plus light noise,
        blending in Global AI priors if already created.
        """
        self.w1 = [[random.uniform(-0.22, 0.22) for _ in range(self.N_IN)] for _ in range(self.N_HID)]
        self.b1 = [0.0 for _ in range(self.N_HID)]
        self.w2 = [[random.uniform(-0.18, 0.18) for _ in range(self.N_HID)] for _ in range(self.N_OUT)]
        self.b2 = [-0.15, -0.10, -0.25, -0.25, -0.22, 0.20]

        # Minimal biological instincts in hidden neurons H0..H5:
        # H0 responds strongly to SIGHT -> excites HUNT SIGHT (output 0)
        self.w1[0][0] = 1.85
        self.w2[0][0] = 2.10
        # H1 responds strongly to SOUND -> excites TRACK SOUND (output 1)
        self.w1[1][1] = 1.75
        self.w2[1][1] = 1.95
        # H2 responds to OUTAGE + HAB_G1 -> excites GUARD GENERATOR (output 2)
        self.w1[2][3] = 0.85
        self.w1[2][5] = 1.35
        self.w2[2][2] = 1.55
        # H3 responds to TRAIL + HAB_VNT + HAB_LGT -> excites CUT ROUTE (output 3) and SET TRAP (4)
        self.w1[3][2] = 0.90
        self.w1[3][4] = 0.75
        self.w1[3][6] = 1.30
        self.w2[3][3] = 1.50
        self.w2[4][3] = 0.70
        # H4 responds to SEARCH pressure -> excites SEARCH MAP (output 5)
        self.w1[4][7] = 1.40
        self.w2[5][4] = 1.35
        # H5 strategic integrator neuron -> excites SET TRAP (output 4)
        self.w1[5][4] = 0.55
        self.w1[5][5] = 0.50
        self.w1[5][6] = 0.65
        self.w2[4][5] = 1.30

        # Transfer Learning from Global Memory (if already created)
        if global_agent and global_agent.created and global_agent.weights_w1 is not None and len(global_agent.weights_w2) == self.N_OUT:
            prior_weight = min(0.65, 0.35 + 0.08 * global_agent.learned_generations)
            for h in range(self.N_HID):
                self.b1[h] = (1 - prior_weight) * self.b1[h] + prior_weight * global_agent.weights_b1[h]
                for i in range(self.N_IN):
                    self.w1[h][i] = (1 - prior_weight) * self.w1[h][i] + prior_weight * global_agent.weights_w1[h][i]
            for o in range(self.N_OUT):
                self.b2[o] = (1 - prior_weight) * self.b2[o] + prior_weight * global_agent.weights_b2[o]
                for h in range(self.N_HID):
                    self.w2[o][h] = (1 - prior_weight) * self.w2[o][h] + prior_weight * global_agent.weights_w2[o][h]

    def record_move(self, text):
        if self.recent_moves and self.recent_moves[0] == text:
            return
        self.recent_moves.appendleft(text)

    # =========================================================================
    # PERCEPTION & HABIT ASSIMILATION (ZERO POSITION CHEATING)
    # =========================================================================

    def register_visual_stimulus(self, vision_type, target_pos, sector_name, dt=0.016):
        """vision_type: 'PLAYER', 'FLASHLIGHT', or None."""
        if vision_type == "PLAYER":
            self.vision_level = 1.0
            self.vision_state = f"SEES PLAYER ({sector_name})"
            self.last_clue_pos = target_pos
            self.last_clue_sector = sector_name
            self.last_clue_reason = f"Spotted player in {sector_name}"
            self.clue_age = 0.0
            self.time_without_contact = 0.0
            self.remaining_local_searches = 3
        elif vision_type == "FLASHLIGHT":
            self.vision_level = max(self.vision_level, 0.72)
            self.vision_state = f"SEES LIGHT CONE ({sector_name})"
            self.last_clue_pos = target_pos
            self.last_clue_sector = sector_name
            self.last_clue_reason = f"Flashlight beam in {sector_name}"
            self.clue_age = 0.0
            self.time_without_contact = 0.0
            self.remaining_local_searches = max(self.remaining_local_searches, 2)
            self._reinforce_belief("sprint_light", 0.04)
        else:
            # Smooth real-time decay (~2.2s active visual memory after turning a corner)
            self.vision_level = max(0.0, self.vision_level - 0.45 * dt)
            if self.vision_level < 0.05:
                self.vision_level = 0.0
                self.vision_state = "Darkness / No visual target"
            elif self.vision_level > 0.05:
                self.vision_state = f"Lost sight ({self.last_clue_sector})"

    def register_auditory_stimulus(self, wave, perceived_strength, sector_name):
        """Process a noise that physically reached the monster's ears."""
        if perceived_strength >= self.sound_level * 0.80 or wave.global_echo:
            self.sound_level = min(1.0, max(self.sound_level, perceived_strength))
            self.last_sound_desc = wave.description
            self.last_sound_sector = sector_name
            self.last_clue_pos = (wave.x, wave.y)
            self.last_clue_sector = sector_name
            self.last_clue_reason = f"Heard {wave.description} ({sector_name})"
            self.clue_age = 0.0
            self.time_without_contact = 0.0
            self.remaining_local_searches = max(self.remaining_local_searches, 2)

        summary = f"{wave.description[:18]} [{sector_name}]"
        if not self.recent_sounds_log or self.recent_sounds_log[0] != summary:
            self.recent_sounds_log.appendleft(summary)

        # Connect the dots: heard sound types teach player habits
        if wave.sound_type in ("STEP_SPRINT", "FLASHLIGHT", "FLASHLIGHT_ON", "FLASHLIGHT_OFF", "DOOR_FORCE"):
            self._reinforce_belief("sprint_light", 0.055)
        elif wave.sound_type in ("GENERATOR_FAIL", "GENERATOR_ON"):
            self._reinforce_belief("camping_g1", 0.065)
        elif wave.sound_type in ("VENT_ENTER", "VENT_EXIT"):
            self._reinforce_belief("vents_cctv", 0.095)

        if sector_name and sector_name != "?":
            self.observed_routes[sector_name] = self.observed_routes.get(sector_name, 0.0) + perceived_strength

    def register_grunt_reaction(self, player_fled):
        """Learn whether the player tends to flee when hearing the monster."""
        if player_fled:
            self._reinforce_belief("flees_sound", 0.20)
        else:
            self.beliefs["flees_sound"] = round(max(0.05, self.beliefs["flees_sound"] - 0.05), 3)

    def _reinforce_belief(self, key, base_gain):
        gain = base_gain * self.global_acceleration
        self.beliefs[key] = round(min(1.0, self.beliefs[key] + gain), 3)

    def assimilate_behavioral_telemetry(self, dt, telemetry):
        """Gradually absorb abstract statistical tendencies from telemetry
        (rate accelerated by Global AI), NEVER player coordinates.
        """
        if telemetry is None:
            return
        feats = telemetry.get_feature_vector()
        rate = 0.035 * self.global_acceleration * dt

        target_light = min(1.0, feats["sprint_rate"] * 0.8 + feats["flashlight_rate"] * 0.6)
        target_g1 = min(1.0, feats["g1_camping_rate"] * 0.7 + feats["camping_5s_score"] * 0.9)
        target_vent = min(1.0, feats["vent_frequency"] * 0.8 + feats["cctv_rate"] * 0.7)

        self.beliefs["sprint_light"] = round(self.beliefs["sprint_light"] + (target_light - self.beliefs["sprint_light"]) * rate, 4)
        self.beliefs["camping_g1"] = round(self.beliefs["camping_g1"] + (target_g1 - self.beliefs["camping_g1"]) * rate, 4)
        self.beliefs["vents_cctv"] = round(self.beliefs["vents_cctv"] + (target_vent - self.beliefs["vents_cctv"]) * rate, 4)

    def update_memory_timers(self, dt):
        self.sound_level = max(0.0, self.sound_level - 0.16 * dt)
        if self.sound_level < 0.03:
            self.sound_level = 0.0
            self.last_sound_desc = "Silence"
        self.clue_age += dt
        self.time_without_contact += dt

    # =========================================================================
    # FORWARD INFERENCE (MLP 8 -> 6 -> 6) & ONLINE BACKPROPAGATION
    # =========================================================================

    def decide_action(self, power_on, can_set_trap=False):
        """Run a forward pass through the Neural Network and return the chosen action index."""
        trail_freshness = max(0.0, 1.0 - (self.clue_age / 14.0)) if self.last_clue_pos else 0.0
        outage = 0.0 if power_on else 1.0
        search_pressure = min(1.0, self.time_without_contact / 25.0)

        x = [
            round(self.vision_level, 3),
            round(self.sound_level, 3),
            round(trail_freshness, 3),
            outage,
            round(self.beliefs["sprint_light"], 3),
            round(self.beliefs["camping_g1"], 3),
            round(self.beliefs["vents_cctv"], 3),
            round(search_pressure, 3),
        ]
        self.current_inputs = x

        # Hidden layer (tanh)
        h_out = []
        for h in range(self.N_HID):
            total = self.b1[h]
            weights_h = self.w1[h]
            for i in range(self.N_IN):
                total += weights_h[i] * x[i]
            h_out.append(math.tanh(total))
        self.current_hidden = h_out

        # Output layer (logits + physical plausibility masks)
        logits = []
        for o in range(self.N_OUT):
            total = self.b2[o]
            weights_o = self.w2[o]
            for h in range(self.N_HID):
                total += weights_o[h] * h_out[h]
            logits.append(total)

        # Cannot HUNT SIGHT without sight, nor TRACK SOUND in total silence
        if self.vision_level <= 0.08:
            logits[0] -= 3.5
        else:
            logits[0] += 1.4 + 1.8 * self.vision_level

        if self.sound_level <= 0.06:
            logits[1] -= 2.8
        else:
            logits[1] += 1.3

        # If sight was just lost (fresh trail), prioritize local area search over wandering away
        if trail_freshness > 0.20 and self.vision_level <= 0.08:
            logits[3] += 1.35 * trail_freshness
            logits[5] -= 1.80 * trail_freshness

        # Output 4 gating (SET TRAP: Sound Lure + Flank / Sabotage)
        if not can_set_trap or self.vision_level > 0.35:
            logits[4] -= 3.5
        else:
            logits[4] += 1.6 * self.beliefs.get("flees_sound", 0.12) + 0.6 * trail_freshness

        # Numerically stable Softmax
        max_l = max(logits)
        exps = [math.exp(l - max_l) for l in logits]
        sum_exp = sum(exps)
        probs = [e / sum_exp for e in exps]
        self.current_probs = probs

        # Pick dominant intent (with mild stochastic exploration when uncertain)
        best_idx = max(range(self.N_OUT), key=lambda idx: probs[idx])
        if probs[best_idx] < 0.42 and random.random() < 0.20:
            best_idx = random.choices(range(self.N_OUT), weights=probs, k=1)[0]

        self.current_action_idx = best_idx
        self.current_action_name = self.OUTPUT_NAMES[best_idx]
        return best_idx

    def learn_from_outcome(self, reward):
        """Online Backpropagation (lightweight Policy Gradient):
        Reinforces synapses for the current action if reward > 0 (found clue/saw/heard player),
        or weakens them if reward < 0 (wasted time in empty/cold sector).
        """
        r = max(-1.0, min(1.0, float(reward)))
        if abs(r) < 0.01:
            return

        self.training_steps += 1
        self.last_reward = round(r, 2)
        self.cumulative_reward = round(self.cumulative_reward + r, 2)

        lr = self.learning_rate
        action = self.current_action_idx
        probs = self.current_probs
        h_out = self.current_hidden
        x = self.current_inputs

        # Output gradient: dJ/dz_o = r * (1_{o == action} - p_o)
        grad_out = [r * ((1.0 if o == action else 0.0) - probs[o]) for o in range(self.N_OUT)]

        # Backpropagate to hidden layer before mutating w2
        grad_hid = [0.0] * self.N_HID
        for h in range(self.N_HID):
            err_sum = 0.0
            for o in range(self.N_OUT):
                err_sum += grad_out[o] * self.w2[o][h]
            deriv_tanh = 1.0 - (h_out[h] * h_out[h])
            grad_hid[h] = err_sum * deriv_tanh

        # Update W2 and b2 with safety clipping [-3.2, 3.2]
        for o in range(self.N_OUT):
            self.b2[o] = max(-2.5, min(2.5, self.b2[o] + lr * grad_out[o]))
            for h in range(self.N_HID):
                new_val = self.w2[o][h] + lr * grad_out[o] * h_out[h]
                self.w2[o][h] = max(-3.2, min(3.2, new_val))

        # Update W1 and b1
        for h in range(self.N_HID):
            self.b1[h] = max(-2.5, min(2.5, self.b1[h] + lr * grad_hid[h]))
            for i in range(self.N_IN):
                new_val = self.w1[h][i] + lr * grad_hid[h] * x[i]
                self.w1[h][i] = max(-3.2, min(3.2, new_val))

    def get_knowledge_summary(self, power_on):
        """Human-readable summary of current monster deductions for [F2] panel."""
        notes = []
        notes.append(f"Facility power: {'ON' if power_on else 'OFF (Dark)'}")

        if self.last_clue_pos is not None and self.clue_age < 30.0:
            notes.append(f"Last clue: {self.last_clue_sector} ({int(self.clue_age)}s ago)")
        else:
            notes.append("Spatial clue: No recent trail")

        if self.beliefs.get("flees_sound", 0.0) >= 0.35:
            notes.append(f"Lure: Flees sound ({int(self.beliefs['flees_sound']*100)}%)")
        if self.beliefs["camping_g1"] >= 0.28:
            notes.append(f"Deduced: Camps G1 ({int(self.beliefs['camping_g1']*100)}%)")
        if self.beliefs["sprint_light"] >= 0.28:
            notes.append(f"Deduced: Light/Sprint ({int(self.beliefs['sprint_light']*100)}%)")
        if self.beliefs["vents_cctv"] >= 0.24:
            notes.append(f"Deduced: Vents/CCTV ({int(self.beliefs['vents_cctv']*100)}%)")

        if len(notes) < 4:
            n_rooms = len(self.inspected_sectors)
            notes.append(f"Explored by entity: {n_rooms}/9 rooms")

        return notes[:4]
