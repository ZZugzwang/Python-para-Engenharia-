"""configurações relacionadas a velocidade."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    max_speed: float
    default_speed: float
    dt: float
    report_interval: float = 1.0
    
    @classmethod
    def from_config(cls, cfg: dict) -> "Settings":
        s = cls(cfg["max_speed"], cfg.get("default_speed", cfg["max_speed"]), cfg["dt"], cfg.get("report_interval", 1.0))
        if s.max_speed <= 0:
            raise ValueError("velocidade maxima tem que ser positiva")
        if not 0 < s.default_speed <= s.max_speed:
            raise ValueError("velocidade padrao deve estar no range (0, max_speed]")
        return s

    def clamp_speed(self, speed: float) -> float:
        """nunca abaixo de zero e essa bomba não pode estar maior que a max_speed."""
        return max(0.0, min(speed, self.max_speed))

    def cruise_speed(self, car_cfg: dict | None = None) -> float:
        """velocidade que essa bomba inicia quando a central manda ( eu to com sono lek)."""
        requested = (car_cfg or {}).get("speed", self.default_speed)
        return self.clamp_speed(requested)