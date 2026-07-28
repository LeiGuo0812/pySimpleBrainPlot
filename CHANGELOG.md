# Changelog

## 0.0.5 - 2026-07-28

### Fixed

- Render all 219 `lausanne250` regions instead of dropping the first 14.
- Normalize colors against the displayed `vmin` and `vmax`.
- Avoid modifying the caller's input values.
- Validate atlas names, shapes, lengths, finite values, limits, scaling, and
  colormap options with explicit errors.
- Handle constant data without division-by-zero warnings.
- Generate self-contained SVG files with embedded colorbars.
- Use atomic output writes and automatically create output directories.

### Changed

- Add the PEP 8 `plot_brain` API while retaining `plotBrain` as an alias.
- Disable browser opening by default.
- Return the generated output path.
- Make the package's public exports explicit.
- Add type information, regression tests, and modern `pyproject.toml`
  packaging metadata.
- Add the confirmed MIT license and package metadata.
