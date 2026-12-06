import json
import logging

from traffic.geometry import City
from traffic.settings import Settings
from traffic.comm import FunctionCallCommunication
from traffic.central import Central
from traffic.car import Car
from traffic.person import Person
from traffic.simulator import Simulator


def build_comm(cfg):
    if cfg["comm"] == "function":
        return FunctionCallCommunication()
    if cfg["comm"] == "mqtt":
        raise NotImplementedError("MqttCommunication não ta escrito ainda")
    raise ValueError(f"unknown comm type: {cfg['comm']}")


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with open("config.json") as f:
        cfg = json.load(f)

    city = City.from_config(cfg)
    settings = Settings.from_config(cfg)
    comm = build_comm(cfg)

    central = Central(comm, city, settings)
    central.register()

    cars = []
    for car_cfg in cfg["cars"]:
        car = Car(comm, city, settings, car_cfg["position"], car_cfg)
        car.register()
        cars.append(car)

    people = []
    for i, p_cfg in enumerate(cfg["people"]):
        person = Person(comm, f"p{i}", p_cfg["position"], p_cfg["destination"])
        person.register()
        people.append(person)

    sim = Simulator(central, cars, settings)
    for person in people:
        person.request_ride()

    def all_arrived():
        return all(p.snapshot()["state"] == "arrived" for p in people)

    elapsed = sim.run(duration=600, stop_when=all_arrived)

    print(f"\nSimulação acaba em t = {elapsed:.1f} s")
    for person in people:
        print(person.id, person.snapshot())
    for car in cars:
        print("car", car.snapshot())
    print("history entries:", len(central.history))


if __name__ == "__main__":
    main()