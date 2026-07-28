"""Simple line-art brain plots."""

from importlib.metadata import PackageNotFoundError, version

from .plotBrain import (
    SUPPORTED_ATLASES,
    get_region_descriptions,
    plot_brain,
    plotBrain,
)

try:
    __version__ = version("pySimpleBrainPlot")
except PackageNotFoundError:
    __version__ = "0+unknown"

__all__ = [
    "SUPPORTED_ATLASES",
    "__version__",
    "get_region_descriptions",
    "plotBrain",
    "plot_brain",
]
