import csv
import statistics
import sys
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.axes import Axes

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
TARGET_STREAM_HZ = 120.0
FRAME_BUDGET_MS = 1000.0 / TARGET_STREAM_HZ  # 8.33 ms at 120 Hz

def run_latency_plotter() -> None:
    """Orchestrates loading the latency CSV, calculating metrics, and rendering the report chart."""
    csv_path = _resolve_log_path(sys.argv, LOGS_DIR)
    samples, latencies_ms = _load_latency_data(csv_path)
    metrics = _compute_metrics(latencies_ms)
    output_path = _render_and_save_plot(samples, latencies_ms, metrics, csv_path)
    print(f"Latency report saved to: {output_path}")
    
def _resolve_log_path(cli_args: list[str], logs_dir: Path) -> Path:
    """Returns the CSV path from CLI arguments or selects the latest log file."""
    if len(cli_args) > 1:
        return Path(cli_args[1])

    log_files = sorted(logs_dir.glob("latency_log_*.csv"))
    if not log_files:
        raise FileNotFoundError(f"No latency log files found in {logs_dir}")
    return log_files[-1]

def _load_latency_data(csv_path: Path) -> tuple[list[int], list[float]]:
    """Reads sample indices and latency values (ms) from a CSV file."""
    samples: list[int] = []
    latencies_ms: list[float] = []

    with open(csv_path, mode="r", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        for row in reader:
            samples.append(int(row["sample"]))
            latencies_ms.append(float(row["latency_ms"]))

    if not latencies_ms:
        raise ValueError(f"Latency log is empty: {csv_path}")
    return samples, latencies_ms

def _compute_metrics(latencies_ms: list[float]) -> dict[str, float]:
    """Computes summary statistics and real-time budget usage metrics."""
    mean_val = statistics.mean(latencies_ms)
    median_val = statistics.median(latencies_ms)
    max_val = max(latencies_ms)

    if len(latencies_ms) >= 2:
        quantiles = statistics.quantiles(latencies_ms, n=100)
        p95_val = quantiles[94]
        p99_val = quantiles[98]
    else:
        p95_val = max_val
        p99_val = max_val

    p99_budget_pct = (p99_val / FRAME_BUDGET_MS) * 100.0

    return {
        "count": float(len(latencies_ms)),
        "mean": mean_val,
        "median": median_val,
        "p95": p95_val,
        "p99": p99_val,
        "max": max_val,
        "p99_budget_pct": p99_budget_pct,
    }
    
def _build_summary_text(metrics: dict[str, float]) -> str:
    """Formats summary metrics into a text block for chart annotation."""
    return (
        f"Samples: {int(metrics['count'])}\n"
        f"Mean:    {metrics['mean']:.4f} ms\n"
        f"Median:  {metrics['median']:.4f} ms\n"
        f"P95:     {metrics['p95']:.4f} ms\n"
        f"P99:     {metrics['p99']:.4f} ms\n"
        f"Max:     {metrics['max']:.4f} ms\n"
        f"120 Hz budget ({FRAME_BUDGET_MS:.2f} ms):\n"
        f"  P99 uses {metrics['p99_budget_pct']:.2f}%"
    )
    
def _render_and_save_plot(
    samples: list[int],
    latencies_ms: list[float],
    metrics: dict[str, float],
    csv_path: Path,
) -> Path:
    """Creates a two-panel latency plot, saves it as PNG, and displays it."""
    fig, (ax_time, ax_hist) = plt.subplots(1, 2, figsize=(13, 5))
    fig.suptitle(
        f"Middleware Processing Latency — {csv_path.name}",
        fontsize=13,
        fontweight="bold",
    )

    _plot_time_series(ax_time, samples, latencies_ms, metrics)
    _plot_histogram(ax_hist, latencies_ms, metrics)
    _add_summary_box(ax_hist, metrics)

    plt.tight_layout()
    output_path = csv_path.with_suffix(".png")
    plt.savefig(output_path, dpi=150)
    plt.show()
    return output_path

def _plot_time_series(
    ax: Axes,
    samples: list[int],
    latencies_ms: list[float],
    metrics: dict[str, float],
) -> None:
    """Plots sample-by-sample latency values with mean and P99 reference lines."""
    ax.plot(samples, latencies_ms, linewidth=0.8, alpha=0.8, label="Sample latency")
    ax.axhline(
        metrics["mean"],
        color="orange",
        linestyle="--",
        linewidth=1.2,
        label=f"Mean ({metrics['mean']:.3f} ms)",
    )
    ax.axhline(
        metrics["p99"],
        color="red",
        linestyle=":",
        linewidth=1.2,
        label=f"P99 ({metrics['p99']:.3f} ms)",
    )
    ax.set_title("Latency Over Time")
    ax.set_xlabel("Sample Index")
    ax.set_ylabel("Latency (ms)")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right")
    
def _plot_histogram(
    ax: Axes,
    latencies_ms: list[float],
    metrics: dict[str, float],
) -> None:
    """Plots the latency distribution histogram clipped at 1.5x P99 for readability."""
    upper_clip = max(metrics["p99"] * 1.5, metrics["mean"] * 2.0)
    filtered_values = [val for val in latencies_ms if val <= upper_clip]

    ax.hist(filtered_values, bins=40, color="#3b82f6", edgecolor="white", alpha=0.85)
    ax.axvline(
        metrics["median"],
        color="green",
        linestyle="--",
        linewidth=1.2,
        label=f"Median ({metrics['median']:.3f} ms)",
    )
    ax.axvline(
        metrics["p99"],
        color="red",
        linestyle=":",
        linewidth=1.2,
        label=f"P99 ({metrics['p99']:.3f} ms)",
    )
    ax.set_title("Latency Distribution (up to 1.5× P99)")
    ax.set_xlabel("Latency (ms)")
    ax.set_ylabel("Frequency")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper right")
    
def _add_summary_box(ax: Axes, metrics: dict[str, float]) -> None:
    """Adds a formatted summary statistics box to the given axes."""
    summary_text = _build_summary_text(metrics)
    ax.text(
        0.97,
        0.65,
        summary_text,
        transform=ax.transAxes,
        fontsize=9,
        fontfamily="monospace",
        verticalalignment="top",
        horizontalalignment="right",
        bbox={"boxstyle": "round", "facecolor": "#f5f5f5", "edgecolor": "#cccccc"},
    )
    
if __name__ == "__main__":
    run_latency_plotter()