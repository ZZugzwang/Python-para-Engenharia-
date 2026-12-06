
import threading
import time


class Simulator:
    def __init__(self, central, cars, settings):
        self.central = central
        self.settings = settings
        self.time = 0.0
        self._cars = list(cars)
        self._lock = threading.Lock()      # a lista de carros pode mudar com o programa rodando

    def add_car(self, car):
        with self._lock:
            self._cars.append(car)

    def remove_car(self, car):
        with self._lock:
            self._cars.remove(car)

    def step(self):
        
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