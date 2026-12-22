from image_to_cash.errors import ManualReview


def match_exact(
    rows: list[dict[str, str]], wanted: dict[str, str], key: str, step: str
) -> int | None:
    """Index of the exact match for `wanted`, None if no row has its `key`.

    Stops for review on two exact matches, or on a same-`key` row with other details.
    """

    def same(row: dict[str, str], field: str) -> bool:
        return row[field].strip() == wanted[field].strip()

    exact = [i for i, row in enumerate(rows) if all(same(row, field) for field in wanted)]
    if len(exact) > 1:
        raise ManualReview(step, f"{len(exact)} exact matches for {wanted[key]}")
    if exact:
        return exact[0]
    for row in rows:
        if same(row, key):
            raise ManualReview(step, f"{wanted[key]} exists with different details: {row}")
    return None
