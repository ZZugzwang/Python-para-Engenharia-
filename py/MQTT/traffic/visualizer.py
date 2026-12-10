"""Visualização 2D estilo painel de controle usando Matplotlib."""
from collections import deque
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from matplotlib.lines import Line2D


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
            fontsize=8, color="#fda4af", fontweight="bold", zorder=6
        )

    # 3. Rastros (trails) dos carros
    trails = {i: deque(maxlen=25) for i in range(len(cars))}
    trail_lines = [
        ax.plot([], [], linewidth=2.5, alpha=0.45, solid_capstyle="round", zorder=4)[0]
        for _ in cars
    ]

    # 4. Marcadores dinâmicos (halo + núcleo para carros, triângulo para pessoas)
    car_halo = ax.scatter([], [], s=280, alpha=0.25, edgecolors="none", zorder=6)
    car_core = ax.scatter([], [], s=95, edgecolors="#ffffff", linewidths=1.2, zorder=7)
    person_scatter = ax.scatter(
        [], [], s=90, marker="^", color="#38bdf8", edgecolors="#ffffff", linewidths=0.8, zorder=6
    )

    car_labels = [
        ax.text(
            0, 0, "", fontsize=8, fontweight="bold", color="#f8fafc",
            bbox=dict(boxstyle="round,pad=0.2", fc="#0f172a", ec="#334155", alpha=0.8),
            zorder=8,
        )
        for _ in cars
    ]
    person_labels = [
        ax.text(0, 0, "", fontsize=8, color="#7dd3fc", fontweight="bold", zorder=8)
        for _ in people
    ]

    state_colors = {
        "parked": "#94a3b8",          # cinza azulado
        "to_pickup": "#f59e0b",       # âmbar (indo buscar)
        "to_destination": "#10b981",  # verde esmeralda (em corrida)
    }

    # Legenda limpa no rodapé
    legend_elements = [
        Line2D([0], [0], marker="o", color="w", label="Estacionado", markerfacecolor="#94a3b8", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="o", color="w", label="Indo buscar", markerfacecolor="#f59e0b", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="o", color="w", label="Em viagem", markerfacecolor="#10b981", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="^", color="w", label="Passageiro", markerfacecolor="#38bdf8", markersize=8, linestyle="None"),
        Line2D([0], [0], marker="x", color="#fb7185", label="Destino", markersize=8, linestyle="None"),
    ]
    ax.legend(
        handles=legend_elements, loc="lower center", bbox_to_anchor=(0.5, -0.06),
        ncol=5, frameon=False, fontsize=8.5, labelcolor="#cbd5e1"
    )

    title = ax.set_title("", fontsize=12, fontweight="bold", color="#f8fafc", pad=12)

    def update(_frame):
        for _ in range(steps_per_frame):
            if sim.time >= duration or (stop_when is not None and stop_when()):
                anim.event_source.stop()
                break
            sim.step()

        car_positions, car_colors = [], []
        active_cars = 0

        for idx, (car, label, line) in enumerate(zip(cars, car_labels, trail_lines)):
            snap = car.snapshot()
            x, y = snap["position"]
            color = state_colors.get(snap["state"], "#38bdf8")

            if snap["state"] != "parked":
                active_cars += 1

            car_positions.append((x, y))
            car_colors.append(color)

            # Atualiza rastro
            trails[idx].append((x, y))
            xs, ys = zip(*trails[idx])
            line.set_data(xs, ys)
            line.set_color(color)

            label.set_position((x + 14, y + 14))
            label.set_text(f"C{snap['id']}")

        if car_positions:
            car_halo.set_offsets(car_positions)
            car_halo.set_facecolors(car_colors)
            car_core.set_offsets(car_positions)
            car_core.set_facecolors(car_colors)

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
            f"Simulação de Tráfego Autônomo (MQTT)   |   t = {sim.time:.1f} s   |   "
            f"Carros ativos: {active_cars}/{len(cars)}   |   Entregas: {arrived_count}/{len(people)}"
        )
        return [car_halo, car_core, person_scatter, title, *trail_lines, *car_labels, *person_labels]

    interval_ms = max(15, int(sim.settings.dt * 1000))
    anim = FuncAnimation(fig, update, interval=interval_ms, blit=False, cache_frame_data=False)
    plt.tight_layout()
    plt.show()
    return sim.time