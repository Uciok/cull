import numpy as np

from cull.quality import exposure, normalize, sharpness


def test_normalize_long_edge(sharp_img: np.ndarray) -> None:
    gray = normalize(sharp_img)
    assert gray.shape == (1067, 1600)
    assert gray.dtype == np.uint8


def test_sharp_beats_blurry(sharp_img: np.ndarray, blurry_img: np.ndarray) -> None:
    assert sharpness(normalize(sharp_img)) > 10 * sharpness(normalize(blurry_img))


def test_tile_max_finds_sharp_subject(sharp_img: np.ndarray, bokeh_img: np.ndarray) -> None:
    assert sharpness(normalize(bokeh_img)) > 0.5 * sharpness(normalize(sharp_img))


def test_roi_measures_only_region(bokeh_img: np.ndarray) -> None:
    gray = normalize(bokeh_img)
    center = sharpness(gray, roi=(740, 473, 120, 120))
    corner = sharpness(gray, roi=(0, 0, 120, 120))
    assert center > 10 * corner


def test_exposure_overexposed(overexposed_img: np.ndarray) -> None:
    highlights, _ = exposure(normalize(overexposed_img))
    assert highlights >= 0.59


def test_exposure_dark(dark_img: np.ndarray) -> None:
    _, shadows = exposure(normalize(dark_img))
    assert shadows == 1.0
