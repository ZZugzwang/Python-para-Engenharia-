"""planejamento de rota (simples pra dedeu).

etapa 1 ignora as faixas: vira no meio do cruzamento.
"""
import math


def _dist(a, b):
    return math.dist(a, b)


def _candidates(city, a, b, end):
    if a == b:                                       # mesma rua: linha reta
        return [[end]]

    if a.orientation != b.orientation:               # perpendicular: uma curva
        v, h = (a, b) if a.orientation == "V" else (b, a)
        return [[(v.centerline, h.centerline), end]]

    # rua paralela
    result = []
    if a.orientation == "H":
        for v in city.verticals:
            result.append([(v.centerline, a.centerline), (v.centerline, b.centerline), end])
    else:
        for h in city.horizontals:
            result.append([(a.centerline, h.centerline), (b.centerline, h.centerline), end])
    return result


def _clean(start, points):
    
    cleaned, previous = [], start
    for p in points:
        if _dist(previous, p) > 1e-9:
            cleaned.append(p)
            previous = p
    return cleaned


def _length(start, points):
    total, previous = 0.0, start
    for p in points:
        total += _dist(previous, p)
        previous = p
    return total


def plan_route(city, start, end):
    start = (float(start[0]), float(start[1]))
    end = (float(end[0]), float(end[1]))
    if _dist(start, end) < 1e-9:
        return []

    start_streets = city.street_at(start)
    end_streets = city.street_at(end)
    if not start_streets:
        raise ValueError(f"{start} não esta na cidade")
    if not end_streets:
        raise ValueError(f"{end} não esta na cidade")

    best = None
    for a in start_streets:
        for b in end_streets:
            for points in _candidates(city, a, b, end):
                points = _clean(start, points)
                if best is None or _length(start, points) < _length(start, best):
                    best = points
    return best