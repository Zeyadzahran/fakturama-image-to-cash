from image_to_cash.compare import debtor_fields


def test_one_address_for_both_roles_stays_on_the_main_address(order):
    order.delivery = order.billing

    fields = debtor_fields(order)

    assert fields["Main address: address type"] == "Invoice addr.,Delivery addr."
    assert not any(field.startswith("additional address") for field in fields)
