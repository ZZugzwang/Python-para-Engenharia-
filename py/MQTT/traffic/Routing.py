"""Planejamento de rotas respeitando as mãos de direção, faixas e tráfego.

Trânsito pela direita (duas mãos, uma faixa por mão):
    - Horizontal: +1 = leste (faixa inferior), -1 = oeste (faixa superior)
    - Vertical:   +1 = norte (faixa direita),  -1 = sul (faixa esquerda)

A busca (Dijkstra) percorre "paradas" (cruzamentos e extremidades das ruas):
    * seguir em frente para a próxima parada (somando penalidades de tráfego);
    * virar para qualquer faixa da rua perpendicular no cruzamento (sem virar duas vezes seguidas);
    * retornar apenas na extremidade da rua.
"""
import heapq
import itertools
import math

EPS = 1e-9
INF = float("inf")


class Router:
    def __init__(self, city):
        self.city = city
        self._stops = {}      # rua -> coordenadas (ao longo da rua) de cada parada
        self._cross = {}      # rua -> ruas perpendiculares na ordem das paradas
        for h in city.horizontals:
            self._add(h, sorted(city.verticals, key=lambda v: v.centerline))
        for v in city.verticals:
            self._add(v, sorted(city.horizontals, key=lambda h: h.centerline))

    def _add(self, street, crossing):
        lo, hi = street.axis_range
        self._stops[street] = [lo] + [c.centerline for c in crossing] + [hi]
        self._cross[street] = crossing

    # ---- Suporte a penalidades de tráfego (desvio por vias externas) ----

    def segments_at(self, point):
        """Retorna lista de (rua, direcao, seg_idx) correspondentes à posição."""
        p = (float(point[0]), float(point[1]))
        result = []
        for street in self.city.street_at(p):
            d = street.lane_of(p)
            s = street.axis_coord(p)
            stops = self._stops[street]
            seg = len(stops) - 2
            for i in range(len(stops) - 1):
                if stops[i] - EPS <= s <= stops[i + 1] + EPS:
                    seg = i
                    break
            result.append((street, d, seg))
        return result

    def build_penalties(self, positions, penalty=600.0, both_lanes=False):
        """Gera {(rua, direcao, seg_idx): custo_extra} a partir das posições ocupadas."""
        penalties = {}
        for pos in positions:
            for street, d, seg in self.segments_at(pos):
                penalties[(street, d, seg)] = penalties.get((street, d, seg), 0.0) + penalty
                if both_lanes:
                    penalties[(street, -d, seg)] = (
                        penalties.get((street, -d, seg), 0.0) + penalty * 0.5
                    )
        return penalties

    def _span_penalty(self, street, direction, s_from, s_to, penalties):
        """Soma as penalidades de todos os segmentos atravessados entre s_from e s_to."""
        if not penalties:
            return 0.0
        lo, hi = (s_from, s_to) if s_from <= s_to else (s_to, s_from)
        if hi - lo <= EPS:
            return 0.0
        stops = self._stops[street]
        total = 0.0
        for i in range(len(stops) - 1):
            if min(hi, stops[i + 1]) - max(lo, stops[i]) > EPS:
                total += penalties.get((street, direction, i), 0.0)
        return total

    # ---- Planejamento de rota ----

    def plan(self, start, end, penalties=None):
        """Retorna os waypoints de start até end (sem o start, com o end)."""
        start = (float(start[0]), float(start[1]))
        end = (float(end[0]), float(end[1]))
        if math.dist(start, end) < EPS:
            return []

        start_streets = self.city.street_at(start)
        end_streets = self.city.street_at(end)
        if not start_streets:
            raise ValueError(f"{start} não está na cidade")
        if not end_streets:
            raise ValueError(f"{end} não está na cidade")

        penalties = penalties or {}
        dist, prev, origin = self._search(start, start_streets, penalties)

        best = None  # (custo, caminho, (rua, dir, s0), (rua, dir, t))
        for a in start_streets:
            d0, s0 = a.lane_of(start), a.axis_coord(start)
            for b in end_streets:
                db, t = b.lane_of(end), b.axis_coord(end)

                # Mesma faixa e destino à frente: segue direto (pagando penalidades do trecho)
                if a == b and d0 == db and (t - s0) * d0 >= -EPS:
                    cost = abs(t - s0) + self._span_penalty(a, d0, s0, t, penalties)
                    if best is None or cost < best[0]:
                        best = (cost, [], (a, d0, s0), (b, db, t))

                # Caso contrário, chega à faixa do destino a partir de uma parada anterior
                for k, pos in enumerate(self._stops[b]):
                    if (pos - t) * db > EPS:
                        continue
                    tail_cost = abs(t - pos) + self._span_penalty(b, db, pos, t, penalties)
                    for turned in (False, True):
                        state = (b, db, k, turned)
                        if state not in dist:
                            continue
                        cost = dist[state] + tail_cost
                        if best is None or cost < best[0]:
                            path = self._path(state, prev)
                            best = (cost, path, origin[path[0]], (b, db, t))

        if best is None:
            raise ValueError(f"Sem rota de {start} para {end}")
        _, path, (a, d0, s0), (b, db, t) = best
        return self._waypoints(start, end, path, a, d0, s0, b, db, t)

    def _search(self, start, start_streets, penalties):
        """Algoritmo de Dijkstra sobre o grafo de paradas e faixas."""
        dist, prev, origin = {}, {}, {}
        heap, counter = [], itertools.count()

        for a in start_streets:
            d, s, stops = a.lane_of(start), a.axis_coord(start), self._stops[a]
            if d > 0:
                k = next(i for i, p in enumerate(stops) if p >= s - EPS)
            else:
                k = max(i for i, p in enumerate(stops) if p <= s + EPS)
            state = (a, d, k, False)
            cost = abs(stops[k] - s) + self._span_penalty(a, d, s, stops[k], penalties)
            if cost < dist.get(state, INF):
                dist[state] = cost
                origin[state] = (a, d, s)
                heapq.heappush(heap, (cost, next(counter), state))

        while heap:
            cost, _, state = heapq.heappop(heap)
            if cost > dist[state]:
                continue
            for nxt, step in self._neighbors(state, penalties):
                new = cost + step
                if new < dist.get(nxt, INF):
                    dist[nxt] = new
                    prev[nxt] = state
                    heapq.heappush(heap, (new, next(counter), nxt))
        return dist, prev, origin

    def _neighbors(self, state, penalties):
        street, d, k, turned = state
        stops = self._stops[street]
        out = []

        nk = k + d
        if 0 <= nk < len(stops):                            # segue em frente
            seg = min(k, nk)
            extra = penalties.get((street, d, seg), 0.0)
            out.append(((street, d, nk, False), abs(stops[nk] - stops[k]) + extra))
        else:                                               # extremidade da rua: retorno
            out.append(((street, -d, k, False), 0.0))

        if 1 <= k <= len(stops) - 2 and not turned:         # vira no cruzamento
            b = self._cross[street][k - 1]
            kb = 1 + self._cross[b].index(street)
            for db in (1, -1):
                out.append(((b, db, kb, True), 0.0))
        return out

    @staticmethod
    def _path(state, prev):
        path = [state]
        while path[-1] in prev:
            path.append(prev[path[-1]])
        return path[::-1]

    @staticmethod
    def _corner(lane_a, lane_b):
        """Ponto de interseção entre os centros de duas faixas perpendiculares."""
        (sa, da), (sb, db) = lane_a, lane_b
        (h, dh), (v, dv) = ((sa, da), (sb, db)) if sa.orientation == "H" else ((sb, db), (sa, da))
        return (v.lane_offset(dv), h.lane_offset(dh))

    def _waypoints(self, start, end, path, a, d0, s0, b, db, t):
        points = [a.lane_point(d0, s0)]
        lane = (a, d0)
        for street, d, _k, _turned in path:
            new = (street, d)
            if new == lane:
                continue
            if street == lane[0]:                           # retorno na extremidade
                lo, hi = street.axis_range
                axis = hi if lane[1] > 0 else lo
                points += [street.lane_point(lane[1], axis), street.lane_point(d, axis)]
            else:                                           # curva no cruzamento
                points.append(self._corner(lane, new))
            lane = new
        points += [b.lane_point(db, t), end]

        cleaned, previous = [], start
        for p in points:
            if math.dist(previous, p) > EPS:
                cleaned.append(p)
                previous = p
        return self._round_corners([start] + cleaned)[1:]

    @staticmethod
    def _round_corners(points, radius=3.0, steps=6):
        """Troca cada quina (~90 graus) por um arco suave (Bezier quadratico).

        O ponto da quina vira ponto de controle; o raio e limitado a metade dos
        trechos adjacentes, entao arcos vizinhos (ex.: retorno na extremidade) nao se sobrepoem.
        """
        out = [points[0]]
        for i in range(1, len(points) - 1):
            p0, p1, p2 = points[i - 1], points[i], points[i + 1]
            ux, uy = p1[0] - p0[0], p1[1] - p0[1]
            vx, vy = p2[0] - p1[0], p2[1] - p1[1]
            lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
            if lu < EPS or lv < EPS:
                out.append(p1)
                continue
            ux, uy, vx, vy = ux / lu, uy / lu, vx / lv, vy / lv
            if abs(ux * vy - uy * vx) < 0.5:        # quase reto: mantem o ponto
                out.append(p1)
                continue
            r = min(radius, lu / 2.0, lv / 2.0)
            a = (p1[0] - ux * r, p1[1] - uy * r)
            b = (p1[0] + vx * r, p1[1] + vy * r)
            for j in range(steps + 1):
                t = j / steps
                w0, w1, w2 = (1 - t) ** 2, 2 * t * (1 - t), t * t
                out.append((w0 * a[0] + w1 * p1[0] + w2 * b[0],
                            w0 * a[1] + w1 * p1[1] + w2 * b[1]))
        out.append(points[-1])
        return out


def plan_route(city, start, end, penalties=None):
    """Atalho para calcular uma rota única."""
    return Router(city).plan(start, end, penalties=penalties)