import math
from dataclasses import dataclass, field
from random import randint, uniform
from typing import Dict, Literal, Optional

from src.bot.types import KaguneType


@dataclass
class KaguneConfig:
    base_price: int = 100
    exponent: float = 1.7
    linear_multiplier: int = 50

    # Бикаку объективно сильнее в бою (трогает все 4 боевых стата), поэтому выпадает реже.
    birth_weights: Dict[KaguneType, float] = field(
        default_factory=lambda: {
            KaguneType.UKAKU: 0.60,
            KaguneType.KOUKAKU: 0.20,
            KaguneType.RINKAKU: 0.15,
            KaguneType.BIKAKU: 0.05,
        }
    )


KAGUNE_CONFIG = KaguneConfig()


@dataclass
class EvolutionConfig:
    new_kagune_cheston: int = 6_000_000
    new_kagune_rc: int = 6_000
    kakuja_cheston: int = 12_000_000
    kakuja_rc: int = 12_000


EVOLUTION_CONFIG = EvolutionConfig()


@dataclass
class SnapConfig:
    min_award: int = 500
    max_award: int = 1500

    @property
    def award(self) -> int:
        return randint(self.min_award, self.max_award)


SNAP_CONFIG = SnapConfig()


@dataclass
class CoffeeConfig:
    min_award: int = 5000
    max_award: int = 9000

    snap_limit = 100

    @property
    def award(self) -> int:
        return randint(self.min_award, self.max_award)


COFFEE_CONFIG = CoffeeConfig()


@dataclass
class QuizConfig:
    min_award: int = 5000
    max_award: int = 10000
    streak_ttl_seconds: int = 300
    streak_bonus: float = 0.25
    max_multiplier: float = 3.0
    whois_chance: float = 0.25
    true_false_chance: float = 0.25
    true_false_share: float = 0.5

    def multiplier(self, streak: int) -> float:
        return min(1 + self.streak_bonus * (streak - 1), self.max_multiplier)

    def award(self, streak: int, share: float = 1.0) -> int:
        base = randint(self.min_award, self.max_award)
        return round(base * share * self.multiplier(streak))


QUIZ_CONFIG = QuizConfig()


@dataclass
class LotteryConfig:
    min_bet: int = 100
    max_bet: int = 100000
    # Автомат закрывается, если игрок столько не крутил и не менял ставку.
    idle_seconds: float = 120.0
    bet_buttons: tuple[int, ...] = (100, 1_000, 5_000, 10_000, 100_000)
    # Ролик начинает играть позже, чем бот отправил правку (подобрано на стенде для джета):
    # итог приходит, когда лента у игроков уже остановилась.
    playback_delay_seconds: float = 0.8
    colors: Optional[list[str]] = None

    color_multipliers: Optional[dict[str, tuple[float, int]]] = None

    def __post_init__(self):
        if self.colors is None:
            self.colors = ["красный", "синий", "зелёный", "белый", "жёлтый"]

        if self.color_multipliers is None:
            self.color_multipliers = {
                "красный": (1.8, 28),
                "синий": (2.5, 22),
                "зелёный": (3.0, 20),
                "жёлтый": (5.0, 13),
                "белый": (
                    10.0,
                    10,
                ),
            }

    def get_multiplier(self, color: str) -> float:
        if not self.color_multipliers:
            raise ValueError()
        multiplier = self.color_multipliers.get(color)
        if not multiplier:
            raise ValueError()
        return multiplier[0]

    def get_chance(self, color: str) -> int:
        if not self.color_multipliers:
            raise ValueError()
        multiplier = self.color_multipliers.get(color)
        if not multiplier:
            raise ValueError()
        return multiplier[1]


LOTTERY_CONFIG = LotteryConfig()


@dataclass
class ChartConfig:
    # Дорасти хотя бы до m график должен с вероятностью return_rate / m: тогда, когда бы игрок
    # ни забирал, в среднем он получает return_rate от ставки.
    return_rate: float = 0.96
    growth_rate: float = 0.12
    max_multiplier: float = 50.0
    min_target: float = 1.01
    min_bet: int = 100
    max_bet: int = 100_000
    machine_lifetime_seconds: float = 300.0
    # Суммы и цели стоят парами в двух колонках клавиатуры: их поровну.
    bet_buttons: tuple[int, ...] = (100, 1_000, 5_000, 10_000, 100_000)
    # Цели автовывода в сотых: 150 — x1.5.
    target_buttons: tuple[int, ...] = (150, 200, 300, 500, 1000)
    countdown_seconds: float = 3.0
    # Ролик начинает играть позже, чем бот отправил правку: столько бот ждёт сверх отсчёта,
    # чтобы его рост шёл вровень с тем, что видят игроки. Подобрано на стенде.
    playback_delay_seconds: float = 0.8
    preparation_seconds: float = 10.0
    # Ставки закрываются раньше конца подготовки: за остаток бот рисует и загружает панель
    # ставок, и правка роста уходит без загрузки.
    bets_seconds: float = 9.0
    # Правка может опоздать, а Telegram крутит анимацию по кругу: без запаса в конце ролика
    # игроки снова увидели бы его начало.
    late_edit_seconds: float = 3.0

    @property
    def until_growth_seconds(self) -> float:
        return self.preparation_seconds + self.countdown_seconds + self.playback_delay_seconds

    @property
    def growth_seconds(self) -> float:
        return self.seconds_to(self.max_multiplier)

    def seconds_to(self, multiplier: float) -> float:
        return math.log(multiplier) / self.growth_rate

    @property
    def max_cents(self) -> int:
        return round(self.max_multiplier * 100)

    def multiplier(self, seconds: float) -> float:
        return min(math.exp(self.growth_rate * max(seconds, 0.0)), self.max_multiplier)


CHART_CONFIG = ChartConfig()


STAT_CAP_MULTIPLIER = {"max_health": 2.5}


def stat_cap_for_level(level: int, stat_key: str = "") -> int:
    return int(level * 100 * STAT_CAP_MULTIPLIER.get(stat_key, 1.0))


@dataclass
class StatUpgradeConfig:
    price_multiplier: int = 2
    multipliers: tuple = (1, 5, 10)
    stat_price_multiplier: dict = field(default_factory=lambda: {"max_health": 0.4})

    def price(self, cur_stat: int, count: int = 1, stat_key: str = "") -> int:
        base_total = count * 1500
        scaling_total = int(sum((cur_stat + i) ** 1.35 for i in range(count)))
        raw = base_total + scaling_total
        return int(raw * self.stat_price_multiplier.get(stat_key, 1.0))


STAT_UPGRADE_CONFIG = StatUpgradeConfig()

StatKey = Literal["strength", "dexterity", "speed", "max_health", "regeneration"]

STATS: list[tuple[StatKey, str]] = [
    ("strength", "💪"),
    ("dexterity", "🤸‍♂️"),
    ("speed", "🏃"),
    ("max_health", "❤️"),
    ("regeneration", "❣️"),
]


@dataclass
class WordleConfig:
    WORD_LENGTH = 5
    MAX_ATTEMPTS = 6
    min_award = 7000
    max_award = 14000

    @property
    def award(self) -> int:
        return randint(self.min_award, self.max_award)


WORDLE_CONFIG = WordleConfig()


@dataclass
class TransferConfig:
    min_amount: int = 1
    max_amount: int = 100_000
    min_sender_account_age_days: int = 3
    max_received_per_day: int = 10


TRANSFER_CONFIG = TransferConfig()


@dataclass
class PassiveStatsConfig:
    hunger_full_decay_hours: float = 168.0
    kakuja_hunger_decay_multiplier: float = 4.0
    health_regen_per_point_per_hour: float = 1.0
    kagune_type_multiplier: float = 1.8
    kakuja_multiplier: float = 3.0


PASSIVE_STATS_CONFIG = PassiveStatsConfig()


@dataclass
class EatHumanConfig:
    min_hunger_restore: int = 15
    max_hunger_restore: int = 30

    ambush_chance_percent: float = 25.0

    @property
    def hunger_restore(self) -> int:
        return randint(self.min_hunger_restore, self.max_hunger_restore)


EAT_HUMAN_CONFIG = EatHumanConfig()


@dataclass
class LevelUpConfig:
    cheston_min_per_level: int = 1000
    cheston_max_per_level: int = 10000
    rc_min_per_level: int = 5
    rc_max_per_level: int = 20

    def cheston_reward(self, new_level: int) -> int:
        return randint(
            self.cheston_min_per_level * new_level,
            self.cheston_max_per_level * new_level,
        )

    def rc_reward(self, new_level: int) -> int:
        return randint(
            self.rc_min_per_level * new_level, self.rc_max_per_level * new_level
        )


LEVEL_UP_CONFIG = LevelUpConfig()


@dataclass
class BattleConfig:
    max_rounds: int = 12
    min_health_to_fight: int = 5


BATTLE_CONFIG = BattleConfig()


@dataclass
class CombatConfig:
    max_hunger: int = 100
    hunger_frenzy_threshold: int = 15
    hunger_frenzy_damage_multiplier: float = 1.25
    action_costs: dict[str, int] = field(
        default_factory=lambda: {
            "quick_strike": 12,
            "parry": 20,
            "crushing_blow": 38,
            "concentrate": 0,
        }
    )
    ukaku_action_cost: int = 3
    bikaku_action_discount: int = 2
    hp_damage_share: float = 0.74
    guarded_hp_multiplier: float = 0.25
    broken_hp_multiplier: float = 1.5
    posture_damage: float = 35
    reflected_posture_damage: float = 45
    crushing_parry_posture_damage: float = 60
    concentration_hunger: int = 20
    concentration_posture: int = 25
    regeneration_threshold: int = 20
    regeneration_hunger_cost: int = 8
    regeneration_health_share: float = 0.01
    wounded_health_share: float = 0.15
    wounded_speed_multiplier: float = 0.7
    wounded_dexterity_multiplier: float = 0.7
    koukaku_speed_multiplier: float = 0.85
    koukaku_parry_multiplier: float = 1.25
    ukaku_quick_strike_multiplier: float = 1.2
    rinkaku_crushing_blow_multiplier: float = 1.2
    rinkaku_posture_damage_multiplier: float = 1.15
    rinkaku_healing_multiplier: float = 1.15
    attack_multiplier_vs_concentrate: float = 1.25
    quick_strike_bonus_posture: float = 25
    kakuja_kagune_multiplier: float = 1.35
    standard_posture: float = 100
    broken_posture: float = 60
    minimum_advantage: float = 0.5
    maximum_advantage: float = 2.0
    action_timeout_seconds: int = 30
    mob_parry_chance: float = 0.45
    hunter_opening_rounds: int = 2
    hunter_loses_tempo_round: int = 3
    hunter_posture_multiplier: float = 1.3


COMBAT_CONFIG = CombatConfig()


@dataclass
class MobConfig:
    superiority_min: float = 1.11
    superiority_max: float = 1.25
    attack_power_multiplier: float = 0.64
    archetype_weights: dict[str, int] = field(
        default_factory=lambda: {
            "ccg_punisher": 30,
            "ukaku_hunter": 30,
            "rinkaku_berserker": 25,
            "tactician": 15,
        }
    )
    archetype_stat_factors: dict[str, tuple[float, float, float, float]] = field(
        default_factory=lambda: {
            "ccg_punisher": (1.45, 1.15, 0.85, 0.70),
            "ukaku_hunter": (0.85, 1.20, 1.30, 1.45),
            "rinkaku_berserker": (1.10, 1.40, 0.90, 1.10),
            "tactician": (1.15, 1.10, 1.25, 1.15),
        }
    )
    ccg_posture: int = 120

    level_progress_divisor: float = 1.0

    rc_drop_chance: float = 0.15
    rc_drop_min: int = 1
    rc_drop_max: int = 2

    cheston_reward_reference_stat: str = "strength"
    cheston_reward_multiplier_min: float = 0.7
    cheston_reward_multiplier_max: float = 1.1

    def cheston_reward_for_mob_win(self, ghoul_level: int) -> int:
        floor = stat_cap_for_level(ghoul_level - 1, self.cheston_reward_reference_stat)
        ceiling = stat_cap_for_level(ghoul_level, self.cheston_reward_reference_stat)
        reference_stat = (floor + ceiling) // 2
        price = STAT_UPGRADE_CONFIG.price(reference_stat, 1, self.cheston_reward_reference_stat)
        return round(
            price * uniform(self.cheston_reward_multiplier_min, self.cheston_reward_multiplier_max)
        )


MOB_CONFIG = MobConfig()


@dataclass
class DuelConfig:
    invite_timeout_seconds: int = 60

    winner_choice_timeout_seconds: int = 60

    max_battles_per_day_total: int = 20
    max_battles_per_day_pair: int = 5

    eat_rc_multiplier_min: float = 0.3
    eat_rc_multiplier_max: float = 0.6

    rob_percent_min: float = 10.0
    rob_percent_max: float = 25.0


DUEL_CONFIG = DuelConfig()


@dataclass
class MarriageConfig:
    proposal_price: int = 250_000
    acceptance_price: int = 250_000
    proposal_lifetime_seconds: int = 3600
    family_name_max_length: int = 32


MARRIAGE_CONFIG = MarriageConfig()


@dataclass
class CultConfig:
    hashtags: tuple[str, ...] = ("#рабчестора", "#честормойпапа")
    reward: int = 10_000
    interval_seconds: int = 3600
    # Ник бот узнаёт только из апдейтов: давно молчащему мог бы платить за снятый хештег.
    active_within_seconds: int = 24 * 3600


CULT_CONFIG = CultConfig()
