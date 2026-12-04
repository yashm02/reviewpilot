import pytest

from shopcart.orders import Order, merge_quantities


def test_add_and_merge():
    order = Order("asha")
    order.add("tea", 2)
    order.add("tea", 1)
    assert merge_quantities(order.items) == {"tea": 3}


def test_add_rejects_zero():
    with pytest.raises(ValueError):
        Order("asha").add("tea", 0)
