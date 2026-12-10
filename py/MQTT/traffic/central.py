"""Central de controle (parte 2: o inimigo agora é outro).
 
faz: registro do carro, pedido de corrida, alocamentto do carro (carro livre mais proximo),
rotas, notifica os(as) morféticos(as), historico de posição e velocidade.
 Lock (mesmo do car.py / person.py)
 
 O que falta para a etapa final:

- Prevenção de colisão. Hoje o update(dt) só soma o tempo. Falta guardar a
  rota de cada carro, agrupar os carros por faixa e reduzir a velocidade
  (central_set_speed) quando um carro chegar perto demais do da frente, a
  distância segura é uma largura de faixa. Carros estacionados não contam.
  Também falta decidir uma regra para os cruzamentos, já que não há semáforo.

- Cadastrar e descadastrar carros e pessoas durante a simulação. O comm já
  tem unregister, mas a central ainda não fica sabendo. Se o carro sair no
  meio de uma corrida, a corrida precisa voltar para a fila.

- MQTT. Falta escrever o mqtt_comm.py, definir os tópicos e o formato das
  mensagens (o professor vai testar com outro programa) e ajustar o registro
  do carro, que via MQTT não é uma chamada direta e não tem o objeto car.

- Detalhes: avisar a pessoa quando o pedido for rejeitado (hoje só aparece
  no log) e salvar o histórico em arquivo.

Lock (mesmo do car.py / person.py): o estado só muda com self._lock e as
mensagens só são enviadas (_flush) depois de soltar o lock.
"""
import logging
import math
import threading
import random

from collections import deque
from dataclasses import dataclass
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
    position: Optional[tuple] = None      # desonhecido ate o primeiro relatorio
    speed: float = 0.0
    preferred_speed: Optional[float] = None
    ride: Optional[Ride] = None           # None = livre
    usable: bool = True
 
    @property
    def free(self):
        return self.ride is None and self.usable and self.position is not None
 
 
class Central:
    def __init__(self, comm, city, settings):
        self.comm = comm
        self.city = city
        self.settings = settings
        self.router = Router(city)
        self._lock = threading.Lock()
        self._cars = {}                   # car_id -> CarInfo
        self._pending = deque()           # esperando por um carro livre
        self._next_car_id = 1             # ids não são reutilizados -> sempre unico
        self.time = 0.0
        self.history = []                 # (time, car_id, (x, y), speed)
 
    # ------------------------------------------------------------------
    def register(self):
        
        self.comm.register(CENTRAL, self)
 
    def update(self, dt):
        
        with self._lock:
            self.time += dt
 
    def cars_snapshot(self):
        with self._lock:
            return {cid: {"position": i.position, "speed": i.speed,
                          "busy": i.ride is not None}
                    for cid, i in self._cars.items()}
 
    
    # Handlers: mensagens vindo de carros e dos(as) morféticos(as)
    
    def on_car_register(self, car=None, preferred_speed=None):
        if preferred_speed is None and car is not None:
            preferred_speed = getattr(car, "preferred_speed", None)
        with self._lock:
            car_id = self._next_car_id
            self._next_car_id += 1
            self._cars[car_id] = CarInfo(preferred_speed=preferred_speed)
        log.info("car %s registered", car_id)
        return car_id
 
    def on_car_report(self, car_id, position, speed):
        msgs = []
        with self._lock:
            info = self._cars.get(car_id)
            if info is None:
                return
            self._record(info, car_id, position, speed)
            self._assign_pending(msgs)    # um novo carro pode estar disponivel
        self._flush(msgs)
 
    def on_ride_request(self, person_id, position, destination):
        pickup = (float(position[0]), float(position[1]))
        dest = (float(destination[0]), float(destination[1]))
        if not self.city.street_at(pickup) or not self.city.street_at(dest):
            log.warning("pedido de %s rejeitado: endereço não esta em nenhuma rua", person_id)
            return
        if math.dist(pickup, dest) < 1e-9:
            log.warning("pedido de %s rejeitado:: destino é igual ao ponto de partida", person_id)
            return
 
        msgs = []
        with self._lock:
            busy = (any(r.person_id == person_id for r in self._pending)
                    or any(i.ride and i.ride.person_id == person_id
                           for i in self._cars.values()))
            if busy:
                log.warning("pedido de %s ignorado: a corrida ja estã em percurso", person_id)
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
            route = self.router.plan(info.position, ride.destination)
            msgs.append((self.comm.central_car_arrived, ride.person_id, car_id))
            msgs.append((self.comm.central_route, car_id, route))
            msgs.append((self.comm.central_set_speed, car_id, self._cruise(info)))
        log.info("car %s picked up %s", car_id, ride.person_id)
        self._flush(msgs)
 
    def on_car_arrived_destination(self, car_id, position, speed):
        msgs = []
        with self._lock:
            info = self._cars.get(car_id)
            if info is None or info.ride is None:
                return
            self._record(info, car_id, position, speed)
            ride, info.ride = info.ride, None          # carro livre novamente
            msgs.append((self.comm.central_trip_finished, ride.person_id, car_id))
            self._assign_pending(msgs)
        log.info("car %s delivered %s", car_id, ride.person_id)
        self._flush(msgs)
 
    # Interno
    
    def _record(self, info, car_id, position, speed):
        """atualiza o que a gente sabe sobre o carro."""
        info.position = (float(position[0]), float(position[1]))
        info.speed = float(speed)
        self.history.append((self.time, car_id, info.position, info.speed))
 
    def _cruise(self, info):
        cfg = {"speed": info.preferred_speed} if info.preferred_speed is not None else None
        return self.settings.cruise_speed(cfg)
 
    def _assign_pending(self, msgs):
        """coloca as viagens em espera para o carro livre mais proximo, chama com o lock ativo."""
        while self._pending:
            ride = self._pending[0]
            candidates = sorted((math.dist(i.position, ride.pickup), cid)
                                for cid, i in self._cars.items() if i.free)
            chosen = None
            for _, cid in candidates:
                info = self._cars[cid]
                try:
                    route = self.router.plan(info.position, ride.pickup)
                except ValueError as err:
                    log.warning("car %s ignored: %s", cid, err)
                    info.usable = False
                    continue
                chosen = (cid, info, route)
                break
            if chosen is None:
                break                                   # ninguem ta livre: continua esperando otario
 
            self._pending.popleft()
            cid, info, route = chosen
            info.ride = ride
            log.info("car %s assigned to %s", cid, ride.person_id)
            msgs += [
                (self.comm.central_car_assigned, ride.person_id, cid),
                (self.comm.central_go_to, cid, ride.pickup),
                (self.comm.central_route, cid, route),
                (self.comm.central_set_speed, cid, self._cruise(info)),
            ]
    
 
    @staticmethod
    def _flush(msgs):
        for fn, *args in msgs:
            fn(*args)