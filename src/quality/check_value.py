"""Interactive CLI: check one hand-typed value against its own field.

Lets a reviewer pick a checkable field and type in a value; reports PASS if the value's nearest
match (see src/quality/field_match.py) is the selected field, FAIL (naming the actual nearest
field) otherwise. Read-only, ad hoc, single-user — see contracts/cli_interface.md
(spec 007-manual-value-check-cli) for the full session contract.

Usage:
    python -m src.quality.check_value
"""

from __future__ import annotations

from sentence_transformers import SentenceTransformer
from sqlalchemy.engine import Engine

from src.config import EMBEDDING_MODEL_NAME, KNN_VOTE_FIELD_PAIR
from src.db import get_engine
from src.quality.coverage_checks import checkable_and_not_checkable_fields
from src.quality.field_match import classify_value, classify_value_by_knn_vote


def get_checkable_fields(engine: Engine) -> list[str]:
    checkable, _ = checkable_and_not_checkable_fields(engine)
    return checkable


def prompt_for_field(fields: list[str]) -> str:
    print("\nChoose a field to check a value against:")
    for i, field in enumerate(fields, start=1):
        print(f"  {i}. {field}")

    while True:
        choice = input("Field (number or name): ").strip()
        if not choice:
            print("Please enter a field number or name.")
            continue
        if choice.isdigit():
            index = int(choice) - 1
            if 0 <= index < len(fields):
                return fields[index]
            print(f"Enter a number between 1 and {len(fields)}.")
            continue
        if choice in fields:
            return choice
        print(f"Unrecognized field '{choice}'. Choose one from the list above.")


def prompt_for_value() -> str:
    while True:
        value = input("Value to check: ").strip()
        if value:
            return value
        print("Value must not be empty.")


def run_one_check(engine: Engine, model: SentenceTransformer, selected_field: str, value: str) -> None:
    if selected_field in KNN_VOTE_FIELD_PAIR:
        result = classify_value_by_knn_vote(engine, value, selected_field, model)
        if result.outcome == "pass":
            print(f'PASS — "{value}" matches {selected_field}')
        elif result.outcome == "mismatch":
            print(
                f'FAIL — "{value}" looks like {result.winning_field}, not {selected_field} '
                f"(own_field_score={result.own_field_score:.4f}, "
                f"other_field_score={result.other_field_score:.4f}, "
                f"nearest_reference_text={result.nearest_reference_text!r})"
            )
        else:
            print(
                f'INCONCLUSIVE — "{value}" scores nearly equally for {result.own_field} '
                f"({result.own_field_score:.4f}) and {result.other_field} "
                f"({result.other_field_score:.4f})"
            )
        return

    result = classify_value(engine, value, model)
    if result.nearest_field == selected_field:
        print(f'PASS — "{value}" matches {selected_field}')
    else:
        print(f'FAIL — "{value}" looks like {result.nearest_field}, not {selected_field}')


def main() -> None:
    engine = get_engine()
    model = SentenceTransformer(EMBEDDING_MODEL_NAME)

    fields = get_checkable_fields(engine)
    if not fields:
        print("No fields currently have enough curated reference examples to check against.")
        return

    while True:
        selected_field = prompt_for_field(fields)
        value = prompt_for_value()
        run_one_check(engine, model, selected_field, value)

        again = input("Check another value? [y/N]: ").strip().lower()
        if again not in ("y", "yes"):
            break


if __name__ == "__main__":
    main()
