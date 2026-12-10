"""Camada de comunicação abstrata e implementação via chamada de função."""
from abc import ABC, abstractmethod

CENTRAL, CAR, PERSON = "central", "car", "person"


class Communication(ABC):
    # ---- Cadastro e Descadastro na camada de comunicação ----
    @abstractmethod
    def register(self, kind: str, entity, ident=None):
        """Cadastra uma entidade (central, carro ou pessoa) na comunicação."""

    @abstractmethod
    def unregister(self, kind: str, ident):
        """Remove uma entidade da comunicação."""

    # ---- carro -> central ----
    @abstractmethod
    def car_register(self, car):
        """Carro solicita registro e recebe um ID único da central."""

    @abstractmethod
    def car_unregister(self, car_id):
        """Carro informa à central que está sendo descadastrado."""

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

    @abstractmethod
    def person_unregister(self, person_id):
        """Pessoa informa à central que está sendo descadastrada."""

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
    """Implementação da comunicação via chamada direta de função."""

    def __init__(self):
        self._endpoints = {}  # (tipo, id) -> entity

    def register(self, kind, entity, ident=None):
        self._endpoints[(kind, ident)] = entity

    def unregister(self, kind, ident):
        self._endpoints.pop((kind, ident), None)

    def _central(self):
        return self._endpoints.get((CENTRAL, None))

    # ---- carro -> central ----
    def car_register(self, car):
        central = self._central()
        car_id = central.on_car_register(car)
        self._endpoints[(CAR, car_id)] = car
        return car_id

    def car_unregister(self, car_id):
        self.unregister(CAR, car_id)
        central = self._central()
        if central is not None:
            central.on_car_unregister(car_id)

    def car_report(self, car_id, position, speed):
        central = self._central()
        if central is not None:
            central.on_car_report(car_id, position, speed)

    def car_arrived_pickup(self, car_id, position, speed):
        central = self._central()
        if central is not None:
            central.on_car_arrived_pickup(car_id, position, speed)

    def car_arrived_destination(self, car_id, position, speed):
        central = self._central()
        if central is not None:
            central.on_car_arrived_destination(car_id, position, speed)

    # ---- pessoa -> central ----
    def person_request_ride(self, person_id, position, destination):
        central = self._central()
        if central is not None:
            central.on_ride_request(person_id, position, destination)

    def person_unregister(self, person_id):
        self.unregister(PERSON, person_id)
        central = self._central()
        if central is not None:
            central.on_person_unregister(person_id)

    # ---- central -> carro ----
    def central_go_to(self, car_id, position):
        car = self._endpoints.get((CAR, car_id))
        if car is not None:
            car.on_go_to(position)

    def central_route(self, car_id, waypoints):
        car = self._endpoints.get((CAR, car_id))
        if car is not None:
            car.on_route(waypoints)

    def central_set_speed(self, car_id, speed):
        car = self._endpoints.get((CAR, car_id))
        if car is not None:
            car.on_set_speed(speed)

    # ---- central -> pessoa ----
    def central_car_assigned(self, person_id, car_id):
        person = self._endpoints.get((PERSON, person_id))
        if person is not None:
            person.on_car_assigned(car_id)

    def central_car_arrived(self, person_id, car_id):
        person = self._endpoints.get((PERSON, person_id))
        if person is not None:
            person.on_car_arrived(car_id)

    def central_trip_finished(self, person_id, car_id):
        person = self._endpoints.get((PERSON, person_id))
        if person is not None:
            person.on_trip_finished(car_id)