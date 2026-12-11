import math
import threading
from enum import Enum


class CarState(Enum):
    PARKED = "parked"          # estacionado, não obstrui a faixa
    TO_PICKUP = "to_pickup"    # indo buscar o passageiro
    AT_PICKUP = "at_pickup"    # chegou na posição do passageiro
    ON_TRIP = "on_trip"        # levando o passageiro ao destino


class Car:
    def __init__(self, comm, city, settings, position, car_cfg=None):
        self.comm = comm
        self.city = city
        self.settings = settings
        cfg = car_cfg or {}
        self.preferred_speed = cfg.get("speed", cfg.get("preferred_speed"))

        self.id = None  # definido pela central no registro
        self._lock = threading.Lock()
        self._position = (float(position[0]), float(position[1]))
        self._speed = 0.0
        self._state = CarState.PARKED
        self._target = None
        self._waypoints = []
        self._streets = frozenset(city.street_at(self._position))
        self._since_report = 0.0

    # --- Cadastro e Descadastro ---

    def register(self):
        """Registra o carro na central e recebe um ID único."""
        self.id = self.comm.car_register(self)
        with self._lock:
            pos, speed = self._position, self._speed
        self.comm.car_report(self.id, pos, speed)
        return self.id

    def unregister(self):
        """Descadastra o carro da central e da camada de comunicação."""
        with self._lock:
            car_id = self.id
            self.id = None
            self._speed = 0.0
            self._state = CarState.PARKED
            self._target = None
            self._waypoints = []
        if car_id is not None:
            self.comm.car_unregister(car_id)

    # --- Sensor e Leitura de Estado ---

    def get_position(self) -> tuple[float, float]:
        """Sensor de posição do carro (thread-safe)."""
        with self._lock:
            return self._position

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "position": self._position,
                "speed": self._speed,
                "state": self._state.value,
            }

    # --- Handlers: mensagens vindas da Central ---

    def on_go_to(self, position):
        with self._lock:
            self._target = (float(position[0]), float(position[1]))
            if self._state == CarState.PARKED:
                self._state = CarState.TO_PICKUP

    def on_route(self, waypoints):
        with self._lock:
            self._waypoints = [(float(x), float(y)) for x, y in waypoints]
            if self._state == CarState.AT_PICKUP and self._waypoints:
                self._state = CarState.ON_TRIP
                self._since_report = 0.0
                if self._speed <= 0.0:
                    cfg = {"speed": self.preferred_speed} if self.preferred_speed is not None else None
                    self._speed = self.settings.cruise_speed(cfg)
            elif self._state == CarState.PARKED and self._waypoints:
                self._state = CarState.TO_PICKUP

    def on_set_speed(self, speed):
        with self._lock:
            self._speed = self.settings.clamp_speed(speed)

    # --- Atualização em tempo discreto ---

    def update(self, dt):
        """Avança o carro em dt segundos."""
        arrived = None
        report = False

        with self._lock:
            arrived = self._advance(dt)

            # Relatório periódico ou ao entrar em uma rua nova
            self._since_report += dt
            streets = frozenset(self.city.street_at(self._position))
            entered_street = bool(streets - self._streets)
            self._streets = streets

            if arrived is not None:
                self._since_report = 0.0
            elif self._state == CarState.AT_PICKUP:
                # Reenvia confirmação de chegada caso o pacote MQTT tenha se perdido
                if self._since_report >= 1.0:
                    arrived = "pickup"
                    self._since_report = 0.0
            else:
                interval = self.settings.report_interval if self._speed > 0.0 else 2.0
                if entered_street or self._since_report >= interval:
                    report = True
                    self._since_report = 0.0

            car_id, pos, speed = self.id, self._position, self._speed

        # Comunica com a central APÓS liberar o lock para evitar deadlock
        if car_id is None:
            return
        if arrived == "pickup":
            self.comm.car_arrived_pickup(car_id, pos, speed)
        elif arrived == "destination":
            self.comm.car_arrived_destination(car_id, pos, speed)
        elif report:
            self.comm.car_report(car_id, pos, speed)

    # --- Lógica interna (chamar apenas sob self._lock) ---

    def _advance(self, dt):
        """Move o carro ao longo dos waypoints. Retorna 'pickup', 'destination' ou None."""
        if self._state not in (CarState.TO_PICKUP, CarState.ON_TRIP):
            return None

        if (
            self._state == CarState.TO_PICKUP
            and not self._waypoints
            and self._target is not None
            and math.dist(self._position, self._target) < 1e-6
        ):
            return self._arrive()

        if self._speed <= 0.0 or not self._waypoints:
            return None

        remaining = self._speed * dt
        while self._waypoints and remaining > 0.0:
            tx, ty = self._waypoints[0]
            x, y = self._position
            dist = math.hypot(tx - x, ty - y)
            if dist <= remaining:
                self._position = (tx, ty)
                remaining -= dist
                self._waypoints.pop(0)
            else:
                self._position = (
                    x + (tx - x) / dist * remaining,
                    y + (ty - y) / dist * remaining,
                )
                remaining = 0.0

        if not self._waypoints:
            return self._arrive()
        return None

    def _arrive(self):
        """Finaliza o trecho atual, zera a velocidade e atualiza o estado."""
        self._speed = 0.0
        if self._state == CarState.TO_PICKUP:
            self._state = CarState.AT_PICKUP
            return "pickup"
        if self._state == CarState.ON_TRIP:
            self._state = CarState.PARKED
            self._target = None
            return "destination"
        return None