# Simulador de Tráfego Autônomo (Central + Carros + Pessoas via MQTT)

**Equipe:**
* João Antônio Dubeux
* Brenno José

Simulação em tempo discreto de uma cidade em grade com ruas de duas mãos. Uma **Central** recebe pedidos de corrida de **Pessoas**, seleciona o carro livre mais próximo, calcula a rota (algoritmo de Dijkstra, respeitando as mãos de direção e penalizando trechos congestionados) e controla dinamicamente a velocidade dos veículos para evitar colisões.

Toda a comunicação entre **Central**, **Carros** e **Pessoas** pode ser realizada via **MQTT** (ou por chamada direta de função em memória), com visualização gráfica em tempo real utilizando **pygame**.

---

## 1. Requisitos e Bibliotecas Necessárias

| Componente | Versão / Especificação | Observação |
| :--- | :--- | :--- |
| **Python** | **3.10 ou superior** | O código utiliza anotações de tipo modernas (`dict \| None`) |
| **`paho-mqtt`** | `>= 1.6.1` (1.x ou 2.x) | Biblioteca cliente MQTT (o código detecta a versão automaticamente) |
| **`pygame-ce`** | `>= 2.4.0` | Motor gráfico da janela de simulação (`import pygame`) |
| **Broker MQTT** | `broker.hivemq.com:1883` ou **Mosquitto** local | Internet necessária apenas se utilizar o broker público |

> **Atenção:** Instale **apenas** `pygame-ce` *ou* `pygame`, nunca ambos no mesmo ambiente virtual, pois os dois pacotes fornecem o módulo `pygame` e entram em conflito.

---

## 2. Estrutura de Diretórios do Projeto

Certifique-se de que a estrutura de pastas esteja organizada exatamente conforme abaixo, mantendo a pasta `traffic/` como um pacote Python ao lado do `main.py`:

```text
MQTT/
├── main.py                  # Ponto de entrada principal da simulação
├── config.json              # Parâmetros da cidade, frota, passageiros e MQTT
├── test_external_mqtt.py    # Script de teste simulando um cliente externo via MQTT
├── topics_MQTT.txt          # Resumo rápido dos tópicos MQTT
├── README.md                # Este manual de instalação e execução
└── traffic/                 # Pacote principal do simulador
    ├── __init__.py          # Arquivo vazio obrigatório para reconhecimento do pacote
    ├── car.py               # Lógica dos veículos, estados e movimentação por waypoints
    ├── central.py           # Central de despacho, roteamento e controle anticolisão
    ├── comm.py              # Interface base Communication e modo function
    ├── geometry.py          # Definição geométrica da cidade, ruas e faixas
    ├── mqtt_comm.py         # Implementação da comunicação via paho-mqtt
    ├── person.py            # Lógica dos passageiros e pedidos de corrida
    ├── Routing.py           # Cálculo de rotas (atenção ao "R" maiúsculo)
    ├── settings.py          # Configurações de velocidade e intervalos de tempo
    ├── simulator.py         # Motor de avanço em tempo discreto
    └── visualizer.py        # Interface gráfica em pygame
```

> **Nota para usuários Linux/macOS:** O sistema de arquivos diferencia letras maiúsculas de minúsculas. Não renomeie `Routing.py` para `routing.py`.

---

## 3. Instalação Passo a Passo (Windows e Linux)

### 3.1 Preparação no Windows (PowerShell ou CMD)

1. Abra o **PowerShell** ou **Prompt de Comando** e navegue até a pasta do projeto:
   ```powershell
   cd C:\caminho\para\sua\pasta\MQTT
   ```
2. Verifique se o Python é 3.10 ou superior:
   ```powershell
   python --version
   ```
3. Crie e ative um ambiente virtual (`venv`):
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   ```
   *(Se o PowerShell bloquear a execução de scripts, execute antes: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`)*
4. Atualize o `pip` e instale as bibliotecas obrigatórias:
   ```powershell
   python -m pip install --upgrade pip
   pip install paho-mqtt pygame-ce
   ```
5. Garanta que o arquivo `traffic\__init__.py` exista:
   ```powershell
   if not exist traffic\__init__.py type nul > traffic\__init__.py
   ```
6. Teste se as importações estão funcionando:
   ```powershell
   python -c "import paho.mqtt.client, pygame; print('Ambiente Windows OK!')"
   ```

---

### 3.2 Preparação no Linux (Ubuntu / Debian / Mint / Fedora)

1. Abra o **Terminal** e entre na pasta do projeto:
   ```bash
   cd /caminho/para/sua/pasta/MQTT
   ```
2. Garanta que o Python 3, o `venv` e o `pip` estejam instalados no sistema:
   ```bash
   # Ubuntu / Debian:
   sudo apt update
   sudo apt install -y python3 python3-venv python3-pip
   ```
3. Crie e ative o ambiente virtual:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
4. Instale as bibliotecas necessárias:
   ```bash
   pip install --upgrade pip
   pip install paho-mqtt pygame-ce
   ```
5. Garanta que o arquivo `traffic/__init__.py` exista:
   ```bash
   touch traffic/__init__.py
   ```
6. Teste as importações:
   ```bash
   python -c "import paho.mqtt.client, pygame; print('Ambiente Linux OK!')"
   ```

---

## 4. Configuração do `config.json`

Antes de iniciar, revise os principais campos do arquivo `config.json`:

| Chave | Valor Padrão | Descrição |
| :--- | :--- | :--- |
| `comm` | `"mqtt"` | `"mqtt"` para comunicação via broker ou `"function"` para rodar localmente sem rede |
| `mqtt.host` | `"broker.hivemq.com"` | Endereço do broker MQTT (`"localhost"` se usar broker local) |
| `mqtt.port` | `1883` | Porta TCP padrão do broker MQTT |
| `mqtt.base_topic` | `"traffic_DB_joao_brenno"` | Prefixo único dos tópicos. **Use um nome exclusivo** no broker público |
| `dt` | `0.1` | Passo de integração física da simulação (em segundos) |
| `duration` | `6000` | Duração máxima da simulação em segundos simulados (`null` = sem limite) |
| `report_interval` | `0.2` | Intervalo de envio de telemetria dos carros em movimento (segundos) |
| `max_speed` | `15.0` | Velocidade máxima permitida na cidade (m/s) |
| `default_speed` | `10.0` | Velocidade padrão caso o carro não tenha `preferred_speed` (m/s) |
| `lane_width` | `3.0` | Largura de cada faixa em metros (largura total da rua = `2 × lane_width`) |

### Opcional: Instalar e Usar um Broker MQTT Local (Mosquitto)

Para eliminar qualquer latência da internet ou interferência de terceiros no broker público:

* **No Linux (Ubuntu/Debian):**
  ```bash
  sudo apt install -y mosquitto mosquitto-clients
  sudo systemctl enable --now mosquitto
  ```
* **No Windows:**
  1. Baixe o instalador oficial em [mosquitto.org/download](https://mosquitto.org/download/).
  2. Após instalar, inicie o serviço pelo PowerShell (como Administrador):
     ```powershell
     net start mosquitto
     ```
* **Ajuste no `config.json`:**
  ```json
  "mqtt": {
    "host": "localhost",
    "port": 1883,
    "base_topic": "traffic_local"
  }
  ```

---

## 5. Como Executar o Programa

### 5.1 Rodando a Simulação Principal

Com o ambiente virtual `.venv` ativado na pasta raiz do projeto:

* **Windows:**
  ```powershell
  python main.py
  ```
* **Linux:**
  ```bash
  python3 main.py
  ```

**Fluxo de execução:**
1. O programa lê o `config.json`, constrói a malha viária e conecta ao broker MQTT.
2. Registra a **Central**, os **Carros** (que recebem IDs sequenciais `1, 2, 3...`) e as **Pessoas** (`p0, p1, p2...`).
3. As pessoas solicitam suas corridas e a Central despacha os veículos mais próximos, gerenciando velocidade e anticolisão.
4. A janela gráfica abre exibindo o mapa, passageiros, destinos e placar de entregas.

**Controles de Teclado na Janela:**
* `ESPAÇO`: Pausa ou retoma a simulação.
* `↑` / `↓` (Setas para cima/baixo): Aumenta ou diminui a velocidade da simulação.
* `F` ou `F11`: Alterna modo tela cheia.
* `ESC` ou fechar janela: Encerra a simulação e exibe o relatório final no terminal.

---

### 5.2 Rodando o Teste de Integração Externa (`test_external_mqtt.py`)

Este script simula um programa de terceiros conectando-se à sua Central via MQTT (cadastrando um novo carro e um novo passageiro em tempo real):

1. Deixe o `main.py` rodando no **Terminal 1** (com `"comm": "mqtt"` no `config.json`).
2. Abra um **Terminal 2**, entre na mesma pasta, ative o `.venv` e execute:
   * **Windows:**
     ```powershell
     .venv\Scripts\activate
     python test_external_mqtt.py
     ```
   * **Linux:**
     ```bash
     source .venv/bin/activate
     python3 test_external_mqtt.py
     ```
3. Um veículo externo (`C17`) aparecerá no mapa, buscará o passageiro externo, concluirá a viagem e será descadastrado automaticamente ao final.

---

## 6. Especificação Completa dos Tópicos MQTT

* **Prefixo (`<base>`):** Definido em `config.json` $\rightarrow$ `mqtt.base_topic`.
* **Formato das Mensagens:** JSON codificado em UTF-8.
* **QoS:** `1` para comandos e eventos críticos (registro, rotas, velocidades, embarque/desembarque); `0` para telemetria contínua (`report`).

### 6.1 Carro $\rightarrow$ Central

| Tópico | QoS | Payload JSON | Descrição |
| :--- | :---: | :--- | :--- |
| `<base>/central/car/register` | 1 | `{"req_id": "abc123", "preferred_speed": 12.0}` | Solicita cadastro de novo carro na Central |
| `<base>/central/car/unregister` | 1 | `{"car_id": 1}` | Remove o carro da simulação |
| `<base>/central/car/report` | 0 | `{"car_id": 1, "position": [271.5, 100.0], "speed": 10.0}` | Envia posição e velocidade atuais |
| `<base>/central/car/arrived_pickup` | 1 | `{"car_id": 1, "position": [271.5, 100.0], "speed": 0.0}` | Informa chegada ao ponto de embarque |
| `<base>/central/car/arrived_destination` | 1 | `{"car_id": 1, "position": [734.5, 500.0], "speed": 0.0}` | Informa chegada ao destino final |

### 6.2 Pessoa $\rightarrow$ Central

| Tópico | QoS | Payload JSON | Descrição |
| :--- | :---: | :--- | :--- |
| `<base>/central/person/ride_request` | 1 | `{"person_id": "p0", "position": [180.0, 41.5], "destination": [860.0, 944.5]}` | Solicita uma corrida da origem ao destino |
| `<base>/central/person/unregister` | 1 | `{"person_id": "p0"}` | Cancela pedido e remove passageiro |

### 6.3 Central $\rightarrow$ Carro

| Tópico | QoS | Payload JSON | Descrição |
| :--- | :---: | :--- | :--- |
| `<base>/car/register_reply/<req_id>` | 1 | `{"car_id": 1}` | Retorna o ID único atribuído ao carro |
| `<base>/car/<car_id>/go_to` | 1 | `{"position": [180.0, 41.5]}` | Define o alvo de embarque do passageiro |
| `<base>/car/<car_id>/route` | 1 | `{"waypoints": [[271.5, 41.5], [180.0, 41.5]]}` | Envia lista ordenada de coordenadas da rota |
| `<base>/car/<car_id>/set_speed` | 1 | `{"speed": 10.0}` | Ajusta a velocidade alvo (controle anticolisão) |

### 6.4 Central $\rightarrow$ Pessoa

| Tópico | QoS | Payload JSON | Descrição |
| :--- | :---: | :--- | :--- |
| `<base>/person/<person_id>/car_assigned` | 1 | `{"car_id": 1}` | Notifica qual carro foi despachado |
| `<base>/person/<person_id>/car_arrived` | 1 | `{"car_id": 1}` | Notifica que o carro chegou para embarque |
| `<base>/person/<person_id>/trip_finished` | 1 | `{"car_id": 1}` | Notifica a conclusão da viagem no destino |

### 6.5 Inscrições (Wildcards) por Entidade

* **Central assina:**
  * `<base>/central/car/+`
  * `<base>/central/person/+`
* **Carro assina:**
  * `<base>/car/register_reply/<req_id>` *(temporariamente, apenas durante o registro)*
  * `<base>/car/<car_id>/+`
* **Pessoa assina:**
  * `<base>/person/<person_id>/+`

---

## 7. Solução de Problemas Comuns

| Problema | Causa Provável e Solução |
| :--- | :--- |
| `ModuleNotFoundError: No module named 'traffic'` | Você executou o script fora da pasta raiz ou falta o arquivo `traffic/__init__.py`. Entre na pasta onde está o `main.py` e rode novamente. |
| `ModuleNotFoundError: No module named 'paho'` ou `'pygame'` | O ambiente virtual `.venv` não está ativado. Ative-o (`.venv\Scripts\activate` no Windows ou `source .venv/bin/activate` no Linux) e instale com `pip install paho-mqtt pygame-ce`. |
| `TimeoutError: Não conectou ao broker MQTT` | Sem acesso à internet, firewall bloqueando a porta `1883` ou instabilidade no broker público. Instale o Mosquitto localmente ou mude `"comm": "function"` no `config.json`. |
| Carros de outras pessoas aparecendo no mapa | O `base_topic` no `config.json` está igual ao de outro usuário conectado ao `broker.hivemq.com`. Altere para um nome exclusivo. |
| Janela muito grande ou muito pequena na tela | Defina a escala antes de rodar: no Linux use `ZELDA_SCALE=1.2 python3 main.py`; no Windows PowerShell use `$env:ZELDA_SCALE="1.2"; python main.py`. |