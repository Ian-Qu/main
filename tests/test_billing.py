from sample_app.billing import invoice_total, order_total, invoice_total_using_helper


def test_invoice_total():
    assert invoice_total([10, 20], 0.1) == 33.0


def test_order_total():
    assert order_total([10, 20], 0.1) == 33.0


def test_invoice_total_using_helper():
    assert invoice_total_using_helper([10, 20], 0.1) == 33.0
