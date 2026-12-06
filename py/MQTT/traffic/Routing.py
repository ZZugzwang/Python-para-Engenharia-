"""planejamento de rota (resenha 2: respeita as faixas).

O trânsito é pela direita, então cada rua tem duas faixas:
    horizontal: +1 = leste (faixa de baixo),  -1 = oeste (faixa de cima)
    vertical:   +1 = norte (lado leste),      -1 = sul (lado oeste)

A busca anda por "paradas": cada faixa tem uma parada por rua que cruza
e uma em cada ponta da rua. O carro pode
    * seguir     para a proxima parada a frente,
    * virar      para qualquer faixa da rua que cruza (nas paradas de cruzamento),
    * retornar   só na ponta da rua.
Quem acabou de virar não pode virar de novo antes de passar por outra parada
(senão teria retorno de graça no meio do cruzamento).

Os waypoints são os cantos onde as linhas de centro das faixas se cruzam,
então o carro que segue eles fica na faixa. O ultimo waypoint é o endereço.
"""
import heapq
import itertools
import math

EPS = 1e-9
INF = float("inf")


class Router:
    def __init__(self, city):
        self.city = city
        self._stops = {}      # rua -> coordenada (ao longo da rua) de cada parada
        self._cross = {}      # rua -> ruas que cruzam, na ordem das paradas
        for h in city.horizontals:
            self._add(h, sorted(city.verticals, key=lambda v: v.centerline))
        for v in city.verticals:
            self._add(v, sorted(city.horizontals, key=lambda h: h.centerline))

    def _add(self, street, crossing):
        lo, hi = street.axis_range
        self._stops[street] = [lo] + [c.centerline for c in crossing] + [hi]
        self._cross[street] = crossing

    # ------------------------------------------------------------------
    def plan(self, start, end):
        """Waypoints de start até end (sem o start, com o end).
        Os dois pontos precisam estar numa rua."""
        start = (float(start[0]), float(start[1]))
        end = (float(end[0]), float(end[1]))
        if math.dist(start, end) < EPS:
            return []

        start_streets = self.city.street_at(start)
        end_streets = self.city.street_at(end)
        if not start_streets:
            raise ValueError(f"{start} não esta na cidade")
        if not end_streets:
            raise ValueError(f"{end} não esta na cidade")

        dist, prev, origin = self._search(start, start_streets)

        best = None        # (custo, caminho, (rua, dir, s0), (rua, dir, t))
        for a in start_streets:
            d0, s0 = a.lane_of(start), a.axis_coord(start)
            for b in end_streets:
                db, t = b.lane_of(end), b.axis_coord(end)

                # mesma faixa e o endereço esta a frente: vai direto
                if a == b and d0 == db and (t - s0) * d0 >= -EPS:
                    cost = abs(t - s0)
                    if best is None or cost < best[0]:
                        best = (cost, [], (a, d0, s0), (b, db, t))

                # senão chega na faixa do endereço vindo de uma parada atras dele
                for k, pos in enumerate(self._stops[b]):
                    if (pos - t) * db > EPS:             # parada passou do endereço
                        continue
                    for turned in (False, True):
                        state = (b, db, k, turned)
                        if state not in dist:
                            continue
                        cost = dist[state] + abs(t - pos)
                        if best is None or cost < best[0]:
                            path = self._path(state, prev)
                            best = (cost, path, origin[path[0]], (b, db, t))

        if best is None:
            raise ValueError(f"sem rota de {start} para {end}")
        _, path, (a, d0, s0), (b, db, t) = best
        return self._waypoints(start, end, path, a, d0, s0, b, db, t)

    # ------------------------------------------------------------------
    def _search(self, start, start_streets):
        """Dijkstra dos cafajestes """
        dist, prev, origin = {}, {}, {}
        heap, counter = [], itertools.count()

        for a in start_streets:
            d, s, stops = a.lane_of(start), a.axis_coord(start), self._stops[a]
            if d > 0:
                k = next(i for i, p in enumerate(stops) if p >= s - EPS)
            else:
                k = max(i for i, p in enumerate(stops) if p <= s + EPS)
            state = (a, d, k, False)
            cost = abs(stops[k] - s)
            if cost < dist.get(state, INF):
                dist[state] = cost
                origin[state] = (a, d, s)
                heapq.heappush(heap, (cost, next(counter), state))

        while heap:
            cost, _, state = heapq.heappop(heap)
            if cost > dist[state]:
                continue
            for nxt, step in self._neighbors(state):
                new = cost + step
                if new < dist.get(nxt, INF):
                    dist[nxt] = new
                    prev[nxt] = state
                    heapq.heappush(heap, (new, next(counter), nxt))
        return dist, prev, origin

    def _neighbors(self, state):
        street, d, k, turned = state
        stops = self._stops[street]
        out = []

        nk = k + d
        if 0 <= nk < len(stops):                                   # segue em frente
            out.append(((street, d, nk, False), abs(stops[nk] - stops[k])))
        else:                                                      # ponta da rua: retorno
            out.append(((street, -d, k, False), 0.0))

        if 1 <= k <= len(stops) - 2 and not turned:                # vira no cruzamento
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
        """ponto onde as linhas de centro de duas faixas perpendiculares se cruzam."""
        (sa, da), (sb, db) = lane_a, lane_b
        (h, dh), (v, dv) = ((sa, da), (sb, db)) if sa.orientation == "H" else ((sb, db), (sa, da))
        return (v.lane_offset(dv), h.lane_offset(dh))

    def _waypoints(self, start, end, path, a, d0, s0, b, db, t):
        points = [a.lane_point(d0, s0)]               # entra na faixa de partida
        lane = (a, d0)
        for street, d, _k, _turned in path:
            new = (street, d)
            if new == lane:
                continue
            if street == lane[0]:                     # retorno na ponta da rua
                lo, hi = street.axis_range
                axis = hi if lane[1] > 0 else lo
                points += [street.lane_point(lane[1], axis), street.lane_point(d, axis)]
            else:                                     # curva: canto das duas faixas
                points.append(self._corner(lane, new))
            lane = new
        points += [b.lane_point(db, t), end]          # fica na faixa até o endereço

        cleaned, previous = [], start                 # tira passos de tamanho zero
        for p in points:
            if math.dist(previous, p) > EPS:
                cleaned.append(p)
                previous = p
        return cleaned


def plan_route(city, start, end):
    """Atalho (cria um Router a cada chamada; melhor guardar um Router)."""
    return Router(city).plan(start, end)