"""Simulador em tempo discreto para os carros e a central de controle."""
import threading
import time


class Simulator:
    def __init__(self, central, cars, settings):
        self.central = central
        self.settings = settings
        self.time = 0.0
        self._cars = list(cars)
        # [REQ] Proteção para inclusão e remoção dinâmica de carros em tempo de execução
        self._lock = threading.Lock()

    def add_car(self, car):
        # [REQ] Cadastro de novos carros durante a simulação
        with self._lock:
            if car not in self._cars:
                self._cars.append(car)

    def remove_car(self, car) -> bool:
        # [REQ] Descadastro de carros durante a simulação
        with self._lock:
            if car in self._cars:
                self._cars.remove(car)
                return True
            return False

    def remove_car_by_id(self, car_id) -> bool:
        with self._lock:
            for i, car in enumerate(self._cars):
                if car.id == car_id:
                    self._cars.pop(i)
                    return True
            return False

    def cars_list(self) -> list:
        with self._lock:
            return list(self._cars)

    def step(self):
        # [REQ] Simulação em tempo discreto avançando cada carro e a central em dt
        dt = self.settings.dt
        with self._lock:
            cars = list(self._cars)
        for car in cars:
            car.update(dt)
        self.central.update(dt)
        self.time += dt

    def run(self, duration, realtime=False, stop_when=None):
        end = self.time + duration
        while self.time < end:
            started = time.monotonic()
            self.step()
            if stop_when is not None and stop_when():
                break
            if realtime:
                time.sleep(max(0.0, self.settings.dt - (time.monotonic() - started)))
        return self.time