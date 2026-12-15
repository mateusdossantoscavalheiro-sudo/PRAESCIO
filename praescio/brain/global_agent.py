import json
import os
from config import get_data_dir


class GlobalAgent:
    """Permanent AI (Meta-Memory / Transfer Learning).
    - Starts empty: only created on disk the FIRST time the monster captures the player.
    - On each capture, consolidates successful synaptic weights from the Volatile AI and
      the player's historical habit profile, providing priors so the next Volatile AI
      connects the dots much faster after a reset.
    """

    DEFAULT_PATH = os.path.join(get_data_dir(), "global_memory.json")

    def __init__(self, file_path=None):
        self.file_path = file_path or self.DEFAULT_PATH
        self.created = False
        self.learned_generations = 0
        self.habit_priors = {
            "sprint_light": 0.20,
            "camping_g1": 0.15,
            "vents_cctv": 0.15,
            "explorer": 0.20,
            "flees_sound": 0.20,
        }
        self.learned_rules = {}
        self.weights_w1 = None
        self.weights_b1 = None
        self.weights_w2 = None
        self.weights_b2 = None
        self.load()

    @property
    def acceleration_factor(self):
        """Multiplier that accelerates Volatile AI learning for each consolidated generation."""
        if not self.created or self.learned_generations <= 0:
            return 1.0
        return round(min(2.8, 1.0 + 0.35 * self.learned_generations), 2)

    def reset_global_memory(self):
        """Delete global_memory.json and reset the Global AI from scratch (used on New Game)."""
        if os.path.exists(self.file_path):
            try:
                os.remove(self.file_path)
            except Exception:
                pass
        self.created = False
        self.learned_generations = 0
        self.habit_priors = {
            "sprint_light": 0.20,
            "camping_g1": 0.15,
            "vents_cctv": 0.15,
            "explorer": 0.20,
            "flees_sound": 0.20,
        }
        self.learned_rules.clear()
        self.weights_w1 = None
        self.weights_b1 = None
        self.weights_w2 = None
        self.weights_b2 = None

    def load(self):
        if not os.path.exists(self.file_path):
            self.created = False
            self.learned_generations = 0
            return False

        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.created = True
            self.learned_generations = int(data.get("learned_generations", data.get("geracoes_aprendidas", 1)))
            raw_priors = data.get("habit_priors", data.get("priors_habitos", {}))
            legacy_map = {
                "corrida_luz": "sprint_light",
                "camping_g1": "camping_g1",
                "dutos_cftv": "vents_cctv",
                "explorador": "explorer",
                "foge_som": "flees_sound",
            }
            for k, v in raw_priors.items():
                mk = legacy_map.get(k, k)
                if mk in self.habit_priors:
                    self.habit_priors[mk] = v
            self.learned_rules = dict(data.get("learned_rules", data.get("regras_aprendidas", {})))
            self.weights_w1 = data.get("weights_w1", data.get("pesos_w1"))
            self.weights_b1 = data.get("weights_b1", data.get("pesos_b1"))
            self.weights_w2 = data.get("weights_w2", data.get("pesos_w2"))
            self.weights_b2 = data.get("weights_b2", data.get("pesos_b2"))

            # Seamless migration from legacy 5-output networks to 6-output networks (adds SET TRAP at index 4)
            if self.weights_w2 is not None and len(self.weights_w2) == 5:
                search_row = self.weights_w2[4]
                search_bias = self.weights_b2[4] if self.weights_b2 and len(self.weights_b2) == 5 else 0.18
                self.weights_w2 = self.weights_w2[:4] + [[0.0, 0.0, 0.25, 0.45, -0.10, 0.40], search_row]
                self.weights_b2 = (self.weights_b2[:4] if self.weights_b2 else [-0.1, -0.1, -0.25, -0.25]) + [-0.20, search_bias]
            return True
        except Exception:
            self.created = False
            self.learned_generations = 0
            return False

    def consolidate_capture(self, volatile_agent, telemetry):
        """Called WHEN THE MONSTER CAPTURES THE PLAYER:
        1) Creates (first time) or updates global memory with trained Volatile AI weights.
        2) Consolidates which player habits led to the capture.
        3) Saves permanently to JSON.
        """
        first_time = not self.created or self.learned_generations == 0
        self.created = True
        self.learned_generations += 1
        alpha = 0.65 if first_time else 0.35

        # 1. Consolidate neural synaptic weights via Exponential Moving Average (EMA)
        if self.weights_w1 is None or first_time:
            self.weights_w1 = [list(row) for row in volatile_agent.w1]
            self.weights_b1 = list(volatile_agent.b1)
            self.weights_w2 = [list(row) for row in volatile_agent.w2]
            self.weights_b2 = list(volatile_agent.b2)
        else:
            self.weights_w1 = self._blend_matrix(self.weights_w1, volatile_agent.w1, alpha)
            self.weights_b1 = self._blend_vector(self.weights_b1, volatile_agent.b1, alpha)
            self.weights_w2 = self._blend_matrix(self.weights_w2, volatile_agent.w2, alpha)
            self.weights_b2 = self._blend_vector(self.weights_b2, volatile_agent.b2, alpha)

        # 2. Consolidate historical player behavioral priors
        feats = telemetry.get_feature_vector() if telemetry else {}
        target_sprint_light = min(1.0, (feats.get("sprint_rate", 0.2) + feats.get("flashlight_rate", 0.2)) * 0.65)
        target_camp = min(1.0, feats.get("g1_camping_rate", 0.1) + feats.get("camping_5s_score", 0.0) * 0.7)
        target_vent = min(1.0, feats.get("vent_frequency", 0.0) * 0.7 + feats.get("cctv_rate", 0.0) * 0.6)
        target_exp = feats.get("exploration_before_generator", 0.2)
        target_flees = volatile_agent.beliefs.get("flees_sound", 0.20)

        self.habit_priors["sprint_light"] = round((1 - alpha) * self.habit_priors["sprint_light"] + alpha * target_sprint_light, 3)
        self.habit_priors["camping_g1"] = round((1 - alpha) * self.habit_priors["camping_g1"] + alpha * target_camp, 3)
        self.habit_priors["vents_cctv"] = round((1 - alpha) * self.habit_priors["vents_cctv"] + alpha * target_vent, 3)
        self.habit_priors["explorer"] = round((1 - alpha) * self.habit_priors["explorer"] + alpha * target_exp, 3)
        self.habit_priors["flees_sound"] = round((1 - alpha) * self.habit_priors.get("flees_sound", 0.20) + alpha * target_flees, 3)

        # 3. Record explicit situation -> learned counter-strategy rules for debug display
        if self.habit_priors["flees_sound"] >= 0.36:
            self.learned_rules["Sound Lure"] = "Player flees grunts -> Fake sound and ambush"
        if self.habit_priors["camping_g1"] >= 0.30:
            self.learned_rules["Power/G1"] = "Player camps >5s in G1 -> Ambush G1"
        if self.habit_priors["sprint_light"] >= 0.32:
            self.learned_rules["Light/Steps"] = "Heavy flashlight/sprint -> Track fast"
        if self.habit_priors["vents_cctv"] >= 0.25:
            self.learned_rules["Vent/CCTV"] = "Uses vents/cameras -> Cut off exits"
        if not self.learned_rules:
            self.learned_rules["Base Pattern"] = f"Successful capture ({volatile_agent.current_action_name})"

        self.save()

    def save(self):
        data = {
            "learned_generations": self.learned_generations,
            "habit_priors": self.habit_priors,
            "learned_rules": self.learned_rules,
            "weights_w1": self.weights_w1,
            "weights_b1": self.weights_b1,
            "weights_w2": self.weights_w2,
            "weights_b2": self.weights_b2,
        }
        try:
            with open(self.file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    @staticmethod
    def _blend_vector(v_old, v_new, alpha):
        return [round((1.0 - alpha) * a + alpha * b, 4) for a, b in zip(v_old, v_new)]

    @staticmethod
    def _blend_matrix(m_old, m_new, alpha):
        return [
            [round((1.0 - alpha) * a + alpha * b, 4) for a, b in zip(r_old, r_new)]
            for r_old, r_new in zip(m_old, m_new)
        ]
