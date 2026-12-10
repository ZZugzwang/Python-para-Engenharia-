""" Elon musk que se cuide que a resenha autonoma chegou
O carro não fala direto com os objetos
o self.comm so atualiza com o update
usei lock e fe 
"""

import math
import threading
from enum import Enum

class CarState(Enum):
    PARKED = "parked"   #não recebe instrução
    TO_PICKUP = "to_pickup"  #indo em direção ao morfético que pediu o carro
    AT_PICKUP = "at_pickup" #chegou na posição do morfético
    ON_TRIP = "on_trip" #ja pegou o morfético
    
class Car:
    def __init__(self, comm, city, settings, position, car_cfg=None):
        self.comm = comm
        self.city = city
        self.settings = settings
        self.preferred_speed = (car_cfg or {}).get("speed")
        
        self.id = None #a central que dcide essa bomba no registro
        self._lock = threading.Lock()
        self._position = (float(position[0]), float(position[1]))
        self._speed = 0.0
        self._state = CarState.PARKED
        self._target = None  #aqui e a posição pra buscar o/a morfético(a)
        self._waypoints = [] #pontos que faltam na rota
        self._streets = frozenset(city.street_at(self._position))
        self._since_report = 0.0
        """é self a dar com pau meu nobre"""
        
    """ 
        Cadastro, ate pq precisa ter no banco né 
    """
    
    def register(self):
        """vai pedir um id unico pra central"""
        self.id = self.comm.car_register(self)
        with self._lock:
            pos, speed = self._position, self._speed
        self.comm.car_report(self.id, pos, speed)
        return self.id
    
    #so pra ler e debugging 
    def snapshot(self) -> dict:
        with self._lock:
            return {"id": self.id, "position": self._position,
                    "speed": self._speed, "state": self._state.value}
    
    """ Handlers: a mensagem tha vindo DA central"""
    
    def on_go_to(self, position): #recebe o comando de ir até o(a) morfético(a)
        with self._lock:
            self._target = (float(position[0]), float(position[1]))
            self._waypoints = []
            self._state = CarState.TO_PICKUP
            
    def on_route(self, waypoints): #no caminho do(a) morfético(a)
        with self._lock:
            self._waypoints = [(float(x), float(y)) for x, y in waypoints]
            if self._state == CarState.AT_PICKUP:
                self._state = CarState.ON_TRIP # considera que ele buscou o(a) morfético(a)
    
    def on_set_speed(self, speed):
        with self._lock:
            self._speed = self.settings.clamp_speed(speed) #a velocidade muda instântaneamente
    
    """ Essa parte aqui é pra simulação dos crias"""
    
    def update(self, dt):
        """avança o carro em dt."""
        arrived = None
        report = False
 
        with self._lock:
            arrived = self._advance(dt)
 
            # relatorio periodico ou quando entrar m uma rua nova
            self._since_report += dt
            streets = frozenset(self.city.street_at(self._position))
            entered_street = bool(streets - self._streets)
            self._streets = streets
            if entered_street or self._since_report >= self.settings.report_interval:
                report = True
                self._since_report = 0.0
 
            car_id, pos, speed = self.id, self._position, self._speed
 
        # IMPORTANTE: Fala com a central DEPOIS de liberar o lock. Com função
        # chama a central pode chamar essa mizera de novo oq daria um deadlock se não for liberado
        if car_id is None:
            return
        if arrived == "pickup":
            self.comm.car_arrived_pickup(car_id, pos, speed)
        elif arrived == "destination":
            self.comm.car_arrived_destination(car_id, pos, speed)
        elif report:
            self.comm.car_report(car_id, pos, speed)
    
    """ comunicação interna, so chama quando ta em lock"""
    
    def _advance(self, dt):
        """se move baseado nos waypoints. Retorna "pickup", "destination" ou None."""
        # o(a) morfético(a) já esta onde o carro ta: chega sem se  mover
        if (self._state == CarState.TO_PICKUP and not self._waypoints
                and self._target is not None
                and math.dist(self._position, self._target) < 1e-9):
            return self._arrive()
 
        if self._speed <= 0 or not self._waypoints:
            return None
 
        remaining = self._speed * dt                  # distancia
        while self._waypoints and remaining > 0:
            tx, ty = self._waypoints[0]
            x, y = self._position
            dist = math.hypot(tx - x, ty - y)
            if dist <= remaining:                     # chega no waypoint e continua
                self._position = (tx, ty)
                remaining -= dist
                self._waypoints.pop(0)
            else:                                     
                self._position = (x + (tx - x) / dist * remaining,
                                  y + (ty - y) / dist * remaining)
                remaining = 0
 
        if not self._waypoints:
            return self._arrive()
        return None
 
    def _arrive(self):
        """acabou a viagem, para e atualiza o state"""
        self._speed = 0.0
        if self._state == CarState.TO_PICKUP:
            self._state = CarState.AT_PICKUP
            return "pickup"
        if self._state == CarState.ON_TRIP:
            self._state = CarState.PARKED
            self._target = None
            return "destination"
        return None