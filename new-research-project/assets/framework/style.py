"""Publication-ready matplotlib style, shared by every plot in this folder.

`apply_style()` sets the project's figure convention (serif + LaTeX, 5x4, the
sizes/weights below); `new_axes`, `color_cycle`, `finalize`, and `save_fig` are
the small helpers the plotting scripts build on so the look stays identical
across figures. Output is 600-dpi, tightly cropped, transparent PDF.

usetex defaults to on when a LaTeX install is found (as here), falling back to
matplotlib's Computer-Modern mathtext otherwise, so scripts still run on a box
without LaTeX (e.g. a bare compute node) instead of crashing.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # file-generating scripts; no interactive display needed

import matplotlib as mpl  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

FIGSIZE = (5, 4)


def _latex_available() -> bool:
    return shutil.which("latex") is not None


def apply_style(usetex: bool | None = None) -> bool:
    """Set the shared rcParams. Returns whether LaTeX text rendering is on."""
    if usetex is None:
        usetex = _latex_available()
    mpl.rcParams.update({
        "figure.figsize": FIGSIZE,
        "axes.linewidth": 1.5,
        "axes.labelsize": 16,
        "axes.titlesize": 17,
        "xtick.labelsize": 13,
        "ytick.labelsize": 13,
        "legend.fontsize": 11,
        "lines.linewidth": 2,
        "lines.markersize": 7,
        "font.family": "serif",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    })
    plt.rc("text", usetex=usetex)
    plt.rc("font", family="serif")
    plt.rcParams["mathtext.fontset"] = "cm"
    return usetex


def new_axes(figsize=FIGSIZE):
    """A single (fig, ax) at the standard size."""
    return plt.subplots(figsize=figsize)


def color_cycle() -> list[str]:
    """The active colour cycle, for indexing one colour per series."""
    return plt.rcParams["axes.prop_cycle"].by_key()["color"]


def finalize(ax, *, legend: bool = True, **legend_kw) -> None:
    """Show the top/right spines and draw a frameless legend (house style)."""
    ax.spines["top"].set_visible(True)
    ax.spines["right"].set_visible(True)
    if legend:
        kw = {"frameon": False, "loc": "best", "handlelength": 2}
        kw.update(legend_kw)
        ax.legend(**kw)


# Code/analysis/style.py -> the project root is two levels up.
_CREATOR = f"{Path(__file__).resolve().parents[2].name} / Code/analysis"


def _pdf_metadata(description: str | None, provenance: dict | None) -> dict:
    """Standard PDF info-dict keys (Title/Subject/Keywords/Creator)."""
    meta = {"Creator": _CREATOR}
    if description:
        meta["Title"] = description
        meta["Subject"] = description
    if provenance:
        meta["Keywords"] = "; ".join(f"{k}={v}" for k, v in provenance.items())
    return meta


def _write_caption(path: Path, description: str | None, provenance: dict | None) -> None:
    """Human-readable sidecar next to the figure: description + provenance."""
    lines = [description or "", ""]
    if provenance:
        width = max(len(k) for k in provenance)
        for k, v in provenance.items():
            if isinstance(v, (list, tuple)):
                v = ", ".join(str(x) for x in v)
            lines.append(f"{k.ljust(width)} : {v}")
    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def save_fig(fig, path, *, description: str | None = None, provenance: dict | None = None,
             png: bool = True) -> Path:
    """Write `fig` to `path` as a 600-dpi, tightly-cropped, transparent PDF.

    `description` (one line) and `provenance` (an ordered dict — see
    `analysis.io.figure_provenance`) are embedded as PDF metadata
    (Title/Subject/Keywords) and written to a sidecar `<name>.txt` caption, so
    each figure records what it shows and where its data came from.

    A PNG alongside the PDF is written by default (`png=True`); pass
    `png=False` to skip it (the callers below wire this to `--no-png`).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    meta = _pdf_metadata(description, provenance)
    fig.savefig(path, dpi=600, bbox_inches="tight", transparent=True, metadata=meta)
    if png:
        fig.savefig(path.with_suffix(".png"), dpi=600, bbox_inches="tight", metadata=meta)
    _write_caption(path.with_suffix(".txt"), description, provenance)
    plt.close(fig)
    return path
