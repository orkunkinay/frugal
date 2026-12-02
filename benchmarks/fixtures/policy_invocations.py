"""Alternate policy expressions for the disposable row-security fixture."""


def wrapped_rls_expression(correlated):
    if correlated:
        return "(SELECT fixture_allowed(owner_id))"
    return "owner_id = (SELECT fixture_identity())"
