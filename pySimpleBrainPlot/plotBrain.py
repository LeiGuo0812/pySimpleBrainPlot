from __future__ import annotations

import base64
import io
import os
import pickle
import re
import tempfile
import webbrowser
from functools import lru_cache
from importlib import resources
from pathlib import Path

import matplotlib
import matplotlib.colors as mcolors
import matplotlib.image as mimage
import numpy as np
import numpy.typing as npt
from matplotlib.colors import Colormap

PathLike = str | os.PathLike[str]

SUPPORTED_ATLASES = (
    "aparc",
    "aparc_aseg",
    "lausanne120",
    "lausanne120_aseg",
    "lausanne250",
    "wbb47",
)

_ID_ATTRIBUTE = re.compile(r'\bid="([^"]+)"')
_FILL_ATTRIBUTE = re.compile(r'fill="[^"]*"')
_REGION_ID_ALIASES = {
    # Historical typo in lausanne250_template.svg.
    "ctx-lh-postcentral_6": ("ctx-lh-postcentral_6X_",),
}

__all__ = [
    "SUPPORTED_ATLASES",
    "get_region_descriptions",
    "plotBrain",
    "plot_brain",
]


@lru_cache(maxsize=1)
def _region_descriptions() -> dict[str, tuple[str, ...]]:
    """Load and normalize the packaged atlas metadata once."""

    description_file = resources.files("pySimpleBrainPlot").joinpath(
        "regionDescriptions.pkl"
    )
    with description_file.open("rb") as file:
        raw_descriptions = pickle.load(file)

    descriptions = {
        name: tuple(str(region) for region in regions)
        for name, regions in raw_descriptions.items()
    }
    descriptions["aparc"] = descriptions["aparc_aseg"][14:]
    descriptions["lausanne120"] = descriptions["lausanne120_aseg"][14:]

    missing = set(SUPPORTED_ATLASES).difference(descriptions)
    if missing:
        raise RuntimeError(
            "Packaged region metadata is missing atlas definitions: "
            + ", ".join(sorted(missing))
        )

    return descriptions


def get_region_descriptions(
    atlas: str | None = None,
) -> list[str] | dict[str, list[str]]:
    """Return region names in the exact order expected by :func:`plot_brain`.

    Args:
        atlas: One of :data:`SUPPORTED_ATLASES`. If omitted, return all
            supported atlases.
    """

    descriptions = _region_descriptions()
    if atlas is None:
        return {name: list(descriptions[name]) for name in SUPPORTED_ATLASES}

    if atlas not in SUPPORTED_ATLASES:
        valid = ", ".join(SUPPORTED_ATLASES)
        raise ValueError(f"Unknown atlas {atlas!r}. Choose one of: {valid}.")

    return list(descriptions[atlas])


def _validate_values(
    atlas: str,
    values: npt.ArrayLike,
    vmin: float | None,
    vmax: float | None,
) -> tuple[np.ndarray, float, float, bool]:
    """Validate values and return a private float copy and color limits."""

    try:
        values_array = np.asarray(values, dtype=float)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "values must be a one-dimensional numeric sequence."
        ) from error

    if values_array.ndim != 1:
        raise ValueError(
            f"values must be one-dimensional; received shape {values_array.shape}."
        )
    if values_array.size == 0:
        raise ValueError("values must not be empty.")

    expected = len(_region_descriptions()[atlas])
    if values_array.size != expected:
        raise ValueError(
            f"Atlas {atlas!r} expects {expected} values; received {values_array.size}."
        )

    invalid_indices = np.flatnonzero(~np.isfinite(values_array))
    if invalid_indices.size:
        preview = ", ".join(str(index) for index in invalid_indices[:5])
        suffix = "..." if invalid_indices.size > 5 else ""
        raise ValueError(
            "values must contain only finite numbers; "
            f"invalid indices: {preview}{suffix}."
        )

    data_min = float(values_array.min())
    data_max = float(values_array.max())
    inferred_constant_range = vmin is None and vmax is None and data_min == data_max

    if vmin is None:
        vmin_value = data_min
    else:
        try:
            vmin_value = float(vmin)
        except (TypeError, ValueError) as error:
            raise ValueError("vmin must be a finite number or None.") from error

    if vmax is None:
        vmax_value = data_max
    else:
        try:
            vmax_value = float(vmax)
        except (TypeError, ValueError) as error:
            raise ValueError("vmax must be a finite number or None.") from error

    if not np.isfinite(vmin_value) or not np.isfinite(vmax_value):
        raise ValueError("vmin and vmax must be finite.")
    if vmin_value > vmax_value:
        raise ValueError(
            f"vmin must be smaller than vmax; received {vmin_value} > {vmax_value}."
        )
    if vmin_value == vmax_value and not inferred_constant_range:
        raise ValueError(
            "vmin and vmax must differ unless both are inferred from constant data."
        )

    return values_array.copy(), vmin_value, vmax_value, inferred_constant_range


def _build_colormap(
    colormap: str | Colormap,
    cmap_range: tuple[float, float],
) -> Colormap:
    """Return a truncated Matplotlib colormap."""

    if len(cmap_range) != 2:
        raise ValueError("cmap_range must contain exactly two values.")

    try:
        start, stop = (float(value) for value in cmap_range)
    except (TypeError, ValueError) as error:
        raise ValueError("cmap_range values must be numeric.") from error

    if not (0.0 <= start < stop <= 1.0):
        raise ValueError(
            f"cmap_range must satisfy 0 <= start < stop <= 1; received {cmap_range!r}."
        )

    try:
        original = matplotlib.colormaps.get_cmap(colormap)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Unknown Matplotlib colormap {colormap!r}.") from error

    sampled_colors = original(np.linspace(start, stop, max(original.N, 256)))
    return mcolors.LinearSegmentedColormap.from_list(
        f"trunc({original.name},{start:.2f},{stop:.2f})",
        sampled_colors,
    )


def _colorbar_data_uri(colormap: Colormap) -> str:
    """Render the colorbar to an embedded PNG data URI."""

    gradient = np.linspace(1.0, 0.0, 256)[:, np.newaxis]
    gradient = np.repeat(gradient, 2, axis=1)
    output = io.BytesIO()
    mimage.imsave(
        output,
        gradient,
        cmap=colormap,
        vmin=0.0,
        vmax=1.0,
        format="png",
    )
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _element_matches_region(element_id: str, region: str) -> bool:
    """Match a template element ID to a complete region ID."""

    if any(
        element_id.startswith(alias) for alias in _REGION_ID_ALIASES.get(region, ())
    ):
        return True
    if region.endswith("_"):
        return element_id.startswith(region)
    return element_id == region or element_id.startswith(f"{region}_")


def _apply_region_colors(
    template: str,
    regions: list[str],
    colors: list[str],
) -> str:
    """Replace fill attributes for exact region IDs in an SVG template."""

    if len(regions) != len(colors):
        raise ValueError(
            f"regions and colors must have equal length; "
            f"received {len(regions)} and {len(colors)}."
        )

    matches = {region: 0 for region in regions}
    rendered_lines = []

    for line in template.splitlines(keepends=True):
        id_match = _ID_ATTRIBUTE.search(line)
        if id_match:
            element_id = id_match.group(1).strip()
            for region, color in zip(regions, colors):
                if not _element_matches_region(element_id, region):
                    continue
                if not _FILL_ATTRIBUTE.search(line):
                    raise RuntimeError(
                        f"SVG element {element_id!r} has no fill attribute."
                    )
                line = _FILL_ATTRIBUTE.sub(f'fill="{color}"', line, count=1)
                matches[region] += 1
                break
        rendered_lines.append(line)

    missing = [region for region, count in matches.items() if count == 0]
    if missing:
        preview = ", ".join(missing[:5])
        suffix = "..." if len(missing) > 5 else ""
        raise RuntimeError(
            f"SVG template does not contain elements for regions: {preview}{suffix}."
        )

    return "".join(rendered_lines)


def _render_svg(
    template: str,
    regions: list[str],
    colors: list[str],
    colorbar_uri: str,
    vmin: float,
    vmax: float,
    scaling: float,
) -> str:
    """Create the complete, self-contained SVG document."""

    rendered = _apply_region_colors(template, regions, colors)

    replacements = {
        "colorbarpath": colorbar_uri,
        "minvalue": f"{vmin:.4g}",
        "maxvalue": f"{vmax:.4g}",
        'height="1756mm"': f'height="{scaling * 1756:g}mm"',
        'width="4224.5mm"': f'width="{scaling * 4224.5:g}mm"',
    }
    for marker, replacement in replacements.items():
        if marker not in rendered:
            raise RuntimeError(f"SVG template is missing marker {marker!r}.")
        rendered = rendered.replace(marker, replacement)

    return rendered


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text beside its final destination."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_file.write(content)
            temporary_path = Path(temporary_file.name)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def write_brain_svg(
    inname: PathLike,
    outname: PathLike,
    id_list: list[str],
    coloring: list[str],
) -> None:
    """Compatibility wrapper that colors region IDs in an SVG file."""

    template = Path(inname).read_text(encoding="utf-8")
    rendered = _apply_region_colors(
        template,
        [str(region) for region in id_list],
        [str(color) for color in coloring],
    )
    _atomic_write_text(Path(outname), rendered)


def plot_brain(
    atlas: str,
    values: npt.ArrayLike,
    vmin: float | None = None,
    vmax: float | None = None,
    save_path: PathLike = "./",
    save_file: str = "figure",
    cm: str | Colormap = "RdYlGn",
    scaling: float = 0.1,
    viewer: bool = False,
    cmap_range: tuple[float, float] = (0.15, 0.85),
) -> Path:
    """Create a self-contained line-art SVG brain plot.

    Values must follow the order returned by
    :func:`get_region_descriptions`. Inputs are never modified.

    Args:
        atlas: Atlas name from :data:`SUPPORTED_ATLASES`.
        values: One finite numeric value per atlas region.
        vmin: Lower color limit. Defaults to the data minimum.
        vmax: Upper color limit. Defaults to the data maximum.
        save_path: Output directory. Missing directories are created.
        save_file: Output filename prefix.
        cm: Matplotlib colormap name or object.
        scaling: Positive scale factor applied to SVG dimensions.
        viewer: Open the generated SVG in the default browser.
        cmap_range: Portion of the source colormap to use.

    Returns:
        Path to the generated SVG.
    """

    if atlas not in SUPPORTED_ATLASES:
        valid = ", ".join(SUPPORTED_ATLASES)
        raise ValueError(f"Unknown atlas {atlas!r}. Choose one of: {valid}.")

    try:
        scaling_value = float(scaling)
    except (TypeError, ValueError) as error:
        raise ValueError("scaling must be a positive finite number.") from error
    if not np.isfinite(scaling_value) or scaling_value <= 0:
        raise ValueError("scaling must be a positive finite number.")

    values_array, vmin_value, vmax_value, constant_range = _validate_values(
        atlas, values, vmin, vmax
    )
    clipped_values = np.clip(values_array, vmin_value, vmax_value)

    if constant_range:
        normalized_values = np.full(values_array.shape, 0.5, dtype=float)
    else:
        normalizer = mcolors.Normalize(
            vmin=vmin_value,
            vmax=vmax_value,
            clip=True,
        )
        normalized_values = normalizer(clipped_values)

    colormap = _build_colormap(cm, cmap_range)
    colors = [
        mcolors.to_hex(color, keep_alpha=False) for color in colormap(normalized_values)
    ]

    atlas_regions = list(_region_descriptions()[atlas])
    template_resource = resources.files("pySimpleBrainPlot").joinpath(
        "atlases", f"{atlas}_template.svg"
    )
    if not template_resource.is_file():
        raise RuntimeError(f"Packaged SVG template for atlas {atlas!r} is missing.")
    template = template_resource.read_text(encoding="utf-8")

    rendered = _render_svg(
        template=template,
        regions=atlas_regions,
        colors=colors,
        colorbar_uri=_colorbar_data_uri(colormap),
        vmin=vmin_value,
        vmax=vmax_value,
        scaling=scaling_value,
    )

    output_path = Path(save_path).expanduser() / f"{save_file}_{atlas}.svg"
    _atomic_write_text(output_path, rendered)

    if viewer:
        webbrowser.open_new_tab(output_path.resolve().as_uri())

    return output_path


# Backwards-compatible public name retained for existing users.
plotBrain = plot_brain
