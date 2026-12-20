import pytest

from recon.money import bps_of, fmt_inr, rupees_to_paise, taxable_value


def test_parses_portal_formats():
    assert rupees_to_paise("1,23,456.50") == 12345650
    assert rupees_to_paise("₹ 1,299.00") == 129900
    assert rupees_to_paise("-12.5") == -1250
    assert rupees_to_paise("(40.00)") == -4000
    assert rupees_to_paise("") == 0


def test_rejects_sub_paise():
    with pytest.raises(ValueError):
        rupees_to_paise("10.005")


def test_rounding_is_half_away_from_zero_and_symmetric():
    assert bps_of(12345, 1500) == 1852  # 1851.75
    assert bps_of(-12345, 1500) == -1852
    assert bps_of(50, 100) == 1  # 0.5 paise rounds up
    assert taxable_value(105000, 500) == 100000


def test_indian_grouping():
    assert fmt_inr(12345650) == "₹1,23,456.50"
    assert fmt_inr(-99) == "-₹0.99"
