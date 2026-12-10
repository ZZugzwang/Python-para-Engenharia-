"""Comunicação via MQTT (paho-mqtt) implementando a interface Communication.

Tópicos MQTT (prefixo configurável, padrão 'traffic'):
  Carro -> Central:
    - <base>/central/car/register            {"req_id": str, "preferred_speed": float|null}
    - <base>/central/car/unregister          {"car_id": int}
    - <base>/central/car/report              {"car_id": int, "position": [x, y], "speed": float}
    - <base>/central/car/arrived_pickup      {"car_id": int, "position": [x, y], "speed": float}
    - <base>/central/car/arrived_destination {"car_id": int, "position": [x, y], "speed": float}

  Pessoa -> Central:
    - <base>/central/person/ride_request     {"person_id": str, "position": [x, y], "destination": [x, y]}
    - <base>/central/person/unregister       {"person_id": str}

  Central -> Carro:
    - <base>/car/register_reply/<req_id>     {"car_id": int}
    - <base>/car/<car_id>/go_to              {"position": [x, y]}
    - <base>/car/<car_id>/route              {"waypoints": [[x, y], ...]}
    - <base>/car/<car_id>/set_speed          {"speed": float}

  Central -> Pessoa:
    - <base>/person/<person_id>/car_assigned  {"car_id": int}
    - <base>/person/<person_id>/car_arrived   {"car_id": int}
    - <base>/person/<person_id>/trip_finished {"car_id": int}
"""
import json
import logging
import threading
import uuid
import paho.mqtt.client as mqtt

from traffic.comm import CAR, CENTRAL, PERSON, Communication

log = logging.getLogger(__name__)


def _new_mqtt_client(client_id: str) -> mqtt.Client:
    """Cria o cliente compatível com paho-mqtt 1.x e 2.x."""
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    return mqtt.Client(client_id=client_id)


class MqttCommunication(Communication):
    def __init__(self, host="localhost", port=1883, base_topic="traffic", timeout=10.0):
        self.host = host
        self.port = int(port)
        self.base = base_topic.rstrip("/")
        self.timeout = timeout

        self._lock = threading.Lock()
        self._endpoints = {}
        self._pending_reg = {}
        self._connected = threading.Event()
        self._connect_error = None

        self._client = _new_mqtt_client(f"traffic-{uuid.uuid4().hex[:8]}")
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

        self._client.connect(self.host, self.port, keepalive=60)
        self._client.loop_start()
        if not self._connected.wait(timeout=self.timeout):
            self._client.loop_stop()
            self._client.disconnect()
            raise TimeoutError(
                f"Não conectou ao broker MQTT em {self.host}:{self.port} "
                f"(motivo: {self._connect_error or 'timeout'})"
            )

    def close(self):
        """Encerra a conexão MQTT de forma limpa."""
        self._client.loop_stop()
        self._client.disconnect()

    # ---- Helpers MQTT ----

    def _topic(self, *parts) -> str:
        return "/".join((self.base, *(str(p) for p in parts)))

    def _pub(self, topic: str, payload: dict):
        data = json.dumps(payload)
        self._client.publish(topic, data, qos=1)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        failed = getattr(reason_code, "is_failure", reason_code != 0)
        if not failed:
            self._connected.set()
            log.info("Conectado ao broker MQTT %s:%s", self.host, self.port)
        else:
            self._connect_error = reason_code
            log.error("Falha ao conectar no MQTT: rc=%s", reason_code)

    # ---- Cadastro / Assinatura de tópicos ----

    def register(self, kind: str, entity, ident=None):
        with self._lock:
            self._endpoints[(kind, ident)] = entity

        if kind == CENTRAL:
            self._client.subscribe(self._topic("central", "car", "+"), qos=1)
            self._client.subscribe(self._topic("central", "person", "+"), qos=1)
        elif kind == CAR:
            self._client.subscribe(self._topic("car", ident, "+"), qos=1)
        elif kind == PERSON:
            self._client.subscribe(self._topic("person", ident, "+"), qos=1)

    def unregister(self, kind: str, ident):
        with self._lock:
            self._endpoints.pop((kind, ident), None)

        if kind == CENTRAL:
            self._client.unsubscribe(self._topic("central", "car", "+"))
            self._client.unsubscribe(self._topic("central", "person", "+"))
        elif kind == CAR:
            self._client.unsubscribe(self._topic("car", ident, "+"))
        elif kind == PERSON:
            self._client.unsubscribe(self._topic("person", ident, "+"))

    # ---- Carro -> Central ----

    def car_register(self, car):
        req_id = uuid.uuid4().hex
        evt = threading.Event()
        box = []

        with self._lock:
            self._pending_reg[req_id] = (evt, box)

        reply_topic = self._topic("car", "register_reply", req_id)
        self._client.subscribe(reply_topic, qos=1)
        self._pub(
            self._topic("central", "car", "register"),
            {
                "req_id": req_id,
                "preferred_speed": getattr(car, "preferred_speed", None),
            },
        )

        if not evt.wait(timeout=self.timeout):
            with self._lock:
                self._pending_reg.pop(req_id, None)
            self._client.unsubscribe(reply_topic)
            raise TimeoutError("Central não respondeu ao registro do carro via MQTT")

        self._client.unsubscribe(reply_topic)
        car_id = box[0]
        self.register(CAR, car, car_id)
        return car_id

    def car_unregister(self, car_id):
        self.unregister(CAR, car_id)
        self._pub(self._topic("central", "car", "unregister"), {"car_id": car_id})

    def car_report(self, car_id, position, speed):
        self._pub(
            self._topic("central", "car", "report"),
            {"car_id": car_id, "position": list(position), "speed": float(speed)},
        )

    def car_arrived_pickup(self, car_id, position, speed):
        self._pub(
            self._topic("central", "car", "arrived_pickup"),
            {"car_id": car_id, "position": list(position), "speed": float(speed)},
        )

    def car_arrived_destination(self, car_id, position, speed):
        self._pub(
            self._topic("central", "car", "arrived_destination"),
            {"car_id": car_id, "position": list(position), "speed": float(speed)},
        )

    # ---- Pessoa -> Central ----

    def person_request_ride(self, person_id, position, destination):
        self._pub(
            self._topic("central", "person", "ride_request"),
            {
                "person_id": person_id,
                "position": list(position),
                "destination": list(destination),
            },
        )

    def person_unregister(self, person_id):
        self.unregister(PERSON, person_id)
        self._pub(
            self._topic("central", "person", "unregister"),
            {"person_id": person_id},
        )

    # ---- Central -> Carro ----

    def central_go_to(self, car_id, position):
        self._pub(self._topic("car", car_id, "go_to"), {"position": list(position)})

    def central_route(self, car_id, waypoints):
        self._pub(
            self._topic("car", car_id, "route"),
            {"waypoints": [list(p) for p in waypoints]},
        )

    def central_set_speed(self, car_id, speed):
        self._pub(self._topic("car", car_id, "set_speed"), {"speed": float(speed)})

    # ---- Central -> Pessoa ----

    def central_car_assigned(self, person_id, car_id):
        self._pub(self._topic("person", person_id, "car_assigned"), {"car_id": car_id})

    def central_car_arrived(self, person_id, car_id):
        self._pub(self._topic("person", person_id, "car_arrived"), {"car_id": car_id})

    def central_trip_finished(self, person_id, car_id):
        self._pub(self._topic("person", person_id, "trip_finished"), {"car_id": car_id})

    # ---- Roteamento das mensagens recebidas ----

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception as err:
            log.warning("Payload inválido em %s: %s", msg.topic, err)
            return

        prefix = self.base + "/"
        if not msg.topic.startswith(prefix):
            return
        parts = msg.topic[len(prefix):].split("/")

        # Resposta de registro de carro: car/register_reply/<req_id>
        if len(parts) == 3 and parts[0] == "car" and parts[1] == "register_reply":
            req_id = parts[2]
            with self._lock:
                pending = self._pending_reg.pop(req_id, None)
            if pending:
                evt, box = pending
                box.append(payload["car_id"])
                evt.set()
            return

        # Mensagens para a Central: central/<source>/<action>
        if len(parts) == 3 and parts[0] == "central":
            with self._lock:
                central = self._endpoints.get((CENTRAL, None))
            if central is None:
                return
            source, action = parts[1], parts[2]
            self._dispatch_central(central, source, action, payload)
            return

        # Mensagens para o Carro: car/<car_id>/<action>
        if len(parts) == 3 and parts[0] == "car":
            try:
                car_id = int(parts[1])
            except ValueError:
                return
            action = parts[2]
            with self._lock:
                car = self._endpoints.get((CAR, car_id))
            if car is None:
                return
            if action == "go_to":
                car.on_go_to(tuple(payload["position"]))
            elif action == "route":
                car.on_route([tuple(p) for p in payload["waypoints"]])
            elif action == "set_speed":
                car.on_set_speed(payload["speed"])
            return

        # Mensagens para a Pessoa: person/<person_id>/<action>
        if len(parts) == 3 and parts[0] == "person":
            person_id, action = parts[1], parts[2]
            with self._lock:
                person = self._endpoints.get((PERSON, person_id))
            if person is None:
                return
            if action == "car_assigned":
                person.on_car_assigned(payload["car_id"])
            elif action == "car_arrived":
                person.on_car_arrived(payload["car_id"])
            elif action == "trip_finished":
                person.on_trip_finished(payload["car_id"])

    def _dispatch_central(self, central, source, action, payload):
        if source == "car":
            if action == "register":
                car_id = central.on_car_register(
                    preferred_speed=payload.get("preferred_speed")
                )
                req_id = payload.get("req_id")
                if req_id:
                    self._pub(
                        self._topic("car", "register_reply", req_id),
                        {"car_id": car_id},
                    )
            elif action == "unregister":
                central.on_car_unregister(payload["car_id"])
            elif action == "report":
                central.on_car_report(
                    payload["car_id"], tuple(payload["position"]), payload["speed"]
                )
            elif action == "arrived_pickup":
                central.on_car_arrived_pickup(
                    payload["car_id"], tuple(payload["position"]), payload["speed"]
                )
            elif action == "arrived_destination":
                central.on_car_arrived_destination(
                    payload["car_id"], tuple(payload["position"]), payload["speed"]
                )
        elif source == "person":
            if action == "ride_request":
                central.on_ride_request(
                    payload["person_id"],
                    tuple(payload["position"]),
                    tuple(payload["destination"]),
                )
            elif action == "unregister":
                central.on_person_unregister(payload["person_id"])