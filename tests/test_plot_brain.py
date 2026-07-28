import re
import unittest
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib
import matplotlib.colors as mcolors
import numpy as np

import pySimpleBrainPlot as sbp


def _region_fill(svg: str, region: str) -> str:
    id_pattern = re.compile(r'\bid="([^"]+)"')
    fill_pattern = re.compile(r'fill="([^"]+)"')
    for line in svg.splitlines():
        id_match = id_pattern.search(line)
        if not id_match:
            continue
        element_id = id_match.group(1).strip()
        if element_id == region or element_id.startswith(f"{region}_"):
            fill_match = fill_pattern.search(line)
            if fill_match:
                return fill_match.group(1)
    raise AssertionError(f"No colored SVG element found for region {region!r}.")


def _expected_color(value: float, vmin: float, vmax: float) -> str:
    original = matplotlib.colormaps.get_cmap("RdYlGn")
    sampled = original(np.linspace(0.15, 0.85, max(original.N, 256)))
    truncated = mcolors.LinearSegmentedColormap.from_list("expected", sampled)
    normalized = mcolors.Normalize(vmin=vmin, vmax=vmax, clip=True)(value)
    return mcolors.to_hex(truncated(normalized), keep_alpha=False)


class PlotBrainTests(unittest.TestCase):
    def test_region_description_counts(self) -> None:
        expected = {
            "aparc": 68,
            "aparc_aseg": 82,
            "lausanne120": 114,
            "lausanne120_aseg": 128,
            "lausanne250": 219,
            "wbb47": 39,
        }
        descriptions = sbp.get_region_descriptions()

        self.assertEqual(tuple(descriptions), sbp.SUPPORTED_ATLASES)
        self.assertEqual(
            {name: len(regions) for name, regions in descriptions.items()},
            expected,
        )
        self.assertTrue(
            all(
                isinstance(region, str)
                for regions in descriptions.values()
                for region in regions
            )
        )

    def test_all_atlases_render_as_self_contained_xml(self) -> None:
        with TemporaryDirectory() as raw_directory:
            output_directory = Path(raw_directory)
            for atlas in sbp.SUPPORTED_ATLASES:
                with self.subTest(atlas=atlas):
                    count = len(sbp.get_region_descriptions(atlas))
                    output = sbp.plot_brain(
                        atlas,
                        np.linspace(-1.0, 1.0, count),
                        save_path=output_directory,
                    )
                    svg = output.read_text(encoding="utf-8")

                    self.assertEqual(output, output_directory / f"figure_{atlas}.svg")
                    self.assertIn("data:image/png;base64,", svg)
                    self.assertNotIn("colorbarpath", svg)
                    self.assertFalse((output_directory / "figure_cb.png").exists())
                    ET.fromstring(svg)

    def test_lausanne250_keeps_its_first_fourteen_regions(self) -> None:
        regions = sbp.get_region_descriptions("lausanne250")
        with TemporaryDirectory() as raw_directory:
            output = sbp.plot_brain(
                "lausanne250",
                np.linspace(0.0, 1.0, len(regions)),
                save_path=raw_directory,
            )
            svg = output.read_text(encoding="utf-8")

        for region in regions[:14]:
            with self.subTest(region=region):
                self.assertNotEqual(_region_fill(svg, region), "#ffffff")

    def test_explicit_limits_control_color_mapping(self) -> None:
        values = np.linspace(2.0, 4.0, 68)
        first_region = sbp.get_region_descriptions("aparc")[0]

        with TemporaryDirectory() as raw_directory:
            output = sbp.plot_brain(
                "aparc",
                values,
                vmin=0.0,
                vmax=10.0,
                save_path=raw_directory,
            )
            svg = output.read_text(encoding="utf-8")

        self.assertEqual(
            _region_fill(svg, first_region),
            _expected_color(2.0, 0.0, 10.0),
        )
        self.assertIn(">0<", svg)
        self.assertIn(">10<", svg)

    def test_input_array_is_not_modified(self) -> None:
        values = np.linspace(-2.0, 2.0, 68)
        original = values.copy()

        with TemporaryDirectory() as raw_directory:
            sbp.plot_brain(
                "aparc",
                values,
                vmin=-1.0,
                vmax=1.0,
                save_path=raw_directory,
            )

        np.testing.assert_array_equal(values, original)

    def test_constant_python_sequence_renders_without_warning(self) -> None:
        with TemporaryDirectory() as raw_directory:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                output = sbp.plot_brain(
                    "aparc",
                    [1.0] * 68,
                    save_path=raw_directory,
                )
            svg = output.read_text(encoding="utf-8")

        self.assertEqual(caught, [])
        first_region = sbp.get_region_descriptions("aparc")[0]
        self.assertEqual(
            _region_fill(svg, first_region),
            _expected_color(0.5, 0.0, 1.0),
        )

    def test_missing_output_directories_are_created(self) -> None:
        with TemporaryDirectory() as raw_directory:
            output_directory = Path(raw_directory) / "nested" / "results"
            output = sbp.plot_brain(
                "wbb47",
                np.arange(39),
                save_path=output_directory,
                save_file="brain",
            )

            self.assertTrue(output.is_file())
            self.assertEqual(output.parent, output_directory)

    def test_invalid_inputs_raise_clear_errors(self) -> None:
        valid_values = np.arange(68, dtype=float)
        cases = [
            (
                "unknown atlas",
                lambda directory: sbp.plot_brain(
                    "unknown", valid_values, save_path=directory
                ),
            ),
            (
                "wrong length",
                lambda directory: sbp.plot_brain(
                    "aparc", valid_values[:-1], save_path=directory
                ),
            ),
            (
                "two dimensional",
                lambda directory: sbp.plot_brain(
                    "aparc", valid_values[:, None], save_path=directory
                ),
            ),
            (
                "non finite",
                lambda directory: sbp.plot_brain(
                    "aparc",
                    np.where(valid_values == 1, np.nan, valid_values),
                    save_path=directory,
                ),
            ),
            (
                "reversed limits",
                lambda directory: sbp.plot_brain(
                    "aparc",
                    valid_values,
                    vmin=1,
                    vmax=0,
                    save_path=directory,
                ),
            ),
            (
                "equal explicit limits",
                lambda directory: sbp.plot_brain(
                    "aparc",
                    valid_values,
                    vmin=1,
                    vmax=1,
                    save_path=directory,
                ),
            ),
            (
                "non-positive scale",
                lambda directory: sbp.plot_brain(
                    "aparc", valid_values, scaling=0, save_path=directory
                ),
            ),
            (
                "unknown colormap",
                lambda directory: sbp.plot_brain(
                    "aparc",
                    valid_values,
                    cm="not-a-colormap",
                    save_path=directory,
                ),
            ),
            (
                "invalid colormap range",
                lambda directory: sbp.plot_brain(
                    "aparc",
                    valid_values,
                    cmap_range=(0.9, 0.1),
                    save_path=directory,
                ),
            ),
        ]

        with TemporaryDirectory() as raw_directory:
            for label, call in cases:
                with self.subTest(case=label), self.assertRaises(ValueError):
                    call(raw_directory)

    def test_public_api_is_explicit_and_backwards_compatible(self) -> None:
        self.assertIs(sbp.plotBrain, sbp.plot_brain)
        self.assertFalse(hasattr(sbp, "np"))
        self.assertFalse(hasattr(sbp, "plt"))
        self.assertFalse(hasattr(sbp, "os"))


if __name__ == "__main__":
    unittest.main()
