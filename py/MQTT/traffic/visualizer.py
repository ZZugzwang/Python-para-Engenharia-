"""Visualizador estilo Zelda GBA (Minish Cap / Link to the Past) com pygame.

Drop-in para traffic.visualizer.run_visual: mesma assinatura, nenhum asset externo
(todo o pixel art é desenhado por código).

    pip install pygame-ce

Mundo
  * grade de tiles 8x8: grama, ruas de terra (duas faixas, tons diferentes por sentido,
    setinhas no chão), árvores e casinhas nos quarteirões
  * carros = carroças puxadas por cavalo (cor do toldo = estado)
  * passageiros = aldeões; destino = rupia brilhando (mesma cor do aldeão)
HUD
  * painel de legenda à direita (símbolos + contagem ao vivo)
  * topo: corações = entregas concluídas, rupia = entregas/total, tempo e velocidade
  * base: caixa de diálogo com os eventos em efeito máquina de escrever
Teclas: ESPAÇO pausa | ↑/↓ velocidade | F ou F11 tela cheia | ESC fecha
"""
import bisect
import math
import os
import random
from collections import deque

import pygame

TILE = 8
HUD_H = 30
DLG_H = 60
STREET_T = 4                    # rua = 4 tiles (2 por faixa)
BLOCK_T = 6                     # quarteirão = 6x6 tiles
PITCH = STREET_T + BLOCK_T      # distância entre inícios de ruas, em tiles
SS = 2                          # escala dos sprites (carros, pessoas, casas...)
LEG_W = 176                     # largura do painel de legenda
LEG_MIN_H = 372                 # altura mínima da área central (cabe a legenda)

# ---- Paleta ----
GRASS = [(88, 176, 48), (82, 168, 44), (94, 184, 54)]
GRASS_DK, GRASS_LT = (56, 128, 32), (132, 210, 76)
DIRT_POS, DIRT_NEG, DIRT_X = (216, 180, 112), (198, 158, 94), (207, 169, 103)
PEBBLE, PEBBLE_LT, EDGE, ARROW = (166, 128, 72), (234, 210, 152), (116, 86, 44), (150, 110, 58)
OUTLINE = (40, 24, 16)
HUD_BG, HUD_LINE = (28, 36, 28), (176, 132, 64)

STATE_COLOR = {
    "parked": (150, 162, 184),
    "to_pickup": (244, 176, 40),
    "at_pickup": (244, 176, 40),
    "on_trip": (72, 200, 96),
}
RUPEES = [(64, 200, 88), (72, 120, 232), (232, 64, 64), (168, 88, 224), (240, 150, 40)]

# ---- Sprites (ASCII) ----
CART = [  # virado para leste (15x7): carroça coberta + cavalo
    ".www....www....",
    ".kkkkkkkkkk....",
    ".kCCcCCcCCkBBB.",
    ".kCCcCCcCCkBBBH",
    ".kCCcCCcCCkBBB.",
    ".kkkkkkkkkk....",
    ".www....www....",
]
VILLAGER = [
    "..ggg..",
    ".ggggg.",
    ".sssss.",
    ".sesse.",
    "..sss..",
    ".ttttt.",
    "sttttts",
    ".tbbbt.",
    ".ttttt.",
    ".oo.oo.",
]
HEART = [
    ".kk.kk.",
    "kRrkrrk",
    "krrrrrk",
    "krrrrrk",
    ".krrrk.",
    "..krk..",
]
RUPEE = [
    "..k..",
    ".kLk.",
    "kLCCk",
    "kLCCk",
    "kLCCk",
    "kLCCk",
    "kCCCk",
    ".kCk.",
    "..k..",
]
TREE = [
    "..kkkk..",
    ".kGGGGk.",
    "kGgGGGGk",
    "kGGGGgGk",
    "kGGgGGGk",
    ".kGGGGk.",
    "..kttk..",
    "..kttk..",
]


def _shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def _sprite(rows, pal, scale=SS):
    s = pygame.Surface((len(rows[0]), len(rows)), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            c = pal.get(ch)
            if c:
                s.set_at((x, y), c)
    return pygame.transform.scale(s, (s.get_width() * scale, s.get_height() * scale)) if scale > 1 else s


def _font(size, bold=True):
    for name in ("dejavusansmono", "consolas", "couriernew", "menlo", "liberationmono"):
        path = pygame.font.match_font(name, bold=bold)
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.Font(None, size + 5)


class _Axis:
    """Mapa real -> pixel linear por trechos: cada rua vira exatamente 2 tiles (16 px)."""

    def __init__(self, centers, half, length, size):
        pts = [(0.0, 0.0)]
        for i, c in enumerate(sorted(centers)):
            a = (1 + PITCH * i) * TILE
            pts += [(c - half, float(a)), (c + half, float(a + STREET_T * TILE))]
        pts.append((float(length), float(size)))
        self.k = [p[0] for p in pts]
        self.v = [p[1] for p in pts]

    def __call__(self, t):
        k, v = self.k, self.v
        if t <= k[0]:
            return v[0]
        if t >= k[-1]:
            return v[-1]
        i = bisect.bisect_right(k, t) - 1
        span = k[i + 1] - k[i]
        return v[i] if span <= 1e-9 else v[i] + (v[i + 1] - v[i]) * (t - k[i]) / span


class _CenterAxis(_Axis):
    """Mapa linear entre centros de cruzamentos (velocidade visual uniforme ao longo da rua)."""

    def __init__(self, base, centers, length, size):
        cs = sorted(centers)
        self.k = [0.0] + cs + [float(length)]
        self.v = [0.0] + [base(c) for c in cs] + [float(size)]


class ZeldaView:
    def __init__(self, sim, city, people):
        self.sim, self.city, self.people = sim, city, people
        self.t = 0.0
        self.views = {}
        self.prev_person = {}
        self.known_cars = None
        self.msgs = deque(["Welcome to Hyrule Rides!"])
        self.cur, self.last, self.shown, self.hold = None, "", 0.0, 0.0
        self.announced_end = False

        self.nx, self.ny = len(city.verticals), len(city.horizontals)
        self.tx, self.ty = PITCH * self.nx - 4, PITCH * self.ny - 4
        self.mw, self.mh = self.tx * TILE, self.ty * TILE
        self.body_h = max(self.mh, LEG_MIN_H)
        self.w, self.h = self.mw + LEG_W, HUD_H + self.body_h + DLG_H
        half = city.lane_width
        self.ax = _Axis([v.centerline for v in city.verticals], half, city.width, self.mw)
        self.ay = _Axis([h.centerline for h in city.horizontals], half, city.height, self.mh)
        self.axs = _CenterAxis(self.ax, [v.centerline for v in city.verticals], city.width, self.mw)
        self.ays = _CenterAxis(self.ay, [h.centerline for h in city.horizontals], city.height, self.mh)

        self.f_txt, self.f_tiny = _font(11), _font(9)
        self._sprites()
        self.base = self._build_map()
        self.legend, self.live_y = self._build_legend()
        self.canvas = pygame.Surface((self.w, self.h))

    # ------------------------------------------------------------ sprites
    def _sprites(self):
        self.cart_cache = {}
        self.villagers = [
            _sprite(VILLAGER, {"g": (48, 160, 56), "s": (248, 208, 160), "e": OUTLINE,
                               "t": c, "b": (120, 72, 32), "o": (96, 56, 28)})
            for c in RUPEES
        ]
        self.rupees = [
            _sprite(RUPEE, {"k": OUTLINE, "L": _shade(c, 1.6), "C": c}) for c in RUPEES
        ]
        red = {"k": OUTLINE, "r": (232, 48, 48), "R": (255, 168, 168)}
        gray = {"k": OUTLINE, "r": (112, 86, 98), "R": (112, 86, 98)}
        self.heart_full, self.heart_empty = _sprite(HEART, red), _sprite(HEART, gray)
        tpal = {"k": (20, 56, 24), "G": (40, 132, 48), "g": (72, 176, 72), "t": (112, 72, 36)}
        self.tree = _sprite(TREE, tpal)                 # 16x16 (blocos)
        self.bush = _sprite(TREE, tpal, scale=1)        # 8x8 (margens)
        self.house = pygame.transform.scale(self._make_house(), (32, 32))

    @staticmethod
    def _make_house():
        s = pygame.Surface((16, 16), pygame.SRCALPHA)
        d = pygame.draw
        d.rect(s, (70, 44, 30), (1, 6, 14, 10))
        d.rect(s, (240, 224, 176), (2, 7, 12, 8))
        d.polygon(s, (96, 24, 24), [(0, 7), (8, 0), (16, 7)])
        d.polygon(s, (208, 60, 52), [(2, 6), (8, 1), (14, 6)])
        d.rect(s, (150, 150, 164), (11, 1, 2, 3))
        d.rect(s, (120, 72, 36), (6, 10, 4, 5))
        d.rect(s, (120, 178, 226), (3, 9, 2, 3))
        d.rect(s, (120, 178, 226), (11, 9, 2, 3))
        return s

    def _cart(self, color, angle=0.0):
        """Carroça rotacionada para `angle` (radianos, 0 = leste, anti-horário). Aceita 'E' p/ a legenda."""
        if isinstance(angle, str):
            angle = {"E": 0.0, "N": math.pi / 2, "W": math.pi, "S": -math.pi / 2}[angle]
        deg = (int(round(math.degrees(angle) / 5.0)) * 5) % 360      # cache em passos de 5 graus
        key = (color, deg)
        if key not in self.cart_cache:
            pal = {"k": OUTLINE, "C": _shade(color, 0.8), "c": _shade(color, 1.35), "w": (92, 58, 32),
                   "B": (156, 94, 52), "H": (110, 64, 34)}
            s = _sprite(CART, pal)
            if deg:
                s = pygame.transform.rotate(s, deg)
            self.cart_cache[key] = s
        return self.cart_cache[key]

    # ------------------------------------------------------------ mapa estático
    def _build_map(self):
        rng = random.Random(7)
        TX, TY = self.tx, self.ty
        vcol, hrow = {}, {}          # tile -> (faixa, índice 0..3 dentro da rua)
        for i in range(self.nx):
            s0 = 1 + PITCH * i
            for k in range(STREET_T):
                vcol[s0 + k] = ("S" if k < 2 else "N", k)    # esquerda = sul, direita = norte
        for i in range(self.ny):
            s0 = 1 + PITCH * i
            for k in range(STREET_T):
                hrow[s0 + k] = ("E" if k < 2 else "W", k)    # de baixo p/ cima: leste, oeste

        def road(x, y):
            return x in vcol or y in hrow

        def pix(x, y):  # tile (y de baixo p/ cima) -> pixel de canto superior esquerdo
            return x * TILE, (TY - 1 - y) * TILE

        surf = pygame.Surface((self.mw, self.mh))
        for ty in range(TY):
            for tx in range(TX):
                px, py = pix(tx, ty)
                if not road(tx, ty):
                    surf.fill(rng.choice(GRASS), (px, py, TILE, TILE))
                    for _ in range(3):
                        surf.set_at((px + rng.randrange(8), py + rng.randrange(8)), GRASS_DK)
                    surf.set_at((px + rng.randrange(8), py + rng.randrange(8)), GRASS_LT)
                    if rng.random() < 0.05:
                        surf.set_at((px + rng.randrange(1, 7), py + rng.randrange(1, 7)),
                                    rng.choice([(255, 255, 255), (255, 224, 64), (255, 128, 176)]))
                    continue
                if tx in vcol and ty in hrow:
                    col = DIRT_X
                else:
                    lane = hrow[ty][0] if ty in hrow else vcol[tx][0]
                    col = DIRT_POS if lane in ("E", "N") else DIRT_NEG
                surf.fill(col, (px, py, TILE, TILE))
                for _ in range(4):
                    surf.set_at((px + rng.randrange(8), py + rng.randrange(8)), PEBBLE)
                surf.set_at((px + rng.randrange(8), py + rng.randrange(8)), PEBBLE_LT)

        # meio-fio e divisória tracejada no centro da rua
        for ty in range(TY):
            for tx in range(TX):
                if not road(tx, ty):
                    continue
                px, py = pix(tx, ty)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx_, ny_ = tx + dx, ty + dy
                    if 0 <= nx_ < TX and 0 <= ny_ < TY and not road(nx_, ny_):
                        for k in range(TILE):
                            x = px + (TILE - 1 if dx == 1 else 0) if dx else px + k
                            y = py + k if dx else py + (0 if dy == 1 else TILE - 1)
                            surf.set_at((x, y), EDGE)
                if tx in vcol and ty in hrow:
                    continue
                if ty in hrow and hrow[ty] == ("E", 1):      # topo da faixa leste
                    for k in range(TILE):
                        if (k // 2) % 2 == 0:
                            surf.set_at((px + k, py), PEBBLE_LT)
                if tx in vcol and vcol[tx] == ("N", 2):      # borda esquerda da faixa norte
                    for k in range(TILE):
                        if (k // 2) % 2 == 0:
                            surf.set_at((px, py + k), PEBBLE_LT)

        # setas de sentido no centro de cada faixa
        for i in range(self.ny):
            s0 = 1 + PITCH * i
            for tx in range(2, TX - 2):
                if tx not in vcol and tx % 3 == 0:
                    self._arrow(surf, tx * TILE + 4, pix(0, s0)[1], "E")
                    self._arrow(surf, tx * TILE + 4, pix(0, s0 + 2)[1], "W")
        for i in range(self.nx):
            s0 = 1 + PITCH * i
            for ty in range(2, TY - 2):
                if ty not in hrow and ty % 3 == 0:
                    self._arrow(surf, (s0 + 1) * TILE, pix(0, ty)[1] + 4, "S")
                    self._arrow(surf, (s0 + 3) * TILE, pix(0, ty)[1] + 4, "N")

        # decoração: cada quarteirão = grade 3x3 de células de 2x2 tiles
        for bi in range(1, self.nx):
            for bj in range(1, self.ny):
                x0, y0 = PITCH * bi - 5, PITCH * bj - 5
                free = {(a, b) for a in range(3) for b in range(3)}
                if rng.random() < 0.9:
                    a, b = rng.randint(0, 1), rng.randint(0, 1)
                    for da in (0, 1):
                        for db in (0, 1):
                            free.discard((a + da, b + db))
                    surf.blit(self.house, pix(x0 + 2 * a, y0 + 2 * b + 3))
                cells = sorted(free)
                rng.shuffle(cells)
                for a, b in cells[:rng.randint(2, 4)]:
                    surf.blit(self.tree, pix(x0 + 2 * a, y0 + 2 * b + 1))
        for ty in range(TY):
            for tx in range(TX):
                edge = tx in (0, TX - 1) or ty in (0, TY - 1)
                if edge and not road(tx, ty) and rng.random() < 0.5:
                    surf.blit(self.bush, pix(tx, ty))
        return surf

    @staticmethod
    def _arrow(surf, cx, cy, lane):
        pts = [(u, 0) for u in range(-3, 4)] + [(2, -1), (2, 1), (1, -2), (1, 2)]
        for u, v in pts:
            x, y = {"E": (cx + u, cy + v), "W": (cx - u, cy + v),
                    "N": (cx + v, cy - u), "S": (cx + v, cy + u)}[lane]
            surf.set_at((x, y), ARROW)

    # ------------------------------------------------------------ legenda
    def _build_legend(self):
        surf = pygame.Surface((LEG_W, self.body_h))
        surf.fill((22, 30, 24))
        pygame.draw.rect(surf, HUD_LINE, surf.get_rect(), 1)
        st = {"y": 6}

        def head(txt):
            self._text(surf, self.f_tiny, txt, 8, st["y"], (255, 232, 160))
            pygame.draw.line(surf, (90, 70, 40), (8, st["y"] + 12), (LEG_W - 8, st["y"] + 12))
            st["y"] += 16

        def row(icon, txt, h=18):
            if icon is not None:
                surf.blit(icon, (26 - icon.get_width() // 2, st["y"] + (h - icon.get_height()) // 2))
            self._text(surf, self.f_tiny, txt, 48, st["y"] + (h - self.f_tiny.get_height()) // 2,
                       (232, 236, 248))
            st["y"] += h

        def swatch(color, lane):
            sw = pygame.Surface((24, 14))
            sw.fill(color)
            pygame.draw.rect(sw, EDGE, sw.get_rect(), 1)
            self._arrow(sw, 12, 7, lane)
            return sw

        def chip(text, border):
            img = self.f_tiny.render(text, False, (255, 255, 255))
            c = pygame.Surface((img.get_width() + 4, img.get_height() + 1))
            c.fill((16, 16, 40))
            pygame.draw.rect(c, border, c.get_rect(), 1)
            c.blit(img, (2, 0))
            return c

        head("LEGEND")
        row(self._cart(STATE_COLOR["parked"], "E"), "Wagon: parked", 20)
        row(self._cart(STATE_COLOR["to_pickup"], "E"), "Wagon: to pickup", 20)
        row(self._cart(STATE_COLOR["on_trip"], "E"), "Wagon: on a trip", 20)
        row(chip("C3", STATE_COLOR["on_trip"]), "Wagon id (C#)")
        st["y"] += 4
        row(self.villagers[0], "Passenger", 24)
        row(chip("p3", RUPEES[0]), "Passenger id (p#)")
        row(None, "")
        st["y"] -= 18
        self._text(surf, self.f_txt, "!", 22, st["y"] + 1, (255, 240, 80))
        self._text(surf, self.f_tiny, "Waiting for a ride", 48, st["y"] + 3, (232, 236, 248))
        st["y"] += 18
        row(self.rupees[1], "Destination rupee", 22)
        row(self.heart_full, "Deliveries done", 16)
        st["y"] += 4
        row(swatch(DIRT_POS, "E"), "Lane: East / North")
        row(swatch(DIRT_NEG, "W"), "Lane: West / South")
        self._text(surf, self.f_tiny, "Traffic keeps right;", 8, st["y"] + 1, (190, 200, 220))
        self._text(surf, self.f_tiny, "arrows show the way.", 8, st["y"] + 11, (190, 200, 220))
        st["y"] += 28
        head("LIVE")
        live_y = st["y"]
        st["y"] += 36
        head("KEYS")
        for line in ("SPACE  pause", "UP/DN  speed", "F      fullscreen", "ESC    quit"):
            self._text(surf, self.f_tiny, line, 8, st["y"], (190, 200, 220))
            st["y"] += 11
        return surf, live_y

    def _draw_legend_live(self, c, snaps):
        counts = {"waiting_car": 0, "car_assigned": 0, "in_car": 0, "arrived": 0}
        for p in self.people:
            k = p.snapshot()["state"]
            if k in counts:
                counts[k] += 1
        busy = sum(1 for s in snaps.values() if s["state"] != "parked")
        lines = (f"Wagons  {len(snaps)} ({busy} busy)",
                 f"Waiting {counts['waiting_car'] + counts['car_assigned']}  Riding {counts['in_car']}",
                 f"Done    {counts['arrived']}/{len(self.people)}")
        for i, line in enumerate(lines):
            self._text(c, self.f_tiny, line, self.mw + 8, HUD_H + self.live_y + i * 11, (255, 255, 255))

    # ------------------------------------------------------------ eventos / diálogo
    def _say(self, text):
        self.msgs.append(text)

    def _detect_events(self, snaps, external):
        ids = set(snaps)
        if self.known_cars is not None:
            for cid in sorted(ids - self.known_cars):
                self._say(f"A new wagon, C{cid}, joined the road!")
            for cid in sorted(self.known_cars - ids):
                self._say(f"Wagon C{cid} left the road.")
        self.known_cars = ids

        for p in self.people:
            s = p.snapshot()
            old = self.prev_person.get(p.id)
            if s["state"] != old:
                cid = s["car_id"]
                if s["state"] == "waiting_car":
                    self._say(f"{p.id} is waiting for a ride...")
                elif s["state"] == "car_assigned":
                    self._say(f"Wagon C{cid} is on its way to pick up {p.id}!")
                elif s["state"] == "in_car":
                    self._say(f"{p.id} hopped aboard wagon C{cid}!")
                elif s["state"] == "arrived":
                    self._say(f"{p.id} reached the destination. Rupee collected!")
                self.prev_person[p.id] = s["state"]

    def _tick_dialog(self, dt):
        if self.cur is None and self.msgs:
            self.cur, self.shown, self.hold = self.msgs.popleft(), 0.0, 0.0
        if self.cur is None:
            return
        backlog = len(self.msgs)
        if self.shown < len(self.cur):
            self.shown += 40.0 * (1 + 1.5 * backlog) * dt
        else:
            self.hold += dt
            if self.msgs and self.hold >= max(0.2, 1.5 - 0.3 * backlog):
                self.last = self.cur
                self.cur, self.shown, self.hold = self.msgs.popleft(), 0.0, 0.0

    def _wrap(self, text, width):
        lines, line = [], ""
        for word in text.split():
            trial = (line + " " + word).strip()
            if self.f_txt.size(trial)[0] <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        return lines + [line] if line else lines

    # ------------------------------------------------------------ desenho
    def _text(self, surf, font, s, x, y, col, center=False, shadow=(16, 16, 32)):
        img, sh = font.render(s, False, col), font.render(s, False, shadow)
        if center:
            x -= img.get_width() // 2
        surf.blit(sh, (x + 1, y + 1))
        surf.blit(img, (x, y))

    def _to_px(self, p):
        return self.ax(p[0]), self.mh - self.ay(p[1])

    def _collect(self):
        sim = self.sim
        local = sim.cars_list() if hasattr(sim, "cars_list") else []
        snaps = {}
        for car in local:
            s = car.snapshot()
            if s["id"] is not None:
                snaps[s["id"]] = s
        external = set()
        for cid, info in sim.central.cars_snapshot().items():
            if cid not in snaps and info["position"] is not None:
                snaps[cid] = {"id": cid, "position": info["position"], "speed": info["speed"],
                              "state": "on_trip" if info["busy"] else "parked"}
                external.add(cid)
        return snaps, external

    def _car_view(self, cid, raw):
        v = self.views.get(cid)
        if v is None:
            streets = self.city.street_at(raw)
            heading = (1.0, 0.0)
            if streets:
                d = float(streets[0].lane_of(raw))
                heading = (d, 0.0) if streets[0].orientation == "H" else (0.0, d)
            v = self.views[cid] = {"pos": None, "raw": None, "heading": heading, "parked": 0}
        return v

    def frame(self, dt, finished=False, paused=False, speed=1.0):
        self.t += dt
        snaps, external = self._collect()
        self._detect_events(snaps, external)
        if finished and not self.announced_end:
            self.announced_end = True
            done = sum(1 for p in self.people if p.snapshot()["state"] == "arrived")
            self._say("All rides complete! Well done, hero!" if done == len(self.people)
                      else f"Time is up! {done} of {len(self.people)} rides done.")
        self._tick_dialog(dt)

        world = self.base.copy()
        self._draw_rupees(world)
        self._draw_people(world)
        self._draw_cars(world, snaps, external, dt)

        c = self.canvas
        c.fill(HUD_BG)
        c.blit(world, (0, HUD_H))
        c.blit(self.legend, (self.mw, HUD_H))
        self._draw_legend_live(c, snaps)
        self._draw_hud(c, paused, speed)
        self._draw_dialog(c)
        return c

    def _chip(self, surf, text, cx, y, fg, border):
        """Rótulo com fundo escuro e borda colorida, bem legível sobre o mapa."""
        img = self.f_tiny.render(text, False, fg)
        w, h = img.get_width() + 4, img.get_height() + 1
        box = pygame.Rect(0, 0, w, h)
        box.midtop = (int(cx), int(y))
        pygame.draw.rect(surf, (16, 16, 40), box)
        pygame.draw.rect(surf, border, box, 1)
        surf.blit(img, (box.x + 2, box.y))

    def _draw_rupees(self, world):
        for i, p in enumerate(self.people):
            s = p.snapshot()
            if s["state"] == "arrived":
                continue
            x, y = self._to_px(s["destination"])
            x, y = int(x), int(y)
            bob = round(math.sin(self.t * 4 + i) * 2)
            spr = self.rupees[i % len(self.rupees)]
            world.blit(spr, (x - spr.get_width() // 2, y - spr.get_height() + 2 + bob))
            if int(self.t * 3 + i) % 3 == 0:      # brilhinho
                for dx, dy in ((-9, -16), (9, -10), (-7, -2)):
                    pygame.draw.rect(world, (255, 255, 255), (x + dx, y + dy + bob, 2, 2))
            self._chip(world, p.id, x, y + 4, (255, 236, 180), RUPEES[i % len(RUPEES)])

    def _draw_people(self, world):
        for i, p in enumerate(self.people):
            s = p.snapshot()
            if s["state"] == "in_car":
                continue
            x, y = self._to_px(s["position"])
            x, y = int(x), int(y)
            spr = self.villagers[i % len(self.villagers)]
            pygame.draw.ellipse(world, (40, 90, 30), (x - 6, y - 3, 12, 6))       # sombra
            world.blit(spr, (x - spr.get_width() // 2, y - spr.get_height() + 2))
            if s["state"] == "waiting_car" and int(self.t * 2.5) % 2 == 0:
                self._text(world, self.f_txt, "!", x - 2, y - spr.get_height() - 12, (255, 240, 80))
            self._chip(world, p.id, x, y + 3, (255, 255, 255), RUPEES[i % len(RUPEES)])

    def _draw_cars(self, world, snaps, external, dt):
        for gone in [cid for cid in self.views if cid not in snaps]:
            del self.views[gone]
        k = 1.0 - math.exp(-dt * 10.0)
        curb = STREET_T * TILE / 2 + 6          # vaga no acostamento
        draw = []
        for cid in sorted(snaps):
            snap = snaps[cid]
            rx, ry = snap["position"]
            v = self._car_view(cid, (rx, ry))
            if v["raw"] is not None:
                dx, dy = rx - v["raw"][0], ry - v["raw"][1]
                d = math.hypot(dx, dy)
                if d > 0.25:
                    v["heading"] = (dx / d, dy / d)
            v["raw"] = (rx, ry)

            # Ângulo visual: gira gradualmente (caminho mais curto) em direção ao heading real
            target = math.atan2(v["heading"][1], v["heading"][0])
            if "ang" not in v:
                v["ang"] = target
            diff = (target - v["ang"] + math.pi) % (2.0 * math.pi) - math.pi
            v["ang"] += diff * (1.0 - math.exp(-dt * 9.0))
            hx, hy = math.cos(v["ang"]), math.sin(v["ang"])
            wx = hx * hx                 # 1 = horizontal, 0 = vertical (transicao gradual na curva)
            X = wx * self.axs(rx) + (1.0 - wx) * self.ax(rx)
            Y = self.mh - ((1.0 - wx) * self.ays(ry) + wx * self.ay(ry))
            if snap["state"] == "parked":
                v["parked"] += 1
                streets = self.city.street_at((rx, ry))
                if v["parked"] >= 5 and len(streets) == 1:
                    st = streets[0]
                    if st.orientation == "H":
                        cy = self.mh - self.ay(st.centerline)
                        Y = cy + (-curb if ry > st.centerline else curb)
                    else:
                        cx = self.ax(st.centerline)
                        X = cx + (curb if rx > st.centerline else -curb)
            else:
                v["parked"] = 0

            if v["pos"] is None or math.hypot(X - v["pos"][0], Y - v["pos"][1]) > 60:
                v["pos"] = [X, Y]
            else:
                a = 0.5 * k if snap["state"] == "parked" else k
                v["pos"][0] += (X - v["pos"][0]) * a
                v["pos"][1] += (Y - v["pos"][1]) * a

            color = STATE_COLOR.get(snap["state"], (96, 176, 232))
            draw.append((v["pos"][1], cid, self._cart(color, v["ang"]), v["pos"], color))

        for _, cid, spr, pos, color in sorted(draw, key=lambda d: d[0]):
            x, y = int(round(pos[0])), int(round(pos[1]))
            world.blit(spr, (x - spr.get_width() // 2, y - spr.get_height() // 2))
        for _, cid, spr, pos, color in draw:
            x, y = int(round(pos[0])), int(round(pos[1]))
            self._chip(world, f"C{cid}", x, y - spr.get_height() // 2 - 12, (255, 255, 255), color)

    def _draw_hud(self, c, paused, speed):
        pygame.draw.line(c, HUD_LINE, (0, HUD_H - 1), (self.w, HUD_H - 1))
        total = max(1, len(self.people))
        done = sum(1 for p in self.people if p.snapshot()["state"] == "arrived")
        hearts = min(total, 24)
        filled = round(done / total * hearts)
        for i in range(hearts):
            c.blit(self.heart_full if i < filled else self.heart_empty, (4 + i * 16, 14))
        self._text(c, self.f_tiny, "DELIVERIES", 4, 1, (255, 232, 160))
        label = f"{done}/{len(self.people)}"
        rx = self.w - 4 - self.f_txt.size(label)[0]
        self._text(c, self.f_txt, label, rx, 14, (255, 255, 255))
        c.blit(self.rupees[0], (rx - 14, 10))
        info = f"T {self.sim.time:5.1f}s  x{speed:g}" + ("  PAUSE" if paused else "")
        self._text(c, self.f_tiny, info, self.w - 4 - self.f_tiny.size(info)[0], 1, (200, 220, 255))

    def _draw_dialog(self, c):
        y0 = HUD_H + self.body_h
        c.fill((16, 16, 40), (0, y0, self.w, DLG_H))
        r = pygame.Rect(3, y0 + 3, self.w - 6, DLG_H - 6)
        pygame.draw.rect(c, (232, 232, 248), r, border_radius=4)
        pygame.draw.rect(c, (36, 60, 140), r.inflate(-4, -4), border_radius=3)
        pygame.draw.rect(c, (96, 128, 216), r.inflate(-6, -6), 1, border_radius=3)
        text = self.cur if self.cur is not None else self.last
        n = int(self.shown) if self.cur is not None else len(text)
        lines, left = self._wrap(text, r.w - 24), n
        lh = self.f_txt.get_linesize()
        for i, line in enumerate(lines[:3]):
            part = line[:max(0, left)]
            left -= len(line) + 1
            if part:
                self._text(c, self.f_txt, part, r.x + 10, r.y + 8 + i * lh, (255, 255, 255),
                           shadow=(8, 16, 64))
        if self.cur is not None and self.shown >= len(self.cur) and int(self.t * 3) % 2 == 0:
            bx, by = r.right - 14, r.bottom - 11
            pygame.draw.polygon(c, (255, 255, 255), [(bx, by), (bx + 7, by), (bx + 3, by + 5)])


def run_visual(sim, city, cars, people, duration=600, stop_when=None, steps_per_frame=2):
    """Roda o Simulator sincronizado com a janela. Mesma assinatura do visualizer original.

    steps_per_frame mantém o significado antigo: velocidade inicial = steps_per_frame x tempo real.
    Teclas: ESPAÇO pausa | ↑/↓ velocidade | F ou F11 tela cheia | ESC fecha.
    """
    pygame.init()
    view = ZeldaView(sim, city, people)

    info = pygame.display.Info()
    avail_w = info.current_w if info.current_w and info.current_w > 0 else 1400
    avail_h = info.current_h if info.current_h and info.current_h > 0 else 900
    scale = float(os.environ.get("ZELDA_SCALE", 0)) or max(
        1.0, min((avail_h - 100) / view.h, (avail_w - 40) / view.w))
    win_size = (int(view.w * scale), int(view.h * scale))
    screen = pygame.display.set_mode(win_size, pygame.RESIZABLE)
    pygame.display.set_caption("Hyrule Rides - Traffic Simulation")

    clock = pygame.time.Clock()
    dt = sim.settings.dt
    speed, budget = float(steps_per_frame), 0.0
    paused = finished = fullscreen = False
    running = True

    def done():
        return sim.time >= duration or (stop_when is not None and stop_when())

    while running:
        real_dt = min(clock.tick(30) / 1000.0, 0.1)
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE):
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_SPACE:
                    paused = not paused
                elif ev.key in (pygame.K_f, pygame.K_F11):
                    fullscreen = not fullscreen
                    if fullscreen:
                        win_size = screen.get_size()
                        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                    else:
                        screen = pygame.display.set_mode(win_size, pygame.RESIZABLE)
                elif ev.key in (pygame.K_UP, pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    speed = min(32.0, speed * 1.5 if speed < 4 else speed + 2)
                elif ev.key in (pygame.K_DOWN, pygame.K_MINUS, pygame.K_KP_MINUS):
                    speed = max(0.5, speed / 1.5 if speed < 4 else speed - 2)
            elif ev.type == pygame.VIDEORESIZE and not fullscreen:
                screen = pygame.display.set_mode(ev.size, pygame.RESIZABLE)

        if not paused and not finished:
            budget += real_dt * speed
            n = 0
            while budget >= dt and n < 40:
                if done():
                    finished = True
                    break
                sim.step()
                budget -= dt
                n += 1
            if n >= 40:
                budget = 0.0
            if not finished and done():
                finished = True

        frame = view.frame(real_dt, finished, paused, round(speed, 2))
        sw, sh = screen.get_size()
        sc = min(sw / view.w, sh / view.h)
        size = (max(1, int(view.w * sc)), max(1, int(view.h * sc)))
        screen.fill((8, 8, 16))
        screen.blit(pygame.transform.scale(frame, size), ((sw - size[0]) // 2, (sh - size[1]) // 2))
        pygame.display.flip()

    pygame.quit()
    return sim.time