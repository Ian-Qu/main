from .utils import tax_total


def invoice_total(items, rate):
    subtotal = sum(items)
    taxed = subtotal * (1 + rate)
    return round(taxed, 2)


def order_total(items, rate):
    subtotal = sum(items)
    taxed = subtotal * (1 + rate)
    return round(taxed, 2)


def invoice_total_using_helper(items, rate):
    subtotal = sum(items)
    return tax_total(subtotal, rate)
