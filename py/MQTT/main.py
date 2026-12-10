import json
import logging
import time
import random
from pathlib import Path
from traffic.geometry import City
from traffic.settings import Settings
from traffic.comm import FunctionCallCommunication
from traffic.central import Central
from traffic.car import Car
from traffic.person import Person
from traffic.simulator import Simulator
from traffic.mqtt_comm import MqttCommunication
from traffic.visualizer import run_visual

def build_comm(cfg):
    if cfg["comm"] == "function":
        return FunctionCallCommunication()
    if cfg["comm"] == "mqtt":
        time.sleep(0.8)
        m = cfg["mqtt"]
        return MqttCommunication(
            host=m["host"],
            port=m["port"],
            base_topic=m.get("base_topic", "traffic"),
        )
    raise ValueError(f"unknown comm type: {cfg['comm']}")

def send_idle_cars_to_random_points(central, city, cars):
    """Envia carros que ficaram parados para cruzamentos aleatórios da cidade."""
    intersections = [
        (v.centerline, h.centerline)
        for v in city.verticals
        for h in city.horizontals
    ]
    for car in cars:
        snap = car.snapshot()
        if snap["state"] == "parked":
            target = random.choice(intersections)
            route = central.router.plan(snap["position"], target)
            central.comm.central_route(snap["id"], route)

def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    config_path = Path(__file__).resolve().parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        cfg = json.load(f)

    city = City.from_config(cfg)
    settings = Settings.from_config(cfg)
    comm = build_comm(cfg)

    central = Central(comm, city, settings, traffic_penalty=800.0)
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
    time.sleep(0.3)  # aguarda os car_report iniciais chegarem na Central via MQTT
    for person in people:
        person.request_ride()
    send_idle_cars_to_random_points(central, city, cars)

    def all_arrived():
        return all(p.snapshot()["state"] == "arrived" for p in people)

    elapsed = run_visual(
        sim,
        city,
        cars,
        people,
        duration=600,
        stop_when=all_arrived,
        steps_per_frame=2 if cfg["comm"] == "mqtt" else 4,  # aumente para 3 ou 5 se quiser a animação mais rápida
    )
    if hasattr(comm, "close"):
        comm.close()
    print(f"\nSimulação acaba em t = {elapsed:.1f} s")
    for person in people:
        print(person.id, person.snapshot())
    for car in cars:
        print("car", car.snapshot())
    print("history entries:", len(central.history))


if __name__ == "__main__":
    main()