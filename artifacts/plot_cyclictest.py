#!/usr/bin/env python3
"""Compara e plota três histogramas do cyclictest (baseline, stress e stress+eth0) em escala log."""

from __future__ import annotations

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
    total_str = f"{stats['total']:,}" if stats["total"] is not None else "-"
    return (
        f"{name}\n"
        f"  Min: {stats['min']} µs | Avg: {avg_str} µs | Max: {stats['max']} µs\n"
        f"  Amostras: {total_str} | Overflows: {stats['overflows']}"
    )


def print_terminal_summary(series: list[dict]) -> None:
    col_w = 15
    header = f"{'Métrica':<12}" + "".join(f"{s['name']:>{col_w}}" for s in series)
    print("\n=== Resumo Comparativo (cyclictest) ===")
    print(header)
    print("-" * len(header))

    rows = [
        ("Min", "min", " µs"),
        ("Avg", "avg", " µs"),
        ("Max", "max", " µs"),
        ("Overflows", "overflows", ""),
        ("Amostras", "total", ""),
    ]
    for label, key, unit in rows:
        line = f"{label:<12}"
        for s in series:
            val = s["data"]["stats"][key]
            if val is None:
                val_str = "-"
            elif key == "avg":
                val_str = f"{val:.1f}{unit}"
            else:
                val_str = f"{val:,}{unit}"
            line += f"{val_str:>{col_w}}"
        print(line)
    print()


def plot_comparison(
    series: list[dict],
    output: Path,
    title: str,
    xmax: int | None = None,
    show: bool = True,
) -> None:
    fig, ax = plt.subplots(figsize=(13, 6.5), dpi=150)

    # Substitui zeros por 0.1 (abaixo do limite inferior 0.8) para evitar cortes na escala log
    floor = 0.1
    max_bin = max(s["data"]["latencies"][-1] for s in series)

    for s in series:
        data = s["data"]
        color = s["color"]
        y_vals = [c if c > 0 else floor for c in data["counts"]]

        ax.step(
            data["latencies"],
            y_vals,
            where="mid",
            color=color,
            linewidth=1.6,
            label=f"{s['name']} (Max: {data['stats']['max']} µs)",
        )
        ax.fill_between(
            data["latencies"], y_vals, floor, step="mid", color=color, alpha=0.14
        )

        max_lat = data["stats"]["max"]
        if max_lat is not None and max_lat <= max_bin:
            ax.axvline(max_lat, color=color, linestyle="--", alpha=0.55, linewidth=1.0)

    ax.set_yscale("log")
    max_count = max(max(s["data"]["counts"]) for s in series)
    ax.set_ylim(bottom=0.8, top=max(max_count, 10) * 3)

    if xmax is not None:
        ax.set_xlim(0, xmax)
    else:
        nonzero = [
            lat
            for s in series
            for lat, cnt in zip(s["data"]["latencies"], s["data"]["counts"])
            if cnt > 0
        ]
        has_overflow = any(s["data"]["stats"]["overflows"] > 0 for s in series)
        auto_xmax = max_bin if has_overflow else min(max_bin, max(nonzero) + 15)
        ax.set_xlim(0, max(auto_xmax, 20))

    ax.set_title(title, fontsize=13, fontweight="bold", pad=12)
    ax.set_xlabel("Latência (µs)", fontsize=11)
    ax.set_ylabel("Número de amostras (escala logarítmica)", fontsize=11)
    ax.grid(True, which="major", linestyle="--", alpha=0.5)
    ax.grid(True, which="minor", linestyle=":", alpha=0.3)
    ax.legend(loc="upper right", frameon=True, fontsize=10)

    info_text = "\n\n".join(
        format_stats_block(s["name"], s["data"]["stats"]) for s in series
    )
    ax.text(
        0.985,
        0.74,
        info_text,
        transform=ax.transAxes,
        fontsize=8.2,
        family="monospace",
        verticalalignment="top",
        horizontalalignment="right",
        bbox={
            "boxstyle": "round,pad=0.5",
            "facecolor": "white",
            "alpha": 0.9,
            "edgecolor": "#cccccc",
        },
    )

    plt.tight_layout()
    fig.savefig(output, dpi=150)
    print(f"Gráfico salvo em: {output.resolve()}")

    if show:
        plt.show()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Plota histograma comparativo (baseline, stress e stress+eth0) do cyclictest."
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
        help="Arquivo de histograma sob carga de CPU/memória (padrão: stress_hist.txt)",
    )
    parser.add_argument(
        "--stress-eth0",
        type=Path,
        default=Path("stress_eth0_hist.txt"),
        help="Arquivo de histograma sob carga + rede eth0 (padrão: stress_eth0_hist.txt)",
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

    inputs = [
        ("Baseline", "#1f77b4", args.baseline),
        ("Stress", "#ff7f0e", args.stress),
        ("Stress + eth0", "#d62728", args.stress_eth0),
    ]

    series = []
    try:
        for name, color, path in inputs:
            series.append(
                {"name": name, "color": color, "data": parse_cyclictest_hist(path)}
            )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print_terminal_summary(series)
    plot_comparison(
        series=series,
        output=args.output,
        title=args.title,
        xmax=args.xmax,
        show=not args.no_show,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
