"""geoemtria da cidade resenha"""
from dataclasses import dataclass
from typing import List, Tuple

point = Tuple[float, float]

@dataclass(frozen=True)
class Street:
    """linhas retas
    horizontal: embaixo esqurda e embaixo direita
    vertical: mesma coisa porem em cima
    largura 2 * tamanho ( são duas faixas né)"""
    orientation: str # "H" ou "V"
    p1: point 
    p2: point 
    width: float
    
    @property
    def corners(self):
        if self.orientation == "H":
            (x0,y0), (x1, _) = self.p1, self.p2
            return (x0,y0), (x1,y0), (x1, y0 + self.width), (x0, y0 + self.width)
        (x0, y_top), (_, y_bot) = self.p1, self.p2
        return (x0, y_bot), (x0 + self.width, y_bot), (x0 + self.width, y_top), (x0, y_top)
    @property
    def centerline(self) -> float:
        """coordenadas das ruas (cenrtro)"""
        if self.orientation == "H":
            return self.p1[1] + self.width / 2
        return self.p1[0] + self.width / 2
 
    def contains(self, p: point) -> bool:
        (x0, y0), _, (x1, y1), _ = self.corners
        return x0 <= p[0] <= x1 and y0 <= p[1] <= y1

    # ---- faixas (trânsito pela direita) -------------------------------
    # direção +1 = leste (horizontal) / norte (vertical)
    # direção -1 = oeste (horizontal) / sul (vertical)

    @property
    def low(self) -> float:
        """coordenada lateral da borda de baixo (H) ou da esquerda (V)."""
        return self.p1[1] if self.orientation == "H" else self.p1[0]

    @property
    def axis_range(self):
        """(minimo, maximo) da coordenada ao longo da rua."""
        i = 0 if self.orientation == "H" else 1
        a, b = self.p1[i], self.p2[i]
        return (a, b) if a <= b else (b, a)

    def axis_coord(self, p: point) -> float:
        """coordenada do ponto p ao longo da rua."""
        return p[0] if self.orientation == "H" else p[1]

    def lane_offset(self, direction: int) -> float:
        """coordenada lateral do centro da faixa que vai na direção dada."""
        lower = self.low + self.width / 4          # centro da faixa de baixo / esquerda
        upper = self.low + 3 * self.width / 4      # centro da faixa de cima / direita
        if self.orientation == "H":
            return lower if direction > 0 else upper   # leste usa a faixa de baixo
        return upper if direction > 0 else lower       # norte usa o lado leste

    def lane_of(self, p: point) -> int:
        """direção (+1/-1) da faixa em que o ponto p esta."""
        lateral = p[1] if self.orientation == "H" else p[0]
        in_lower = (lateral - self.low) < self.width / 2
        if self.orientation == "H":
            return 1 if in_lower else -1
        return -1 if in_lower else 1

    def lane_point(self, direction: int, axis: float) -> point:
        """ponto no centro da faixa, na coordenada `axis` ao longo da rua."""
        if self.orientation == "H":
            return (axis, self.lane_offset(direction))
        return (self.lane_offset(direction), axis)
 
 
class City:
    def __init__(self, width, height, lane_width, horizontals: List[Street], verticals: List[Street]):
        self.width, self.height = width, height
        self.lane_width = lane_width
        self.horizontals = horizontals
        self.verticals = verticals
 
    @classmethod
    def from_config(cls, cfg: dict) -> "City":
        w = 2 * cfg["lane_width"]
        hs = [Street("H", tuple(s["bottom_left"]), tuple(s["bottom_right"]), w)
              for s in cfg["horizontal_streets"]]
        vs = [Street("V", tuple(s["top_left"]), tuple(s["bottom_left"]), w)
              for s in cfg["vertical_streets"]]
        return cls(cfg["city"]["width"], cfg["city"]["height"], cfg["lane_width"], hs, vs)
 
    def intersections(self) -> List[Tuple[int, int, point]]:
        """(h_index, v_index, center) pra cada cruzamento."""
        return [(i, j, (v.centerline, h.centerline))
                for i, h in enumerate(self.horizontals)
                for j, v in enumerate(self.verticals)]
 
    def street_at(self, p: point):
        return [s for s in self.horizontals + self.verticals if s.contains(p)]