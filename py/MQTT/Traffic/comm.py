""" Comunicação safada. as partes tem que se comunicar com a central se não da B.O
"""
from abc import ABC, abstractmethod

CENTRAL, CAR, PERSON = "central", "car", "person"


class Communication(ABC):
    # ---- Cadastro ----
    @abstractmethod
    def register(self, kind: str, entity, ident=None):
        """Tem que se registrar pra funcionar né."""

    @abstractmethod
    def unregister(self, kind: str, ident):
        ...

    # ---- carro -> central ----
    @abstractmethod
    def car_register(self, car):
        """Carro pede um id unico e a central manda (obvio)."""

    @abstractmethod
    def car_report(self, car_id, position, speed):
        ...

    @abstractmethod
    def car_arrived_pickup(self, car_id, position, speed):
        ...

    @abstractmethod
    def car_arrived_destination(self, car_id, position, speed):
        ...

    # ---- pessoa -> central ----
    @abstractmethod
    def person_request_ride(self, person_id, position, destination):
        ...

    # ---- central -> carro ----
    @abstractmethod
    def central_go_to(self, car_id, position):
        ...

    @abstractmethod
    def central_route(self, car_id, waypoints):
        ...

    @abstractmethod
    def central_set_speed(self, car_id, speed):
        ...

    # ---- central -> pessoa ----
    @abstractmethod
    def central_car_assigned(self, person_id, car_id):
        ...

    @abstractmethod
    def central_car_arrived(self, person_id, car_id):
        ...

    @abstractmethod
    def central_trip_finished(self, person_id, car_id):
        ...


class FunctionCallCommunication(Communication):
    """usa o handler pra entregar as mensagens ."""

    def __init__(self):
        self._endpoints = {}        # (tipo, id) -> entity
        self._next_car_id = 0

    def register(self, kind, entity, ident=None):
        self._endpoints[(kind, ident)] = entity

    def unregister(self, kind, ident):
        self._endpoints.pop((kind, ident), None)

    def _central(self):
        return self._endpoints[(CENTRAL, None)]

    # car -> central
    def car_register(self, car):
        car_id = self._central().on_car_register(car)   # central garante a unicidade da resenha
        self._endpoints[(CAR, car_id)] = car
        return car_id

    def car_report(self, car_id, position, speed):
        self._central().on_car_report(car_id, position, speed)

    def car_arrived_pickup(self, car_id, position, speed):
        self._central().on_car_arrived_pickup(car_id, position, speed)

    def car_arrived_destination(self, car_id, position, speed):
        self._central().on_car_arrived_destination(car_id, position, speed)

    # person -> central
    def person_request_ride(self, person_id, position, destination):
        self._central().on_ride_request(person_id, position, destination)

    # central -> car
    def central_go_to(self, car_id, position):
        self._endpoints[(CAR, car_id)].on_go_to(position)

    def central_route(self, car_id, waypoints):
        self._endpoints[(CAR, car_id)].on_route(waypoints)

    def central_set_speed(self, car_id, speed):
        self._endpoints[(CAR, car_id)].on_set_speed(speed)

    # central -> person
    def central_car_assigned(self, person_id, car_id):
        self._endpoints[(PERSON, person_id)].on_car_assigned(car_id)

    def central_car_arrived(self, person_id, car_id):
        self._endpoints[(PERSON, person_id)].on_car_arrived(car_id)

    def central_trip_finished(self, person_id, car_id):
        self._endpoints[(PERSON, person_id)].on_trip_finished(car_id)