"""Representação de uma pessoa (passageiro) na simulação de tráfego autônomo."""
import threading
from enum import Enum

from traffic.comm import PERSON


class PersonState(Enum):
    IDLE = "idle"                  # não solicitou corrida
    WAITING_CAR = "waiting_car"    # aguardando atribuição de carro
    CAR_ASSIGNED = "car_assigned"  # carro a caminho do embarque
    IN_CAR = "in_car"              # carro chegou e viagem está em andamento
    ARRIVED = "arrived"            # viagem concluída no destino


class Person:
    def __init__(self, comm, person_id, position, destination):
        self.comm = comm
        self.id = person_id
        self._lock = threading.Lock()
        self._position = (float(position[0]), float(position[1]))
        self._destination = (float(destination[0]), float(destination[1]))
        self._state = PersonState.IDLE
        self._car_id = None
        self.log = []

    # ---- Cadastro e Descadastro ----

    def register(self):
        """Cadastra a pessoa na camada de comunicação."""
        self.comm.register(PERSON, self, self.id)

    def unregister(self):
        """Descadastra a pessoa da comunicação e notifica a central."""
        with self._lock:
            self._car_id = None
            self._state = PersonState.IDLE
            self.log.append("unregistered")
        self.comm.person_unregister(self.id)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "position": self._position,
                "destination": self._destination,
                "state": self._state.value,
                "car_id": self._car_id,
            }

    # ---- Ações ----

    def request_ride(self, destination=None):
        with self._lock:
            if self._state not in (PersonState.IDLE, PersonState.ARRIVED):
                return False
            if destination is not None:
                self._destination = (float(destination[0]), float(destination[1]))
            self._state = PersonState.WAITING_CAR
            self._car_id = None
            pos, dest = self._position, self._destination
            self.log.append(f"requested ride {pos} -> {dest}")

        self.comm.person_request_ride(self.id, pos, dest)
        return True

    # ---- Handlers: mensagens vindas da Central ----

    def on_car_assigned(self, car_id):
        with self._lock:
            self._car_id = car_id
            self._state = PersonState.CAR_ASSIGNED
            self.log.append(f"car {car_id} assigned")

    def on_car_arrived(self, car_id):
        with self._lock:
            self._car_id = car_id
            self._state = PersonState.IN_CAR
            self.log.append(f"car {car_id} arrived, trip started")

    def on_trip_finished(self, car_id):
        with self._lock:
            self._position = self._destination
            self._state = PersonState.ARRIVED
            self.log.append(f"arrived at {self._destination} with car {car_id}")