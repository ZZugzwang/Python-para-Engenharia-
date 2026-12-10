"""Geometria da cidade retangular e definição das ruas e faixas."""
from dataclasses import dataclass
from typing import List, Tuple

Point = Tuple[float, float]


@dataclass(frozen=True)
class Street:
    """Rua reta com duas mãos de tráfego (largura = 2 * lane_width).

    - Horizontal ('H'): p1 = canto inferior esquerdo, p2 = canto inferior direito.
    - Vertical   ('V'): p1 = canto superior esquerdo, p2 = canto inferior esquerdo.
    """
    orientation: str  # "H" ou "V"
    p1: Point
    p2: Point
    width: float

    @property
    def corners(self):
        """Retorna os 4 cantos: (inf_esq, inf_dir, sup_dir, sup_esq)."""
        if self.orientation == "H":
            (x0, y0), (x1, _) = self.p1, self.p2
            return (x0, y0), (x1, y0), (x1, y0 + self.width), (x0, y0 + self.width)
        (x0, y_top), (_, y_bot) = self.p1, self.p2
        return (x0, y_bot), (x0 + self.width, y_bot), (x0 + self.width, y_top), (x0, y_top)

    @property
    def centerline(self) -> float:
        """Coordenada central da rua."""
        if self.orientation == "H":
            return self.p1[1] + self.width / 2
        return self.p1[0] + self.width / 2

    def contains(self, p: Point) -> bool:
        (x0, y0), _, (x1, y1), _ = self.corners
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1

    # ---- Faixas (trânsito pela direita) ----
    # direção +1 = leste (horizontal) / norte (vertical)
    # direção -1 = oeste (horizontal) / sul (vertical)

    @property
    def low(self) -> float:
        """Coordenada lateral da borda inferior (H) ou esquerda (V)."""
        return self.p1[1] if self.orientation == "H" else self.p1[0]

    @property
    def axis_range(self):
        """(minimo, maximo) da coordenada ao longo da rua."""
        i = 0 if self.orientation == "H" else 1
        a, b = self.p1[i], self.p2[i]
        return (a, b) if a <= b else (b, a)

    def axis_coord(self, p: Point) -> float:
        """Coordenada do ponto p ao longo da rua."""
        return p[0] if self.orientation == "H" else p[1]

    def lane_offset(self, direction: int) -> float:
        """Coordenada lateral do centro da faixa para a direção informada."""
        lower = self.low + self.width / 4          # centro da faixa inferior / esquerda
        upper = self.low + 3 * self.width / 4      # centro da faixa superior / direita
        if self.orientation == "H":
            return lower if direction > 0 else upper
        return upper if direction > 0 else lower

    def lane_of(self, p: Point) -> int:
        """Direção (+1/-1) da faixa em que o ponto p está."""
        lateral = p[1] if self.orientation == "H" else p[0]
        in_lower = (lateral - self.low) < self.width / 2
        if self.orientation == "H":
            return 1 if in_lower else -1
        return -1 if in_lower else 1

    def lane_point(self, direction: int, axis: float) -> Point:
        """Ponto no centro da faixa na coordenada `axis` ao longo da rua."""
        if self.orientation == "H":
            return (axis, self.lane_offset(direction))
        return (self.lane_offset(direction), axis)


class City:
    def __init__(self, width, height, lane_width, horizontals: List[Street], verticals: List[Street]):
        self.width = float(width)
        self.height = float(height)
        self.lane_width = float(lane_width)
        self.horizontals = horizontals
        self.verticals = verticals

    @classmethod
    def from_config(cls, cfg: dict) -> "City":
        width = float(cfg["city"]["width"])
        height = float(cfg["city"]["height"])
        lane_width = float(cfg["lane_width"])
        if lane_width <= 0:
            raise ValueError("lane_width deve ser maior que zero")
        street_w = 2.0 * lane_width

        hs = []
        for s in cfg["horizontal_streets"]:
            p1 = (float(s["bottom_left"][0]), float(s["bottom_left"][1]))
            p2 = (float(s["bottom_right"][0]), float(s["bottom_right"][1]))
            if abs(p1[1] - p2[1]) > 1e-6:
                raise ValueError(f"Rua horizontal não é reta: {p1} -> {p2}")
            if abs((p2[0] - p1[0]) - width) > 1e-6:
                raise ValueError(f"Comprimento da rua horizontal deve ser igual à largura da cidade ({width})")
            hs.append(Street("H", p1, p2, street_w))

        vs = []
        for s in cfg["vertical_streets"]:
            p1 = (float(s["top_left"][0]), float(s["top_left"][1]))
            p2 = (float(s["bottom_left"][0]), float(s["bottom_left"][1]))
            if abs(p1[0] - p2[0]) > 1e-6:
                raise ValueError(f"Rua vertical não é reta: {p1} -> {p2}")
            if abs((p1[1] - p2[1]) - height) > 1e-6:
                raise ValueError(f"Comprimento da rua vertical deve ser igual à altura da cidade ({height})")
            vs.append(Street("V", p1, p2, street_w))

        return cls(width, height, lane_width, hs, vs)

    def intersections(self) -> List[Tuple[int, int, Point]]:
        """Retorna (h_index, v_index, center) para cada cruzamento."""
        return [
            (i, j, (v.centerline, h.centerline))
            for i, h in enumerate(self.horizontals)
            for j, v in enumerate(self.verticals)
        ]

    def street_at(self, p: Point):
        return [s for s in self.horizontals + self.verticals if s.contains(p)]