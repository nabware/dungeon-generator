"""Build a clean figure-only package. Does not touch report DOCX/PDF/HTML/MD."""
from __future__ import annotations

import importlib.util
import math
import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[3]
REFRESH = Path(__file__).resolve().parent
EXAMPLES = ROOT / "report" / "figures" / "examples"
PACK = ROOT / "report" / "figures" / "figure_only_pack"
PREV = PACK / "preview"
PRINT_W = 6.5
MAX_ART_IN = 7.2

spec = importlib.util.spec_from_file_location("rb", REFRESH / "build_figure_refresh.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def inches(path: Path) -> float:
    im = Image.open(path)
    return im.height / im.width * PRINT_W


def save_plot(fig, stem: Path) -> None:
    for ext, kwargs in ((".svg", {}), (".pdf", {}), (".png", {"dpi": 300})):
        fig.savefig(stem.with_suffix(ext), bbox_inches="tight", facecolor="white", **kwargs)
    plt.close(fig)


def wrap_raster_as_vector(png: Path, stem: Path) -> None:
    """Embed a PNG into PDF/SVG wrappers for Word/print (pixel maps, detail crops)."""
    im = Image.open(png).convert("RGB")
    w_in = PRINT_W
    h_in = min(im.height / im.width * w_in, MAX_ART_IN)
    if h_in < im.height / im.width * w_in:
        # letterbox width if we had to cap height — prefer full width under cap
        w_in = h_in * im.width / im.height
    fig, ax = plt.subplots(figsize=(w_in, h_in))
    ax.imshow(im)
    ax.axis("off")
    fig.savefig(stem.with_suffix(".pdf"), bbox_inches="tight", facecolor="white", pad_inches=0.02)
    fig.savefig(stem.with_suffix(".svg"), bbox_inches="tight", facecolor="white", pad_inches=0.02)
    plt.close(fig)
    # high-res PNG copy (nearest for pixel art)
    out = stem.with_suffix(".png")
    if png.resolve() != out.resolve():
        shutil.copy2(png, out)


def compact_fig13(rows) -> None:
    """Shorter mission-linearity figure: hist row + ECDF row × 4 conditions."""
    edges = m.shared_edges(np.array([r["mission_linearity"] for r in rows]), 0.05)
    fig = plt.figure(figsize=(PRINT_W, 5.6))
    gs = fig.add_gridspec(2, 4, hspace=0.45, wspace=0.28, left=0.08, right=0.98, top=0.90, bottom=0.10)
    for col, condition in enumerate(list(m.CONDITIONS)):
        top = fig.add_subplot(gs[0, col])
        bottom = fig.add_subplot(gs[1, col], sharex=top)
        for generator in m.GENERATORS:
            sample = np.array([r["mission_linearity"] for r in m.cell(rows, generator, condition)])
            weights = np.full(len(sample), 1 / len(sample))
            top.hist(
                sample,
                bins=edges,
                weights=weights,
                histtype="step",
                linewidth=1.6,
                color=m.GEN_COLORS[generator],
                label=m.GEN_NAMES[generator],
            )
            top.hist(
                sample,
                bins=edges,
                weights=weights,
                histtype="stepfilled",
                alpha=0.12,
                color=m.GEN_COLORS[generator],
            )
            m.draw_ecdf(bottom, sample, m.GEN_COLORS[generator], m.GEN_NAMES[generator])
            m.mark_median(
                bottom,
                sample,
                generator,
                condition,
                m.GEN_COLORS[generator],
                0.035 if generator == "asp" else -0.035,
            )
        top.set_title(m.SHORT_COND[condition], fontsize=10, pad=6)
        bottom.set_xlabel("Mission linearity", fontsize=8)
        bottom.set_ylim(0, 1)
        if col == 0:
            top.set_ylabel("Share per bin", fontsize=9)
            bottom.set_ylabel("Cumulative share", fontsize=9)
        if col == 3:
            top.legend(frameon=False, loc="upper right", fontsize=8)
    out = PACK / "fig13_mission_linearity"
    save_plot(fig, out)
    print("fig13", round(inches(out.with_suffix(".png")), 2), "in")


def compact_fig15c() -> None:
    """Slightly shorter adjusted-summary panel; keep same data/calculations."""
    import solver_analysis as sa

    srows = sa.load()
    cells = sa.cells_of(srows)
    results = {c: sa.condition_results(cells, c) for c in m.CONDITIONS}
    markers = {
        "unadjusted": ("o", "white"),
        "node_count_strata": ("s", "#9a9a9a"),
        "composition_strata": ("D", "#222222"),
        "composition_regression": ("^", "#5e5e5e"),
    }
    offsets = dict(zip(sa.FIGURE_METHODS, (-0.27, -0.09, 0.09, 0.27)))
    fig = plt.figure(figsize=(PRINT_W, 5.4))
    gs = fig.add_gridspec(2, 1, hspace=0.40, left=0.14, right=0.97, top=0.94, bottom=0.18)
    panels = (
        (gs[0], "states", "ASP ÷ procedural geometric-mean states (1 = no difference)"),
        (
            gs[1],
            "shortest",
            "ASP − procedural shortest solution (transitions; 0 = no difference)",
        ),
    )
    for slot, measure, ylabel in panels:
        ax = fig.add_subplot(slot)
        for k, condition in enumerate(list(m.CONDITIONS)):
            for method in sa.FIGURE_METHODS:
                point, reps = results[condition]["adjusted"][(measure, method)]
                low, high = sa.interval(reps)
                point, low, high = (sa.as_ratio(measure, v) for v in (point, low, high))
                marker, face = markers[method]
                ax.errorbar(
                    [k + offsets[method]],
                    [point],
                    yerr=[[point - low], [high - point]],
                    fmt=marker,
                    markerfacecolor=face,
                    markeredgecolor="#222222",
                    color="#222222",
                    markersize=6 if method == "composition_strata" else 5,
                    capsize=2.5,
                    linewidth=1.1,
                    zorder=4,
                )
        ax.axhline(1.0 if measure == "states" else 0.0, color="#888888", linewidth=0.9, linestyle="--")
        if measure == "states":
            ax.set_yscale("log")
            ax.set_yticks([0.1, 0.2, 0.5, 1, 2])
            ax.set_yticklabels(["0.1", "0.2", "0.5", "1", "2"])
            ax.minorticks_off()
            ax.set_ylim(0.08, 2.2)
        ax.set_xticks(range(4))
        ax.set_xticklabels([m.SHORT_COND[c] for c in m.CONDITIONS], fontsize=10)
        ax.set_xlim(-0.55, 3.45)
        ax.set_ylabel(ylabel, fontsize=9)
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.6, zorder=0)
        ax.tick_params(axis="x", pad=6)
    method_handles = [
        plt.Line2D(
            [],
            [],
            marker=markers[mm][0],
            markerfacecolor=markers[mm][1],
            markeredgecolor="#222222",
            color="#222222",
            linestyle="none",
            markersize=6,
            label=sa.METHODS[mm],
        )
        for mm in sa.FIGURE_METHODS
    ]
    fig.legend(
        handles=method_handles,
        loc="lower center",
        ncol=2,
        frameon=False,
        bbox_to_anchor=(0.55, 0.01),
        fontsize=9,
    )
    out = PACK / "fig15c_adjusted_summaries"
    save_plot(fig, out)
    print("fig15c", round(inches(out.with_suffix(".png")), 2), "in")


def copy_triplet(stem: str) -> None:
    for ext in (".svg", ".pdf", ".png"):
        src = REFRESH / f"{stem}{ext}"
        if not src.exists():
            raise FileNotFoundError(src)
        shutil.copy2(src, PACK / f"{stem}{ext}")


def build_previews(stems: list[str]) -> None:
    PREV.mkdir(parents=True, exist_ok=True)
    thumbs = []
    notes = []
    for stem in stems:
        path = PACK / f"{stem}.png"
        im = Image.open(path).convert("RGB")
        hin = im.height / im.width * PRINT_W
        notes.append(f"{stem}.png: {im.width}x{im.height}px → {PRINT_W:.1f}x{hin:.2f} in at Word width")
        # print-size preview at 150 dpi
        tw = int(PRINT_W * 150)
        th = max(1, int(im.height * tw / im.width))
        use_nn = "chips_challenge" in stem or "map" in stem or "detail" in stem
        preview = im.resize(
            (tw, th),
            Image.Resampling.NEAREST if use_nn else Image.Resampling.LANCZOS,
        )
        preview.save(PREV / f"printsize_{stem}.png")
        # contact thumb
        thumb = im.copy()
        thumb.thumbnail((520, 360), Image.Resampling.NEAREST if use_nn else Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (540, 400), "white")
        canvas.paste(thumb, ((540 - thumb.width) // 2, 30))
        draw = ImageDraw.Draw(canvas)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 15)
        except OSError:
            font = ImageFont.load_default()
        draw.text((10, 6), f"{stem}.png  ({hin:.1f} in tall @ 6.5 in)", fill="#111111", font=font)
        thumbs.append(canvas)
    (PREV / "print_size_notes.txt").write_text("\n".join(notes) + "\n", encoding="utf-8")
    cols = 2
    rows = math.ceil(len(thumbs) / cols)
    sheet = Image.new("RGB", (cols * 540 + 20, rows * 400 + 20), "#F0F0F0")
    for i, thumb in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet.paste(thumb, (10 + c * 540, 10 + r * 400))
    sheet.save(PREV / "preview_sheet.png")


def write_mapping() -> None:
    text = """# Figure-only package — file to figure

| Figure | Files |
| ---: | --- |
| 1 | `fig01_pipeline.svg` / `.pdf` / `.png` |
| 2 | `fig02_chips_challenge_level1.svg` / `.pdf` / `.png` |
| 3 | `fig03_asp_natural_1.svg` / `.pdf` / `.png` |
| 4 | `fig04_asp_natural_1_map.svg` / `.pdf` / `.png` |
| 5 | `fig05_asp_natural_1_map_detail.svg` / `.pdf` / `.png` |
| 6 | `fig06_asp_long_spine_2.svg` / `.pdf` / `.png` |
| 7 | `fig07_asp_long_spine_2_map.svg` / `.pdf` / `.png` |
| 8 | `fig08_procedural_short_spine_3.svg` / `.pdf` / `.png` |
| 9 | `fig09_procedural_short_spine_3_map.svg` / `.pdf` / `.png` |
| 10 | `fig10_asp_optional_rooms_6.svg` / `.pdf` / `.png` |
| 11 | `fig11_asp_optional_rooms_6_map.svg` / `.pdf` / `.png` |
| 12a | `fig12a_mission_map_heatmap.svg` / `.pdf` / `.png` |
| 12b | `fig12b_mission_map_heatmap.svg` / `.pdf` / `.png` |
| 13 | `fig13_mission_linearity.svg` / `.pdf` / `.png` |
| 14a | `fig14a_generation_time_sequential.svg` / `.pdf` / `.png` |
| 14b | `fig14b_generation_time_six_worker.svg` / `.pdf` / `.png` |
| 15a | `fig15a_reachable_states.svg` / `.pdf` / `.png` |
| 15b | `fig15b_shortest_solution.svg` / `.pdf` / `.png` |
| 15c | `fig15c_adjusted_summaries.svg` / `.pdf` / `.png` |

Previews: `preview/preview_sheet.png`, `preview/printsize_*.png`, `preview/print_size_notes.txt`
"""
    (PACK / "FIGURE_MAPPING.md").write_text(text, encoding="utf-8")


def main() -> None:
    if PACK.exists():
        shutil.rmtree(PACK)
    PACK.mkdir(parents=True)
    PREV.mkdir(parents=True)

    # Generated refresh charts/graphs already in good shape
    for stem in (
        "fig01_pipeline",
        "fig02_chips_challenge_level1",
        "fig03_asp_natural_1",
        "fig06_asp_long_spine_2",
        "fig08_procedural_short_spine_3",
        "fig10_asp_optional_rooms_6",
        "fig12a_mission_map_heatmap",
        "fig12b_mission_map_heatmap",
        "fig14a_generation_time_sequential",
        "fig14b_generation_time_six_worker",
        "fig15a_reachable_states",
        "fig15b_shortest_solution",
    ):
        copy_triplet(stem)
        print("copied", stem, round(inches(PACK / f"{stem}.png"), 2), "in")

    rows = m.load_rows(m.GRAPHS_CSV)
    compact_fig13(rows)
    compact_fig15c()

    # Existing maps / detail (Fig 4,5,7,9,11) — PNG + vector wrappers
    map_specs = [
        ("fig04_asp_natural_1_map", EXAMPLES / "asp_natural_1_map.png"),
        ("fig05_asp_natural_1_map_detail", EXAMPLES / "asp_natural_1_map_detail.png"),
        ("fig07_asp_long_spine_2_map", EXAMPLES / "asp_long_spine_2_map.png"),
        ("fig09_procedural_short_spine_3_map", EXAMPLES / "procedural_short_spine_3_map.png"),
        ("fig11_asp_optional_rooms_6_map", EXAMPLES / "asp_optional_rooms_6_map.png"),
    ]
    for stem, src in map_specs:
        wrap_raster_as_vector(src, PACK / stem)
        print(stem, round(inches(PACK / f"{stem}.png"), 2), "in")

    stems = [
        "fig01_pipeline",
        "fig02_chips_challenge_level1",
        "fig03_asp_natural_1",
        "fig04_asp_natural_1_map",
        "fig05_asp_natural_1_map_detail",
        "fig06_asp_long_spine_2",
        "fig07_asp_long_spine_2_map",
        "fig08_procedural_short_spine_3",
        "fig09_procedural_short_spine_3_map",
        "fig10_asp_optional_rooms_6",
        "fig11_asp_optional_rooms_6_map",
        "fig12a_mission_map_heatmap",
        "fig12b_mission_map_heatmap",
        "fig13_mission_linearity",
        "fig14a_generation_time_sequential",
        "fig14b_generation_time_six_worker",
        "fig15a_reachable_states",
        "fig15b_shortest_solution",
        "fig15c_adjusted_summaries",
    ]
    # Fail if any print height is extreme
    for stem in stems:
        hin = inches(PACK / f"{stem}.png")
        if hin > MAX_ART_IN + 0.05:
            raise SystemExit(f"{stem} still too tall: {hin:.2f} in")
    build_previews(stems)
    write_mapping()

    # zip
    zip_path = ROOT / "report" / "figures" / "figure_only_pack.zip"
    if zip_path.exists():
        zip_path.unlink()
    shutil.make_archive(str(zip_path.with_suffix("")), "zip", PACK)
    print("pack", PACK)
    print("zip", zip_path, zip_path.stat().st_size)


if __name__ == "__main__":
    main()
