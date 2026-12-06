""" o(a) morfético(a) que chama uma corrida 
o(a) morfético(a) não se move sozinho: então so da update junto com o carro
o(a) morfético(a) so reage a mensagens da central
protegido com lock
as mensagens so são enviadas pra central depois de tirar o lock
"""

import threading
from enum import Enum
 
from traffic.comm import PERSON
 
 
class PersonState(Enum):
    IDLE = "idle"                    # não pediu corrida nenhuma
    WAITING_CAR = "waiting_car"      # pediu mas nenhum carr aceitou ainda
    CAR_ASSIGNED = "car_assigned"    # o carro ta indo buscar o(a) morfético(a)
    IN_CAR = "in_car"                # o carro chegou e deu inicio a viagem
    ARRIVED = "arrived"              # a viagem acabou e o(a) morfético(a) chegou no destino
 
 
class Person:
    def __init__(self, comm, person_id, position, destination):
        self.comm = comm
        self.id = person_id                  # escolhido pelo(a) morfético(a)
        self._lock = threading.Lock()
        self._position = (float(position[0]), float(position[1]))
        self._destination = (float(destination[0]), float(destination[1]))
        self._state = PersonState.IDLE
        self._car_id = None
        self.log = []                        # o historico é légivel, pa ajudar no debuggin dessa bomba
 
    
    # Registro do(a) morfético(a)
    def register(self):
        """faz com que o(a) morfético(a) se torne comunicavel"""
        self.comm.register(PERSON, self, self.id)
 
    def unregister(self):
        self.comm.unregister(PERSON, self.id)
 

    def snapshot(self) -> dict:
        with self._lock:
            return {"id": self.id, "position": self._position,
                    "destination": self._destination,
                    "state": self._state.value, "car_id": self._car_id}
 
    # Actions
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
 
    # Handlers: mensagens que estão vindo da central 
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
            self._position = self._destination      # o(a) morfético(a) ta no destino
            self._state = PersonState.ARRIVED
            self.log.append(f"arrived at {self._destination} with car {car_id}")
 