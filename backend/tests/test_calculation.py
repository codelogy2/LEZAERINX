import pytest
from golddesign.services.calculation import calculate_volume, calculate_weight


def test_volume_conversion():
    assert calculate_volume(100.0, 2.0) == pytest.approx(0.2)


def test_weight_calculation():
    assert calculate_weight(1.0, 19.32) == pytest.approx(19.32)


@pytest.mark.parametrize("area,thickness", [(0, 1), (-1, 1), (10, 0), (10, -1)])
def test_invalid_volume_inputs(area, thickness):
    with pytest.raises(ValueError):
        calculate_volume(area, thickness)
