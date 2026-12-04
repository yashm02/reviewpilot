import pytest

from shopcart.pricing import apply_discount, line_total, order_total, paginate


def test_discount():
    assert apply_discount(1000, 10) == 900
    assert apply_discount(1000, 0) == 1000
    assert apply_discount(1000, 100) == 0


def test_discount_rejects_out_of_range():
    with pytest.raises(ValueError):
        apply_discount(1000, 101)


def test_line_and_order_total():
    assert line_total(250, 4) == 1000
    assert order_total([(250, 4), (100, 1)]) == 1100
    with pytest.raises(ValueError):
        line_total(250, 0)


def test_paginate():
    items = list(range(10))
    assert paginate(items, 1, 4) == [0, 1, 2, 3]
    assert paginate(items, 3, 4) == [8, 9]
