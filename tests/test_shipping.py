from sample_app.shipping import shipping_cost, delivery_fee


def test_shipping_cost():
    assert shipping_cost(10, "domestic") == 17.0


def test_delivery_fee():
    assert delivery_fee(10, "domestic") == 17.0
