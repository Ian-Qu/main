def tax_total(amount, rate):
    subtotal = amount * (1 + rate)
    return round(subtotal, 2)


def normalize_email(email):
    return email.strip().lower()
