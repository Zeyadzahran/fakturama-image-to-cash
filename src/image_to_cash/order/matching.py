from image_to_cash.errors import ManualReview


def match_exact(
    rows: list[dict[str, str]], wanted: dict[str, str], key: tuple[str, ...], step: str
) -> int | None:
    """Index of the exact match for `wanted`, None if no row has its `key` fields.

    Stops for review on two exact matches, or on a row with the same `key` and other details.
    """

    def same(row: dict[str, str], fields: tuple[str, ...] | dict[str, str]) -> bool:
        return all(row[field].strip() == wanted[field].strip() for field in fields)

    exact = [i for i, row in enumerate(rows) if same(row, wanted)]
    name = " ".join(wanted[field] for field in key)
    if len(exact) > 1:
        raise ManualReview(step, f"{len(exact)} exact matches for {name}")
    if exact:
        return exact[0]
    for row in rows:
        if same(row, key):
            raise ManualReview(step, f"{name} exists with different details: {row}")
    return None
