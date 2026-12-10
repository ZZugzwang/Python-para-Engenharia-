"""Configurações de velocidade e temporização da simulação."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    max_speed: float
    default_speed: float
    dt: float
    report_interval: float = 1.0

    @classmethod
    def from_config(cls, cfg: dict) -> "Settings":
        max_speed = float(cfg["max_speed"])
        default_speed = float(cfg.get("default_speed", max_speed))
        dt = float(cfg["dt"])
        report_interval = float(cfg.get("report_interval", 1.0))

        if max_speed <= 0:
            raise ValueError("max_speed deve ser positiva")
        if not 0 < default_speed <= max_speed:
            raise ValueError("default_speed deve estar no intervalo (0, max_speed]")
        if dt <= 0:
            raise ValueError("dt deve ser positivo")
        if report_interval <= 0:
            raise ValueError("report_interval deve ser positivo")

        return cls(max_speed, default_speed, dt, report_interval)

    def clamp_speed(self, speed: float) -> float:
        """Limita a velocidade ao intervalo [0.0, max_speed]."""
        return max(0.0, min(float(speed), self.max_speed))

    def cruise_speed(self, car_cfg: dict | None = None) -> float:
        """Velocidade de cruzeiro usada pela central para um carro."""
        cfg = car_cfg or {}
        requested = cfg.get("speed", cfg.get("preferred_speed"))
        if requested is None:
            requested = self.default_speed
        return self.clamp_speed(requested)