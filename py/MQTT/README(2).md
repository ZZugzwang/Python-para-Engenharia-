# Simulador de Tráfego Autônomo (Central + Carros + Pessoas via MQTT)

Equipe:
João Antônio Dubeux -
Brenno José -

Simulação em tempo discreto de uma cidade em grade com ruas de duas mãos. Uma **Central** recebe pedidos de corrida
de **Pessoas**, escolhe o carro livre mais próximo, calcula a rota (Dijkstra, respeitando as mãos de direção e
penalizando trechos com tráfego) e controla a velocidade dos carros para evitar colisões. Toda a comunicação entre
Central, Carros e Pessoas pode ser feita por **MQTT** (ou por chamada direta de função), e a simulação é exibida em
uma janela **pygame** (estilo Zelda GBA).

---

## 1. Requisitos

| Item | Versão / observação |
|------|---------------------|
| Python | **3.10 ou superior** (o código usa a sintaxe `dict \| None`) |
| `paho-mqtt` | 1.x ou 2.x (o código detecta a versão automaticamente) |
| `pygame-ce` | qualquer versão recente (o visualizador faz `import pygame`) |
| Broker MQTT | `broker.hivemq.com:1883` (público, padrão do `config.json`) **ou** um broker local (ex.: Mosquitto) |
| Internet | necessária apenas se usar o broker público |

Todo o restante usa apenas a biblioteca padrão do Python (`json`, `threading`, `heapq`, `dataclasses`, `logging`, ...).

> Use **`pygame-ce`** *ou* `pygame`, nunca os dois instalados juntos (conflitam, pois ambos fornecem o módulo `pygame`).

---

## 2. Estrutura de pastas

O código importa os módulos como `traffic.<módulo>`, então os arquivos da biblioteca precisam ficar dentro de uma
pasta chamada **`traffic/`**, ao lado do `main.py`:

```
projeto/
├── main.py                  # ponto de entrada da simulação
├── config.json              # configuração (cidade, carros, pessoas, MQTT)
├── test_external_mqtt.py    # simula um programa externo (carro + pessoa) via MQTT
├── topics_MQTT.txt          # referência dos tópicos MQTT
└── traffic/
    ├── __init__.py          # arquivo vazio (torna a pasta um pacote)
    ├── car.py               # carro: estados, movimento ao longo dos waypoints
    ├── central.py           # Central: despacho, rotas, anti-colisão
    ├── comm.py              # interface Communication + FunctionCallCommunication
    ├── geometry.py          # cidade, ruas, faixas
    ├── mqtt_comm.py         # MqttCommunication (paho-mqtt)
    ├── person.py            # pessoa (passageiro)
    ├── Routing.py           # planejamento de rotas (note o "R" maiúsculo)
    ├── settings.py          # velocidades e tempos
    ├── simulator.py         # laço de simulação em tempo discreto
    └── visualizer.py        # janela pygame
```

Atenção: o arquivo é **`Routing.py`** (R maiúsculo) e é importado como `traffic.Routing`. Em Linux/macOS os nomes
diferenciam maiúsculas de minúsculas, então não renomeie.

---

## 3. Instalação passo a passo

```bash
# 1) Entre na pasta do projeto
cd projeto

# 2) (Recomendado) crie e ative um ambiente virtual
python -m venv .venv
source .venv/bin/activate          # Linux/macOS
# .venv\Scripts\activate           # Windows (PowerShell/CMD)

# 3) Instale as dependências
pip install paho-mqtt pygame-ce

# 4) Crie o arquivo vazio do pacote, se ainda não existir
touch traffic/__init__.py          # Windows: type nul > traffic\__init__.py
```

Verifique rapidamente:

```bash
python -c "import paho.mqtt.client, pygame; print('ok')"
python --version                    # deve ser >= 3.10
```

---

## 4. Configuração (`config.json`)

| Chave | Significado |
|-------|-------------|
| `comm` | `"mqtt"` (padrão) ou `"function"` (chamada direta, sem broker) |
| `mqtt.host` / `mqtt.port` | endereço do broker (padrão `broker.hivemq.com` / `1883`) |
| `mqtt.base_topic` | prefixo de todos os tópicos (padrão `traffic_DB`) |
| `dt` | passo de simulação em segundos (0.1) |
| `report_interval` | intervalo entre relatórios de posição dos carros, em s (0.3) |
| `max_speed` / `default_speed` | velocidade máxima e padrão (m/s) |
| `lane_width` | largura de cada faixa em metros (cada rua tem `2 × lane_width`) |
| `city.width` / `city.height` | dimensões da cidade em metros |
| `horizontal_streets` / `vertical_streets` | ruas (cada uma com o comprimento exato da cidade) |
| `cars[]` | `position` inicial `[x, y]` e `preferred_speed` |
| `people[]` | `position` `[x, y]` e `destination` `[x, y]` |

Regras importantes:

- Toda posição de carro, pessoa ou destino **precisa estar sobre uma rua**; pedidos fora das ruas são rejeitados.
- Posições nas faixas: em ruas horizontais, faixa leste = `y_rua + 1.5`, faixa oeste = `y_rua + 4.5`; em ruas
  verticais, faixa sul = `x_rua + 1.5`, faixa norte = `x_rua + 4.5` (com `lane_width = 3`).
- **Broker público:** `broker.hivemq.com` é compartilhado por qualquer pessoa. Troque `mqtt.base_topic` por um nome
  único (ex.: `traffic_SEUNOME_123`) para não misturar mensagens com outros usuários.

### Usar um broker local (opcional)

```bash
# Ubuntu/Debian
sudo apt install mosquitto && sudo systemctl start mosquitto
# macOS:  brew install mosquitto && brew services start mosquitto
```

Depois ajuste no `config.json`: `"host": "localhost"`, `"port": 1883`.

### Rodar sem MQTT

Defina `"comm": "function"` no `config.json`. Não precisa de broker nem de internet (o `test_external_mqtt.py`
não funciona nesse modo).

---

## 5. Como executar

### 5.1 Simulação principal

```bash
python main.py
```

O que acontece:

1. Carrega o `config.json`, cria a cidade e conecta ao broker (modo `mqtt`).
2. Registra a Central, os carros (que recebem IDs `1, 2, 3, ...`) e as pessoas (`p0, p1, ...`).
3. Todas as pessoas pedem corrida; a Central despacha o carro livre mais próximo.
4. Carros ociosos são enviados para cruzamentos aleatórios.
5. A janela pygame abre e roda por até 600 s simulados. Ao fechar, imprime o estado final de pessoas e carros.

**Teclas na janela:** `ESPAÇO` pausa · `↑`/`↓` velocidade da simulação · `F` ou `F11` tela cheia · `ESC` fecha.

### 5.2 Teste com programa externo (opcional)

Com o `main.py` **já rodando**, abra **outro terminal** (mesmo ambiente virtual) e execute:

```bash
python test_external_mqtt.py
```

Este script simula um programa de terceiros: pede cadastro de um carro à Central (que responde com um `car_id`
único), registra uma pessoa externa, pede uma corrida `[274.5, 400.0] → [734.5, 731.5]`, segue as rotas e
velocidades enviadas pela Central, avisa chegada ao embarque e ao destino e, no fim, descadastra carro e pessoa.
O carro externo aparece no mapa como `C<id>`. O teste termina sozinho em no máximo 45 s.

> Os dois programas precisam usar o **mesmo** `config.json` (mesmos `host`, `port` e `base_topic`).

---

## 6. Tópicos MQTT

- **Prefixo:** `<base>` = `mqtt.base_topic` do `config.json` (padrão deste projeto: `traffic_DB`).
- **QoS:** 1 · **Payload:** JSON em UTF-8 (o teste externo envia os `report` com QoS 0, o que também é aceito).
- Tópicos completos têm o formato `<base>/<caminho>`, por exemplo `traffic_DB/central/car/register`.

### 6.1 Carro → Central

| Tópico | Payload |
|--------|---------|
| `<base>/central/car/register` | `{"req_id": "str", "preferred_speed": 12.0}` |
| `<base>/central/car/unregister` | `{"car_id": 1}` |
| `<base>/central/car/report` | `{"car_id": 1, "position": [x, y], "speed": 10.0}` |
| `<base>/central/car/arrived_pickup` | `{"car_id": 1, "position": [x, y], "speed": 0.0}` |
| `<base>/central/car/arrived_destination` | `{"car_id": 1, "position": [x, y], "speed": 0.0}` |

### 6.2 Pessoa → Central

| Tópico | Payload |
|--------|---------|
| `<base>/central/person/ride_request` | `{"person_id": "p0", "position": [x, y], "destination": [x, y]}` |
| `<base>/central/person/unregister` | `{"person_id": "p0"}` |

### 6.3 Central → Carro

| Tópico | Payload |
|--------|---------|
| `<base>/car/register_reply/<req_id>` | `{"car_id": 1}` |
| `<base>/car/<car_id>/go_to` | `{"position": [x, y]}` |
| `<base>/car/<car_id>/route` | `{"waypoints": [[x1, y1], [x2, y2], ...]}` |
| `<base>/car/<car_id>/set_speed` | `{"speed": 10.0}` |

### 6.4 Central → Pessoa

| Tópico | Payload |
|--------|---------|
| `<base>/person/<person_id>/car_assigned` | `{"car_id": 1}` |
| `<base>/person/<person_id>/car_arrived` | `{"car_id": 1}` |
| `<base>/person/<person_id>/trip_finished` | `{"car_id": 1}` |

### 6.5 Assinaturas (wildcards) por entidade

| Entidade | Assina |
|----------|--------|
| Central | `<base>/central/car/+` e `<base>/central/person/+` |
| Carro | `<base>/car/register_reply/<req_id>` (só durante o cadastro) e `<base>/car/<car_id>/+` |
| Pessoa | `<base>/person/<person_id>/+` |

### 6.6 Sequência de uma corrida

1. **Cadastro do carro:** carro publica `central/car/register` → Central responde em `car/register_reply/<req_id>` com o `car_id` → carro assina `car/<car_id>/+` e envia o primeiro `central/car/report`.
2. **Pedido:** pessoa publica `central/person/ride_request`.
3. **Despacho:** Central publica `person/<id>/car_assigned` e, para o carro escolhido, `go_to`, `route` (até o embarque) e `set_speed`.
4. **Embarque:** o carro publica `central/car/arrived_pickup`; a Central publica `person/<id>/car_arrived`, a nova `route` (até o destino) e `set_speed`.
5. **Viagem:** durante todo o trajeto o carro publica `central/car/report` (a cada `report_interval` e ao entrar em uma rua nova); a Central ajusta a velocidade com `set_speed` para manter distância segura.
6. **Fim:** o carro publica `central/car/arrived_destination`; a Central publica `person/<id>/trip_finished`.
7. **Descadastro (opcional):** `central/car/unregister` e `central/person/unregister`. IDs de carro nunca são reutilizados.

### 6.7 Testar manualmente com `mosquitto_sub` / `mosquitto_pub`

```bash
# ver tudo que passa pelo sistema
mosquitto_sub -h broker.hivemq.com -t "traffic_DB/#" -v

# pedir uma corrida à mão
mosquitto_pub -h broker.hivemq.com -t "traffic_DB/central/person/ride_request" \
  -m '{"person_id":"manual1","position":[274.5,400.0],"destination":[734.5,731.5]}'
```

---

## 7. Solução de problemas

| Sintoma | Causa provável / solução |
|---------|--------------------------|
| `ModuleNotFoundError: No module named 'traffic'` | os módulos não estão na pasta `traffic/` ou falta o `__init__.py`; rode `python main.py` de dentro da pasta do projeto |
| `ModuleNotFoundError: paho` ou `pygame` | `pip install paho-mqtt pygame-ce` no ambiente virtual ativo |
| `TimeoutError: Não conectou ao broker MQTT` | sem internet, firewall bloqueando a porta 1883 ou broker fora do ar; teste um broker local |
| `Central não respondeu ao registro do carro` | mensagens de outro projeto no mesmo `base_topic` ou Central não iniciada; use um `base_topic` único |
| `test_external_mqtt.py` diz que a Central não respondeu | o `main.py` não está rodando em modo `mqtt`, ou os `config.json` dos dois diferem |
| Carros/pessoas de outros alunos aparecendo | `base_topic` compartilhado no broker público; troque por um nome único |
| `TypeError` em `settings.py` (`dict \| None`) | Python anterior a 3.10; atualize o Python |
| Janela do pygame não abre (Linux sem display) | execute em ambiente com interface gráfica (ou defina `SDL_VIDEODRIVER` adequado) |
| Janela muito grande/pequena | defina a variável de ambiente `ZELDA_SCALE` (ex.: `ZELDA_SCALE=1.5 python main.py`) |
| Animação lenta/rápida | ajuste `steps_per_frame` no `main.py` ou use `↑`/`↓` durante a execução |

---

## 8. Resumo rápido

```bash
pip install paho-mqtt pygame-ce
# garanta: main.py + config.json ao lado da pasta traffic/ (com __init__.py)
# edite config.json -> mqtt.base_topic com um nome único
python main.py                      # terminal 1
python test_external_mqtt.py        # terminal 2 (opcional)
```
