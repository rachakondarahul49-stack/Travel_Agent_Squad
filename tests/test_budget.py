
import pytest

from travel_agents.agents.budget import format_inr


@pytest.mark.parametrize(
    "amount, expected",
    [
        (500, "₹500"),
        (10000, "₹10,000"),
        (100000, "₹1,00,000"),
        (1250000, "₹12,50,000"),
        (0, "₹0"),
        (-10000, "₹-10,000"),
    ],
)
def test_format_inr(amount, expected):
    assert format_inr(amount) == expected
