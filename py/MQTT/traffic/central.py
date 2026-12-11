"""Central de controle do sistema de tráfego autônomo."""
import logging
import math
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from traffic.comm import CENTRAL
from traffic.Routing import Router

log = logging.getLogger(__name__)


@dataclass
class Ride:
    person_id: object
    pickup: tuple
    destination: tuple


@dataclass
class CarInfo:
    position: Optional[tuple] = None       # desconhecido até o primeiro relatório
    speed: float = 0.0
    preferred_speed: Optional[float] = None
    ride: Optional[Ride] = None            # None = estacionado / livre
    picked_up: bool = False                # True após embarque concluído
    usable: bool = True
    waypoints: list = field(default_factory=list)
    direction: tuple = (0.0, 0.0)          # vetor unitário de deslocamento
    commanded_speed: float = 0.0
    resync_time: float = 0.0               # tempo parado com velocidade comandada > 0
    last_report_time: float = 0.0

    @property
    def free(self):
        return self.ride is None and self.usable and self.position is not None

    @property
    def active(self):
        """Carros com corrida, rota ativa ou em movimento participam do anticolisão."""
        return self.position is not None and (
            self.ride is not None or bool(self.waypoints) or self.speed > 1e-3
        )


class Central:
    def __init__(self, comm, city, settings, traffic_penalty=800.0):
        self.comm = comm
        self.city = city
        self.settings = settings
        self.router = Router(city)
        self.traffic_penalty = float(traffic_penalty)
        self._lock = threading.Lock()
        self._cars = {}                    # car_id -> CarInfo
        self._pending = deque()            # corridas aguardando carro livre
        self._next_car_id = 1              # IDs nunca são reutilizados
        self.time = 0.0
        self.history = []                  # (time, car_id, (x, y), speed)

    def register(self):
        self.comm.register(CENTRAL, self)

    def update(self, dt):
        """Avança o relógio da central e executa o controle anti-colisão."""
        msgs = []
        with self._lock:
            self.time += dt
            self._avoid_collisions(dt, msgs)
        self._flush(msgs)

    def cars_snapshot(self):
        with self._lock:
            return {
                cid: {
                    "position": i.position,
                    "speed": i.speed,
                    "busy": i.ride is not None,
                }
                for cid, i in self._cars.items()
            }

    def dispatch_idle_car(self, car_id, target):
        """Envia um carro livre para um ponto da cidade mantendo o controle na Central."""
        msgs = []
        with self._lock:
            info = self._cars.get(car_id)
            if info is None or not info.free or bool(info.waypoints):
                return
            penalties = self._traffic_penalties(exclude_car_id=car_id)
            try:
                route = self.router.plan(info.position, target, penalties=penalties)
            except ValueError:
                return
            if not route:
                return
            cruise = self._cruise(info)
            info.waypoints = list(route)
            info.commanded_speed = cruise
            info.resync_time = 0.0
            self._update_direction_from_waypoints(info)
            msgs.append((self.comm.central_route, car_id, route))
            msgs.append((self.comm.central_set_speed, car_id, cruise))
        self._flush(msgs)

    # --- Handlers: mensagens vindas de carros e pessoas ---

    def on_car_register(self, car=None, preferred_speed=None):
        if preferred_speed is None and car is not None:
            preferred_speed = getattr(car, "preferred_speed", None)
        with self._lock:
            car_id = self._next_car_id
            self._next_car_id += 1
            self._cars[car_id] = CarInfo(preferred_speed=preferred_speed)
        log.info("car %s registered", car_id)
        return car_id

    def on_car_unregister(self, car_id):
        """Remove um carro durante a simulação e devolve eventual corrida à fila."""
        msgs = []
        with self._lock:
            info = self._cars.pop(car_id, None)
            if info is None:
                return
            if info.ride is not None:
                log.info("car %s unregistered mid-ride; re-queuing %s", car_id, info.ride.person_id)
                self._pending.appendleft(info.ride)
                self._assign_pending(msgs)
        log.info("car %s unregistered", car_id)
        self._flush(msgs)

    def on_person_unregister(self, person_id):
        """Remove uma pessoa e cancela sua corrida pendente ou em andamento."""
        msgs = []
        with self._lock:
            self._pending = deque(r for r in self._pending if r.person_id != person_id)
            for cid, info in self._cars.items():
                if info.ride is not None and info.ride.person_id == person_id:
                    info.ride = None
                    info.picked_up = False
                    info.waypoints = []
                    info.commanded_speed = 0.0
                    info.resync_time = 0.0
                    msgs.append((self.comm.central_set_speed, cid, 0.0))
            self._assign_pending(msgs)
        log.info("person %s unregistered", person_id)
        self._flush(msgs)

    def on_car_report(self, car_id, position, speed):
        msgs = []
        with self._lock:
            info = self._cars.get(car_id)
            if info is None:
                return
            self._record(info, car_id, position, speed)
            self._assign_pending(msgs)
        self._flush(msgs)

    def on_ride_request(self, person_id, position, destination):
        pickup = (float(position[0]), float(position[1]))
        dest = (float(destination[0]), float(destination[1]))
        if not self.city.street_at(pickup) or not self.city.street_at(dest):
            log.warning("pedido de %s rejeitado: endereço não está em nenhuma rua", person_id)
            return
        if math.dist(pickup, dest) < 1e-9:
            log.warning("pedido de %s rejeitado: destino é igual ao ponto de partida", person_id)
            return

        msgs = []
        with self._lock:
            busy = (
                any(r.person_id == person_id for r in self._pending)
                or any(i.ride and i.ride.person_id == person_id for i in self._cars.values())
            )
            if busy:
                log.warning("pedido de %s ignorado: corrida já em andamento", person_id)
                return
            self._pending.append(Ride(person_id, pickup, dest))
            self._assign_pending(msgs)
        self._flush(msgs)

    def on_car_arrived_pickup(self, car_id, position, speed):
        msgs = []
        with self._lock:
            info = self._cars.get(car_id)
            if info is None or info.ride is None:
                return
            self._record(info, car_id, position, speed)
            ride = info.ride
            cruise = self._cruise(info)

            # Se o embarque já foi registrado mas o carro pediu novamente (perda de pacote MQTT)
            if info.picked_up and info.waypoints:
                route = list(info.waypoints)
            else:
                penalties = self._traffic_penalties(exclude_car_id=car_id)
                try:
                    route = self.router.plan(info.position, ride.destination, penalties=penalties)
                except ValueError:
                    try:
                        route = self.router.plan(info.position, ride.destination)
                    except ValueError as err:
                        log.error("falha ao calcular rota de destino para carro %s: %s", car_id, err)
                        return
                info.picked_up = True
                info.waypoints = list(route)
                info.commanded_speed = cruise
                info.resync_time = 0.0
                self._update_direction_from_waypoints(info)
                log.info("car %s picked up %s", car_id, ride.person_id)

            msgs.append((self.comm.central_car_arrived, ride.person_id, car_id))
            msgs.append((self.comm.central_route, car_id, route))
            msgs.append((self.comm.central_set_speed, car_id, cruise))
        self._flush(msgs)

    def on_car_arrived_destination(self, car_id, position, speed):
        msgs = []
        with self._lock:
            info = self._cars.get(car_id)
            if info is None or info.ride is None:
                return
            self._record(info, car_id, position, speed)
            ride = info.ride
            info.ride = None
            info.picked_up = False
            info.waypoints = []
            info.commanded_speed = 0.0
            info.resync_time = 0.0
            msgs.append((self.comm.central_trip_finished, ride.person_id, car_id))
            self._assign_pending(msgs)
        log.info("car %s delivered %s", car_id, ride.person_id)
        self._flush(msgs)

    # --- Lógica interna (chamar apenas sob self._lock) ---

    def _traffic_penalties(self, exclude_car_id=None, penalty=None):
        """Penaliza trechos com carros ativos e carros estacionados para estimular desvios."""
        cost = self.traffic_penalty if penalty is None else penalty
        active_points = []
        parked_points = []
        for other_id, info in self._cars.items():
            if other_id == exclude_car_id or info.position is None:
                continue
            if info.active:
                active_points.append(info.position)
                active_points.extend(info.waypoints)
            else:
                parked_points.append(info.position)

        penalties = self.router.build_penalties(active_points, penalty=cost, both_lanes=True)
        parked_penalties = self.router.build_penalties(
            parked_points, penalty=cost * 3.0, both_lanes=True
        )
        for key, val in parked_penalties.items():
            penalties[key] = penalties.get(key, 0.0) + val
        return penalties

    def _record(self, info, car_id, position, speed):
        new_pos = (float(position[0]), float(position[1]))
        moved_dir = None
        if info.position is not None:
            dx = new_pos[0] - info.position[0]
            dy = new_pos[1] - info.position[1]
            dist = math.hypot(dx, dy)
            if dist > 1e-6:
                moved_dir = (dx / dist, dy / dist)
                info.direction = moved_dir

        info.position = new_pos
        info.speed = float(speed)
        info.last_report_time = self.time
        self._prune_waypoints(info, moved_dir)
        self.history.append((self.time, car_id, info.position, info.speed))

    def _prune_waypoints(self, info, moved_dir=None):
        """Remove waypoints atingidos ou já ultrapassados após uma curva entre relatórios."""
        while info.waypoints:
            wp = info.waypoints[0]
            if math.dist(info.position, wp) < 2.0:
                info.waypoints.pop(0)
                continue

            if len(info.waypoints) >= 2:
                nxt = info.waypoints[1]
                seg_dx = nxt[0] - wp[0]
                seg_dy = nxt[1] - wp[1]
                seg_len = math.hypot(seg_dx, seg_dy)
                if seg_len > 1e-6:
                    ux, uy = seg_dx / seg_len, seg_dy / seg_len
                    proj = (info.position[0] - wp[0]) * ux + (info.position[1] - wp[1]) * uy
                    perp = abs((info.position[0] - wp[0]) * (-uy) + (info.position[1] - wp[1]) * ux)
                    if 0.0 <= proj <= seg_len and perp < 2.0:
                        info.waypoints.pop(0)
                        continue
            break

        if moved_dir is None and info.waypoints:
            self._update_direction_from_waypoints(info)

    @staticmethod
    def _update_direction_from_waypoints(info):
        if not info.waypoints or info.position is None:
            return
        dx = info.waypoints[0][0] - info.position[0]
        dy = info.waypoints[0][1] - info.position[1]
        dist = math.hypot(dx, dy)
        if dist > 1e-6:
            info.direction = (dx / dist, dy / dist)

    def _avoid_collisions(self, dt, msgs):
        """Mantém distância segura compensando o intervalo de relatório e a latência MQTT."""
        lane_w = float(getattr(self.city, "lane_width", 3.0))
        safe_dist = max(lane_w * 5.0, 28.0)      # parada total com folga visual e de rede
        follow_dist = max(lane_w * 15.0, 70.0)   # zona de acompanhamento na mesma faixa
        cross_dist = max(lane_w * 10.0, 40.0)    # zona de prioridade em cruzamentos
        max_check = max(follow_dist, cross_dist)

        active_cars = [(cid, info) for cid, info in self._cars.items() if info.active]

        # Estima a posição atual entre relatórios para reagir antes da aproximação excessiva
        est_pos = {}
        for cid, info in active_cars:
            age = max(0.0, min(self.time - info.last_report_time, 0.5))
            px, py = info.position
            dx, dy = info.direction
            est_pos[cid] = (px + dx * info.speed * age, py + dy * info.speed * age)

        for cid, a in active_cars:
            desired = self._cruise(a)
            ax, ay = est_pos[cid]
            adx, ady = a.direction

            if adx == 0.0 and ady == 0.0:
                continue

            for other_id, b in active_cars:
                if other_id == cid:
                    continue

                bx, by = est_pos[other_id]
                rx, ry = bx - ax, by - ay
                dist = math.hypot(rx, ry)
                if dist > max_check:
                    continue

                forward = rx * adx + ry * ady
                lateral = abs(rx * (-ady) + ry * adx)
                if forward <= 0:
                    continue  # carro B está atrás de A

                bdx, bdy = b.direction
                dot = adx * bdx + ady * bdy

                if dot > 0.5 and lateral < lane_w * 0.65:
                    # Mesmo sentido e mesma faixa: desacelera proporcionalmente e nunca ultrapassa
                    if dist <= safe_dist:
                        desired = 0.0
                    elif dist <= follow_dist:
                        b_spd = min(b.speed, b.commanded_speed)
                        ratio = (dist - safe_dist) / (follow_dist - safe_dist)
                        desired = min(desired, b_spd * ratio)
                elif abs(dot) <= 0.5 and dist <= cross_dist:
                    # Cruzamento perpendicular
                    b_forward = (-rx) * bdx + (-ry) * bdy
                    if b_forward > 0 and cid > other_id:
                        desired = 0.0
                    elif b_forward <= 0 and lateral < lane_w * 1.8 and forward < cross_dist:
                        desired = 0.0
                elif dist <= safe_dist * 0.85 and forward > 0 and lateral < lane_w * 1.8:
                    # Conversão/manobra dentro do mesmo cruzamento frente a outro veículo
                    if cid > other_id:
                        desired = 0.0

            # Evita flood de MQTT por variações mínimas, mas envia paradas/retomadas imediatamente
            speed_changed = (
                (desired <= 1e-6 and a.commanded_speed > 1e-6)
                or (desired > 1e-6 and a.commanded_speed <= 1e-6)
                or abs(desired - a.commanded_speed) >= 0.5
            )

            if speed_changed:
                a.commanded_speed = desired
                a.resync_time = 0.0
                msgs.append((self.comm.central_set_speed, cid, desired))
            elif desired > 1e-3 and a.speed <= 1e-3:
                # Destrava o carro caso um set_speed anterior tenha chegado fora de ordem no MQTT
                a.resync_time += dt
                if a.resync_time >= 1.5:
                    a.resync_time = 0.0
                    msgs.append((self.comm.central_set_speed, cid, desired))
            else:
                a.resync_time = 0.0

    def _cruise(self, info):
        cfg = {"speed": info.preferred_speed} if info.preferred_speed is not None else None
        return self.settings.cruise_speed(cfg)

    def _assign_pending(self, msgs):
        """Atribui corridas em espera para o carro livre mais próximo."""
        while self._pending:
            ride = self._pending[0]
            candidates = sorted(
                (math.dist(i.position, ride.pickup), cid)
                for cid, i in self._cars.items()
                if i.free
            )
            chosen = None
            for _, cid in candidates:
                info = self._cars[cid]
                penalties = self._traffic_penalties(exclude_car_id=cid)
                try:
                    route = self.router.plan(info.position, ride.pickup, penalties=penalties)
                except ValueError as err:
                    log.warning("car %s ignored: %s", cid, err)
                    info.usable = False
                    continue
                chosen = (cid, info, route)
                break
            if chosen is None:
                break

            self._pending.popleft()
            cid, info, route = chosen
            cruise = self._cruise(info)
            info.ride = ride
            info.picked_up = False
            info.waypoints = list(route)
            info.commanded_speed = cruise
            info.resync_time = 0.0
            self._update_direction_from_waypoints(info)

            log.info("car %s assigned to %s", cid, ride.person_id)
            msgs += [
                (self.comm.central_car_assigned, ride.person_id, cid),
                (self.comm.central_go_to, cid, ride.pickup),
                (self.comm.central_route, cid, route),
                (self.comm.central_set_speed, cid, cruise),
            ]

    @staticmethod
    def _flush(msgs):
        for fn, *args in msgs:
            fn(*args)