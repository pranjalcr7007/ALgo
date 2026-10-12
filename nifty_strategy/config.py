from dataclasses import dataclass, asdict
import hashlib
import json


@dataclass(frozen=True)
class Config:
    entry_rule_set: str = "legacy"
    signal_minutes: int = 15
    trend_minutes: int = 60
    supertrend_period: int = 10
    supertrend_multiplier: float = 3
    ema_period: int = 200
    di_period: int = 14
    min_turnover: float = 10_000_000
    supertrend_filter: str = "positive_line"
    fundamentals_enabled: bool = True
    fundamental_screen: str = "none"
    fundamental_min_score: int = 6
    shares_rule: str = "literal_self_equality"
    fundamental_max_age_days: int = 550
    previous_day_high: bool = False
    previous_month_high: bool = False
    previous_51_week_high: bool = False
    donchian_entry_period: int = 0
    min_adx: float = 0
    min_di_gap: float = 0
    require_rising_ema: bool = False
    min_signal_close_location: float = 0
    rsi_period: int = 14
    rsi_min: float = 55
    rsi_max: float = 70
    weekday_entries_only: bool = False
    initial_cash: float = 1_000_000
    risk_per_trade: float = .005
    max_position_fraction: float = .1
    max_positions: int = 10
    stop_loss_pct: float = .05
    target_pct: float = .10
    trailing_stop_pct: float = .07
    stop_loss_enabled: bool = True
    target_enabled: bool = True
    trailing_stop_enabled: bool = True
    trend_exit: bool = True
    trend_exit_condition: str = "hourly_supertrend_bearish"
    max_holding_sessions: int = 0
    intraday: bool = False
    square_off: str = "15:20"
    slippage_bps: float = 5
    fee_bps_per_side: float = 12
    max_volume_participation: float = .01

    def __post_init__(self):
        if isinstance(self.donchian_entry_period, bool) or not isinstance(self.donchian_entry_period, int) or self.donchian_entry_period < 0:
            raise ValueError("donchian_entry_period must be a nonnegative integer (0 disables)")
        for key in ("signal_minutes", "trend_minutes", "supertrend_period", "ema_period", "di_period", "rsi_period", "max_positions", "fundamental_max_age_days"):
            value = getattr(self, key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{key} must be a positive integer")
        if isinstance(self.max_holding_sessions, bool) or not isinstance(self.max_holding_sessions, int) or self.max_holding_sessions < 0:
            raise ValueError("max_holding_sessions must be a nonnegative integer (0 disables)")
        if max(self.signal_minutes, self.trend_minutes) > 375:
            raise ValueError("Intraday timeframes must be 1–375 minutes")
        for key in ("supertrend_multiplier", "initial_cash", "stop_loss_pct", "target_pct", "trailing_stop_pct"):
            if not 0 < getattr(self, key) < float("inf"):
                raise ValueError(f"{key} must be finite and positive")
        for key in ("risk_per_trade", "max_position_fraction", "max_volume_participation"):
            if not 0 < getattr(self, key) <= 1:
                raise ValueError(f"{key} must be in (0, 1]")
        for key in ("min_turnover", "slippage_bps", "fee_bps_per_side"):
            if not 0 <= getattr(self, key) < float("inf"):
                raise ValueError(f"{key} must be finite and nonnegative")
        if self.slippage_bps >= 10000 or self.fee_bps_per_side >= 10000:
            raise ValueError("Slippage and fee must be below 10000 bps")
        if self.supertrend_filter not in ("positive_line", "bullish"):
            raise ValueError("Unknown supertrend_filter")
        if self.entry_rule_set not in ("legacy", "rsi_supertrend_turnover"):
            raise ValueError("Unknown entry_rule_set")
        if self.fundamental_screen not in ("none", "profitable", "profit_growth", "quality_reversion"):
            raise ValueError("Unknown fundamental_screen")
        if self.trend_exit_condition not in ("hourly_supertrend_bearish",
                                              "signal_close_below_supertrend",
                                              "rsi_below_50"):
            raise ValueError("Unknown trend_exit_condition")
        for key in ("min_adx", "min_di_gap"):
            if not 0 <= getattr(self, key) <= 100:
                raise ValueError(f"{key} must be between 0 and 100")
        if not 0 <= self.min_signal_close_location <= 1:
            raise ValueError("min_signal_close_location must be between 0 and 1")
        if not (0 <= self.rsi_min < self.rsi_max <= 100):
            raise ValueError("RSI bounds must satisfy 0 <= rsi_min < rsi_max <= 100")
        if not isinstance(self.require_rising_ema, bool):
            raise ValueError("require_rising_ema must be boolean")
        if not isinstance(self.previous_51_week_high, bool):
            raise ValueError("previous_51_week_high must be boolean")
        for key in ("weekday_entries_only", "stop_loss_enabled", "target_enabled",
                    "trailing_stop_enabled", "trend_exit"):
            if not isinstance(getattr(self, key), bool):
                raise ValueError(f"{key} must be boolean")
        if self.shares_rule not in ("literal_self_equality", "unchanged_yoy", "no_dilution"):
            raise ValueError("Unknown shares_rule")
        if not 0 <= self.fundamental_min_score <= 9:
            raise ValueError("Score must be between 0 and 9")
        from datetime import time
        cutoff = time.fromisoformat(self.square_off)
        if not time(9, 15) < cutoff < time(15, 30):
            raise ValueError("square_off must fall within the regular session")

    @property
    def fingerprint(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:16]


def load_config(path):
    with open(path) as handle:
        return Config(**json.load(handle))
