#!/usr/bin/env python3
"""Compara e plota histogramas do cyclictest (baseline vs. stress) em escala log."""

import argparse
from pathlib import Path
import sys
import matplotlib.pyplot as plt


def parse_cyclictest_hist(filepath: Path) -> dict:
    """Lê um arquivo de histograma do cyclictest e extrai bins e estatísticas."""
    if not filepath.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {filepath}")

    latencies = []
    counts = []
    stats = {
        "total": None,
        "min": None,
        "avg": None,
        "max": None,
        "overflows": 0,
    }

    with filepath.open("r", encoding="utf-8", errors="ignore") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue

            if line.startswith("#"):
                if line.startswith("# Total:"):
                    vals = [int(v) for v in line.split(":", 1)[1].split() if v.isdigit()]
                    if vals:
                        stats["total"] = sum(vals)
                elif line.startswith("# Min Latencies:"):
                    vals = [int(v) for v in line.split(":", 1)[1].split() if v.isdigit()]
                    if vals:
                        stats["min"] = min(vals)
                elif line.startswith("# Avg Latencies:"):
                    vals = [int(v) for v in line.split(":", 1)[1].split() if v.isdigit()]
                    if vals:
                        stats["avg"] = sum(vals) / len(vals)
                elif line.startswith("# Max Latencies:"):
                    vals = [int(v) for v in line.split(":", 1)[1].split() if v.isdigit()]
                    if vals:
                        stats["max"] = max(vals)
                elif line.startswith("# Histogram Overflows:"):
                    vals = [int(v) for v in line.split(":", 1)[1].split() if v.isdigit()]
                    if vals:
                        stats["overflows"] = sum(vals)
                continue

            parts = line.split()
            if len(parts) >= 2 and all(p.isdigit() for p in parts):
                latencies.append(int(parts[0]))
                counts.append(sum(int(v) for v in parts[1:]))

    if not latencies:
        raise ValueError(f"Nenhum dado de histograma encontrado em {filepath}")

    # Recalcula estatísticas caso o arquivo não contenha rodapé completo
    if stats["total"] is None:
        stats["total"] = sum(counts)
    nonzero_lats = [lat for lat, cnt in zip(latencies, counts) if cnt > 0]
    if nonzero_lats:
        if stats["min"] is None:
            stats["min"] = min(nonzero_lats)
        if stats["max"] is None:
            stats["max"] = max(nonzero_lats)
        if stats["avg"] is None and stats["total"] > 0:
            stats["avg"] = sum(l * c for l, c in zip(latencies, counts)) / stats["total"]

    return {"latencies": latencies, "counts": counts, "stats": stats}


def format_stats_block(name: str, stats: dict) -> str:
    avg_str = f"{stats['avg']:.1f}" if stats["avg"] is not None else "-"
    return (
        f"{name}\n"
        f"  Min: {stats['min']} µs | Avg: {avg_str} µs | Max: {stats['max']} µs\n"
        f"  Amostras: {stats['total']:,} | Overflows: {stats['overflows']}"
    )


def print_terminal_summary(base: dict, stress: dict) -> None:
    print("\n=== Resumo Comparativo (cyclictest) ===")
    print(f"{'Métrica':<14} {'Baseline':>14} {'Stress':>14}")
    print("-" * 44)
    for label, key, unit in [
        ("Min", "min", " µs"),
        ("Avg", "avg", " µs"),
        ("Max", "max", " µs"),
        ("Overflows", "overflows", ""),
        ("Amostras", "total", ""),
    ]:
        b_val = base["stats"][key]
        s_val = stress["stats"][key]
        if key == "avg":
            b_str = f"{b_val:.1f}{unit}" if b_val is not None else "-"
            s_str = f"{s_val:.1f}{unit}" if s_val is not None else "-"
        else:
            b_str = f"{b_val:,}{unit}" if b_val is not None else "-"
            s_str = f"{s_val:,}{unit}" if s_val is not None else "-"
        print(f"{label:<14} {b_str:>14} {s_str:>14}")
    print()


def plot_comparison(
    base: dict,
    stress: dict,
    output: Path,
    title: str,
    xmax: int | None = None,
    show: bool = True,
) -> None:
    fig, ax = plt.subplots(figsize=(12, 6), dpi=150)

    # Substitui zeros por 0.1 (abaixo do limite inferior 0.8) para evitar cortes na escala log
    floor = 0.1
    y_base = [c if c > 0 else floor for c in base["counts"]]
    y_stress = [c if c > 0 else floor for c in stress["counts"]]

    ax.step(
        base["latencies"],
        y_base,
        where="mid",
        color="#1f77b4",
        linewidth=1.6,
        label=f"Baseline (Max: {base['stats']['max']} µs)",
    )
    ax.fill_between(
        base["latencies"], y_base, floor, step="mid", color="#1f77b4", alpha=0.18
    )

    ax.step(
        stress["latencies"],
        y_stress,
        where="mid",
        color="#d62728",
        linewidth=1.6,
        label=f"Stress (Max: {stress['stats']['max']} µs)",
    )
    ax.fill_between(
        stress["latencies"], y_stress, floor, step="mid", color="#d62728", alpha=0.18
    )

    # Marcações verticais para latência máxima quando dentro da janela do histograma
    max_bin = max(base["latencies"][-1], stress["latencies"][-1])
    if base["stats"]["max"] is not None and base["stats"]["max"] <= max_bin:
        ax.axvline(base["stats"]["max"], color="#1f77b4", linestyle="--", alpha=0.6, linewidth=1.0)
    if stress["stats"]["max"] is not None and stress["stats"]["max"] <= max_bin:
        ax.axvline(stress["stats"]["max"], color="#d62728", linestyle="--", alpha=0.6, linewidth=1.0)

    ax.set_yscale("log")
    max_count = max(max(base["counts"]), max(stress["counts"]), 10)
    ax.set_ylim(bottom=0.8, top=max_count * 3)

    if xmax is not None:
        ax.set_xlim(0, xmax)
    else:
        nonzero = [
            lat
            for data in (base, stress)
            for lat, cnt in zip(data["latencies"], data["counts"])
            if cnt > 0
        ]
        has_overflow = (base["stats"]["overflows"] > 0) or (stress["stats"]["overflows"] > 0)
        auto_xmax = max_bin if has_overflow else min(max_bin, max(nonzero) + 15)
        ax.set_xlim(0, max(auto_xmax, 20))

    ax.set_title(title, fontsize=13, fontweight="bold", pad=12)
    ax.set_xlabel("Latência (µs)", fontsize=11)
    ax.set_ylabel("Número de amostras (escala logarítmica)", fontsize=11)
    ax.grid(True, which="major", linestyle="--", alpha=0.5)
    ax.grid(True, which="minor", linestyle=":", alpha=0.3)
    ax.legend(loc="upper right", frameon=True, fontsize=10)

    info_text = (
        f"{format_stats_block('Baseline', base['stats'])}\n\n"
        f"{format_stats_block('Stress', stress['stats'])}"
    )
    ax.text(
        0.985,
        0.78,
        info_text,
        transform=ax.transAxes,
        fontsize=8.5,
        family="monospace",
        verticalalignment="top",
        horizontalalignment="right",
        bbox={"boxstyle": "round,pad=0.5", "facecolor": "white", "alpha": 0.9, "edgecolor": "#cccccc"},
    )

    plt.tight_layout()
    fig.savefig(output, dpi=150)
    print(f"Gráfico salvo em: {output.resolve()}")

    if show:
        plt.show()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Plota histograma comparativo (baseline vs. stress) do cyclictest."
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=Path("baseline_hist.txt"),
        help="Arquivo de histograma em repouso (padrão: baseline_hist.txt)",
    )
    parser.add_argument(
        "--stress",
        type=Path,
        default=Path("stress_hist.txt"),
        help="Arquivo de histograma sob carga (padrão: stress_hist.txt)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("comparativo_latencia_rt.png"),
        help="Arquivo PNG de saída (padrão: comparativo_latencia_rt.png)",
    )
    parser.add_argument(
        "--title",
        type=str,
        default="Colibri iMX6DL (PREEMPT_RT) — Histograma de Latência (cyclictest)",
        help="Título do gráfico",
    )
    parser.add_argument(
        "--xmax",
        type=int,
        default=None,
        help="Limite máximo manual do eixo X em µs (padrão: automático)",
    )
    parser.add_argument(
        "--no-show",
        action="store_true",
        help="Apenas salva o PNG sem abrir a janela gráfica",
    )
    args = parser.parse_args()

    try:
        base_data = parse_cyclictest_hist(args.baseline)
        stress_data = parse_cyclictest_hist(args.stress)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print_terminal_summary(base_data, stress_data)
    plot_comparison(
        base=base_data,
        stress=stress_data,
        output=args.output,
        title=args.title,
        xmax=args.xmax,
        show=not args.no_show,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
