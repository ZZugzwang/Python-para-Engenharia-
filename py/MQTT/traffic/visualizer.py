"""Visualização 2D estilo painel de controle usando Matplotlib."""
from collections import deque
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.lines import Line2D
import math


def run_visual(sim, city, cars, people, duration=600, stop_when=None, steps_per_frame=2):
    """Roda o Simulator sincronizado com uma janela animada em tema escuro."""
    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(9, 8), facecolor="#0f172a")
    ax.set_facecolor("#0f172a")

    width = getattr(city, "width", 1000.0)
    height = getattr(city, "height", 1000.0)
    ax.set_xlim(-20, width + 20)
    ax.set_ylim(-20, height + 20)
    ax.set_aspect("equal")

    # Remove bordas e eixos poluídos
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])

    # 1. Desenha as ruas (borda + asfalto + faixa tracejada)
    for h in city.horizontals:
        lo, hi = h.axis_range
        y = h.centerline
        ax.plot([lo, hi], [y, y], color="#334155", linewidth=16, solid_capstyle="butt", zorder=1)
        ax.plot([lo, hi], [y, y], color="#1e293b", linewidth=13, solid_capstyle="butt", zorder=2)
        ax.plot([lo, hi], [y, y], color="#475569", linewidth=1, linestyle=(0, (6, 6)), zorder=3)

    for v in city.verticals:
        lo, hi = v.axis_range
        x = v.centerline
        ax.plot([x, x], [lo, hi], color="#334155", linewidth=16, solid_capstyle="butt", zorder=1)
        ax.plot([x, x], [lo, hi], color="#1e293b", linewidth=13, solid_capstyle="butt", zorder=2)
        ax.plot([x, x], [lo, hi], color="#475569", linewidth=1, linestyle=(0, (6, 6)), zorder=3)

    # 2. Destinos das pessoas (alvo com anel externo)
    for p in people:
        snap = p.snapshot()
        dx, dy = snap["destination"]
        ax.scatter(dx, dy, s=180, facecolors="none", edgecolors="#f43f5e", linewidths=1.5, alpha=0.6, zorder=4)
        ax.scatter(dx, dy, marker="x", s=55, color="#fb7185", linewidths=2, zorder=5)
        ax.text(
            dx + 14, dy + 14, f"Dest {p.id}",
            fontsize=8, color="#fda4af", fontweight="bold", zorder=6,
        )

    # 3. Estruturas dinâmicas indexadas por car_id (suporta add/remove em tempo real)
    trails = {}       # car_id -> deque[(x, y)]
    trail_lines = {}  # car_id -> Line2D
    car_labels = {}   # car_id -> Text

    # 4. Marcadores dinâmicos (halo + núcleo para carros, triângulo para pessoas)
    car_halo = ax.scatter([], [], s=80, alpha=0.20, edgecolors="none", zorder=6)
    car_core = ax.scatter([], [], s=28, edgecolors="#ffffff", linewidths=0.8, zorder=7)
    person_scatter = ax.scatter(
        [], [], s=40, marker="^", color="#38bdf8", edgecolors="#ffffff", linewidths=0.6, zorder=6
    )

    person_labels = [
        ax.text(0, 0, "", fontsize=8, color="#7dd3fc", fontweight="bold", zorder=8)
        for _ in people
    ]

    state_colors = {
        "parked": "#94a3b8",      # cinza azulado (estacionado)
        "to_pickup": "#f59e0b",   # âmbar (indo buscar)
        "at_pickup": "#f59e0b",   # âmbar (embarcando)
        "on_trip": "#10b981",     # verde esmeralda (em viagem)
    }

    # Legenda no rodapé
    legend_elements = [
        Line2D([0], [0], marker="o", color="w", label="Estacionado", markerfacecolor="#94a3b8", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="o", color="w", label="Indo buscar", markerfacecolor="#f59e0b", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="o", color="w", label="Em viagem", markerfacecolor="#10b981", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="^", color="w", label="Passageiro", markerfacecolor="#38bdf8", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="x", color="#fb7185", label="Destino", markersize=8, linestyle="None"),
    ]
    ax.legend(
        handles=legend_elements, loc="lower center", bbox_to_anchor=(0.5, -0.06),
        ncol=5, frameon=False, fontsize=8.5, labelcolor="#cbd5e1",
    )

    comm_name = type(sim.central.comm).__name__
    mode_label = "MQTT" if "Mqtt" in comm_name else "Função"
    title = ax.set_title("", fontsize=12, fontweight="bold", color="#f8fafc", pad=12)

    display_pos = {}      # cid -> [x, y] suavizado para todos os carros
    parked_frames = {}    # cid -> quadros consecutivos em estado "parked"

    def _collect_car_snapshots():
        local_cars = sim.cars_list() if hasattr(sim, "cars_list") else cars
        snaps = {}
        local_ids = set()
        for car in local_cars:
            s = car.snapshot()
            if s["id"] is not None:
                snaps[s["id"]] = s
                local_ids.add(s["id"])

        external_ids = set()
        for cid, info in sim.central.cars_snapshot().items():
            if cid not in snaps and info["position"] is not None:
                snaps[cid] = {
                    "id": cid,
                    "position": info["position"],
                    "speed": info["speed"],
                    "state": "on_trip" if info["busy"] else "parked",
                }
                external_ids.add(cid)
        return snaps, external_ids

    def update(_frame):
        for _ in range(steps_per_frame):
            if sim.time >= duration or (stop_when is not None and stop_when()):
                anim.event_source.stop()
                break
            sim.step()

        snaps, external_ids = _collect_car_snapshots()
        current_ids = set(snaps.keys())

        for removed_id in list(trails.keys()):
            if removed_id not in current_ids:
                display_pos.pop(removed_id, None)
                parked_frames.pop(removed_id, None)
                trails.pop(removed_id, None)
                line = trail_lines.pop(removed_id, None)
                if line is not None:
                    line.remove()
                lbl = car_labels.pop(removed_id, None)
                if lbl is not None:
                    lbl.remove()
        car_positions, car_colors = [], []
        active_cars = 0

        for cid, snap in snaps.items():
            tx, ty = snap["position"]
            vx, vy = tx, ty

            # Só puxa para o acostamento após ~5 quadros estacionado (evita piscar quando assume corrida da fila)
            if snap["state"] == "parked":
                parked_frames[cid] = parked_frames.get(cid, 0) + 1
                if parked_frames[cid] >= 5:
                    park_offset = 22.0
                    for s in city.street_at((tx, ty)):
                        if s.orientation == "H":
                            vy = s.centerline - park_offset if ty < s.centerline else s.centerline + park_offset
                        else:
                            vx = s.centerline - park_offset if tx < s.centerline else s.centerline + park_offset
            else:
                parked_frames[cid] = 0

            # Interpola suavemente a entrada/saída da vaga e o movimento do carro externo
            if cid not in display_pos:
                display_pos[cid] = [vx, vy]
            else:
                cx, cy = display_pos[cid]
                dist_jump = math.hypot(vx - cx, vy - cy)
                if dist_jump > 150.0:
                    display_pos[cid] = [vx, vy]
                else:
                    if cid in external_ids:
                        alpha = 0.30
                    elif snap["state"] == "parked" or dist_jump > 8.0:
                        alpha = 0.25   # desliza suavemente para dentro/fora do acostamento
                    else:
                        alpha = 0.85   # acompanha o movimento normal na pista sem atraso
                    display_pos[cid] = [cx + (vx - cx) * alpha, cy + (vy - cy) * alpha]

            x, y = display_pos[cid]
            color = state_colors.get(snap["state"], "#38bdf8")

            if snap["state"] != "parked":
                active_cars += 1

            car_positions.append((x, y))
            car_colors.append(color)

            # Cria rastro e rótulo dinamicamente se for um carro novo
            if cid not in trails:
                trails[cid] = deque(maxlen=15)
                trail_lines[cid] = ax.plot(
                    [], [], linewidth=1.4, alpha=0.45, solid_capstyle="round", zorder=4
                )[0]
                car_labels[cid] = ax.text(
                    0, 0, "", fontsize=7, fontweight="bold", color="#f8fafc",
                    bbox=dict(boxstyle="round,pad=0.15", fc="#0f172a", ec="#334155", alpha=0.75),
                    zorder=8,
                )

            trails[cid].append((x, y))
            xs, ys = zip(*trails[cid])
            trail_lines[cid].set_data(xs, ys)
            trail_lines[cid].set_color(color)

            car_labels[cid].set_position((x + 9, y + 9))
            car_labels[cid].set_text(f"C{cid}")

        if car_positions:
            car_halo.set_offsets(car_positions)
            car_halo.set_facecolors(car_colors)
            car_core.set_offsets(car_positions)
            car_core.set_facecolors(car_colors)
        else:
            empty = [[float("nan"), float("nan")]]
            car_halo.set_offsets(empty)
            car_core.set_offsets(empty)

        p_positions = []
        arrived_count = 0
        for p, label in zip(people, person_labels):
            snap = p.snapshot()
            x, y = snap["position"]
            if snap["state"] == "arrived":
                arrived_count += 1
            if snap["state"] == "in_car":
                label.set_text("")
            else:
                p_positions.append((x, y))
                label.set_position((x + 12, y - 20))
                label.set_text(f"{p.id}")

        if p_positions:
            person_scatter.set_offsets(p_positions)
        else:
            person_scatter.set_offsets([[float("nan"), float("nan")]])

        title.set_text(
            f"Simulação de Tráfego Autônomo ({mode_label})   |   t = {sim.time:.1f} s   |   "
            f"Carros ativos: {active_cars}/{len(snaps)}   |   Entregas: {arrived_count}/{len(people)}"
        )
        return [
            car_halo, car_core, person_scatter, title,
            *trail_lines.values(), *car_labels.values(), *person_labels,
        ]

    interval_ms = max(15, int(sim.settings.dt * 1000))
    anim = FuncAnimation(fig, update, interval=interval_ms, blit=False, cache_frame_data=False)
    plt.tight_layout()
    plt.show()
    return sim.time