"""Simula um programa externo (ex.: teste do professor) interagindo via MQTT.

Compatível com a grade 5x5 (ruas em 40, 270, 500, 730, 940).
O carro externo recebe um ID único da Central, segue rotas e velocidades
enviadas por ela, realiza embarque/desembarque e depois se descadastra.
"""
import json
import math
import threading
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt


def _new_client(client_id: str) -> mqtt.Client:
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    return mqtt.Client(client_id=client_id)


def main():
    config_path = Path(__file__).resolve().parent / "config.json"
    with open(config_path, encoding="utf-8") as f:
        cfg = json.load(f)

    if cfg.get("comm") != "mqtt":
        print("[AVISO] config.json está com comm != 'mqtt'. Altere para 'mqtt' antes de rodar o main.py.")

    m = cfg["mqtt"]
    host = m["host"]
    port = int(m["port"])
    base = m.get("base_topic", "traffic").rstrip("/")
    max_speed = float(cfg.get("max_speed", 15.0))

    req_id = uuid.uuid4().hex
    person_id = f"ext_p_{uuid.uuid4().hex[:4]}"
    connected_evt = threading.Event()
    registered_evt = threading.Event()
    trip_done_evt = threading.Event()

    lock = threading.Lock()
    state = {
        "car_id": None,
        "pos": [200.0, 271.5],     # Rua horizontal y=270 (faixa leste)
        "speed": 0.0,
        "status": "parked",        # parked | to_pickup | at_pickup | on_trip
        "target": None,
        "waypoints": [],
        "connect_error": None,
    }

    def topic(*parts) -> str:
        return "/".join((base, *(str(p) for p in parts)))

    def pub(t: str, payload: dict, qos: int = 1):
        client.publish(t, json.dumps(payload), qos=qos)

    def on_connect(client, userdata, flags, reason_code, properties=None):
        failed = getattr(reason_code, "is_failure", reason_code != 0)
        if not failed:
            connected_evt.set()
            print(f"[EXT] Conectado ao broker {host}:{port} (base='{base}')")
        else:
            with lock:
                state["connect_error"] = reason_code
            print(f"[EXT] Erro de conexão MQTT: rc={reason_code}")

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception as err:
            print(f"[EXT] Payload inválido em {msg.topic}: {err}")
            return

        if msg.topic == topic("car", "register_reply", req_id):
            with lock:
                state["car_id"] = payload["car_id"]
            registered_evt.set()
            return

        with lock:
            cid = state["car_id"]

        # Comandos da Central -> Carro externo
        if cid is not None and msg.topic.startswith(topic("car", cid) + "/"):
            action = msg.topic.rsplit("/", 1)[-1]
            print(f"[CENTRAL -> C{cid}] {action}: {payload}")
            with lock:
                if action == "go_to":
                    state["target"] = [float(payload["position"][0]), float(payload["position"][1])]
                    if state["status"] == "parked":
                        state["status"] = "to_pickup"
                elif action == "route":
                    state["waypoints"] = [[float(x), float(y)] for x, y in payload["waypoints"]]
                    if state["status"] == "at_pickup":
                        state["status"] = "on_trip"
                elif action == "set_speed":
                    state["speed"] = max(0.0, min(float(payload["speed"]), max_speed))
            return

        # Notificações da Central -> Pessoa externa
        if msg.topic.startswith(topic("person", person_id) + "/"):
            action = msg.topic.rsplit("/", 1)[-1]
            print(f"[CENTRAL -> {person_id}] {action}: {payload}")

    client = _new_client(f"external-test-{uuid.uuid4().hex[:6]}")
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port, keepalive=60)
    client.loop_start()

    car_id = None
    try:
        if not connected_evt.wait(timeout=10.0):
            raise TimeoutError(
                f"Não conectou ao broker {host}:{port} ({state['connect_error'] or 'timeout'})"
            )

        # 1. Cadastra o carro externo na Central
        reply_topic = topic("car", "register_reply", req_id)
        client.subscribe(reply_topic, qos=1)
        print("[EXT -> CENTRAL] Solicitando cadastro de carro externo...")
        pub(topic("central", "car", "register"), {"req_id": req_id, "preferred_speed": 10.0})

        if not registered_evt.wait(timeout=10.0):
            raise TimeoutError("A Central não respondeu ao registro. O main.py está rodando em modo MQTT?")

        car_id = state["car_id"]
        client.unsubscribe(reply_topic)
        client.subscribe(topic("car", car_id, "+"), qos=1)
        print(f"[EXT] Carro externo cadastrado com car_id={car_id} (aparecerá como C{car_id} no mapa)")

        # Pequena pausa para garantir a assinatura antes do primeiro report
        time.sleep(0.3)

        # 2. Envia posição inicial do carro externo
        with lock:
            init_pos = list(state["pos"])
        pub(
            topic("central", "car", "report"),
            {"car_id": car_id, "position": init_pos, "speed": 0.0},
        )
        time.sleep(0.5)

        # 3. Cadastra uma pessoa externa na grade 5x5 e pede corrida
        client.subscribe(topic("person", person_id, "+"), qos=1)
        pickup = [274.5, 400.0]       # Rua vertical x=270 (faixa norte)
        destination = [734.5, 731.5]  # Cruzamento x=730 com y=730
        print(f"[EXT -> CENTRAL] Pessoa {person_id} pedindo corrida {pickup} -> {destination}...")
        pub(
            topic("central", "person", "ride_request"),
            {"person_id": person_id, "position": pickup, "destination": destination},
        )

        # 4. Loop autônomo: executa a rota enviada pela Central (máx. 45s reais)
        dt_sim = 0.1          # mesmo ritmo do main.py (2.0 s simulados por segundo real)
        tick_sleep = 0.05
        report_every = 2      # 10 relatórios/s (1 por quadro do Matplotlib)
        deadline = time.monotonic() + 45.0
        ticks = 0

        print(f"[EXT] Carro C{car_id} aguardando/executando corrida via MQTT (Ctrl+C para encerrar antes)...")
        while time.monotonic() < deadline and not trip_done_evt.is_set():
            time.sleep(tick_sleep)
            ticks += 1
            arrived_event = None
            report_payload = None

            with lock:
                status = state["status"]
                speed = state["speed"]
                pos = state["pos"]
                wps = state["waypoints"]
                target = state["target"]

                if (
                    status == "to_pickup"
                    and not wps
                    and target is not None
                    and math.dist(pos, target) < 1e-6
                ):
                    state["speed"] = 0.0
                    state["status"] = "at_pickup"
                    arrived_event = ("pickup", list(pos))
                elif status in ("to_pickup", "on_trip") and speed > 0.0 and wps:
                    remaining = speed * dt_sim
                    while wps and remaining > 0.0:
                        tx, ty = wps[0]
                        dx, dy = tx - pos[0], ty - pos[1]
                        dist = math.hypot(dx, dy)
                        if dist <= remaining:
                            pos[0], pos[1] = tx, ty
                            remaining -= dist
                            wps.pop(0)
                        else:
                            pos[0] += (dx / dist) * remaining
                            pos[1] += (dy / dist) * remaining
                            remaining = 0.0

                    if not wps:
                        state["speed"] = 0.0
                        if status == "to_pickup":
                            state["status"] = "at_pickup"
                            arrived_event = ("pickup", list(pos))
                        elif status == "on_trip":
                            state["status"] = "parked"
                            state["target"] = None
                            arrived_event = ("destination", list(pos))

                if arrived_event is None and ticks % report_every == 0 and status in ("to_pickup", "on_trip"):
                    report_payload = (list(pos), state["speed"])

            if arrived_event is not None:
                kind, p = arrived_event
                if kind == "pickup":
                    print(f"[C{car_id} -> CENTRAL] Chegou ao embarque em {p}")
                    pub(
                        topic("central", "car", "arrived_pickup"),
                        {"car_id": car_id, "position": p, "speed": 0.0},
                    )
                else:
                    print(f"[C{car_id} -> CENTRAL] Chegou ao destino final em {p}")
                    pub(
                        topic("central", "car", "arrived_destination"),
                        {"car_id": car_id, "position": p, "speed": 0.0},
                    )
                    trip_done_evt.set()
            elif report_payload is not None:
                p, spd = report_payload
                pub(
                    topic("central", "car", "report"),
                    {"car_id": car_id, "position": p, "speed": spd},
                    qos=0,
                )

        if trip_done_evt.is_set():
            print(f"[EXT] Corrida concluída pelo carro externo C{car_id}! Aguardando 2s antes de descadastrar...")
            time.sleep(2.0)
        else:
            print("[EXT] Tempo limite atingido; prosseguindo para descadastro.")

    except KeyboardInterrupt:
        print("\n[EXT] Interrompido pelo usuário.")
    finally:
        # 5. Descadastra carro e pessoa externos em tempo de execução
        if car_id is not None:
            print(f"[EXT -> CENTRAL] Descadastrando carro C{car_id} e pessoa {person_id}...")
            pub(topic("central", "car", "unregister"), {"car_id": car_id})
            pub(topic("central", "person", "unregister"), {"person_id": person_id})
            time.sleep(0.5)
        client.loop_stop()
        client.disconnect()
        print("[EXT] Teste externo finalizado e desconectado.")


if __name__ == "__main__":
    main()