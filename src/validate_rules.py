"""Validate rule profile shapes, IDs, and references."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator


RULES = Path(__file__).resolve().parents[1] / "rules"


def validate_rules(root: Path) -> tuple[int, list[str]]:
    schema = json.loads((root / "rule-profile.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    errors = []
    records = {}
    paths = sorted(root.glob("*/*.json"))
    for path in paths:
        label = path.relative_to(root)
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            errors.append(f"{label}: {error}")
            continue
        problems = list(validator.iter_errors(record))
        if problems:
            errors.extend(f"{label} {error.json_path}: {error.message}" for error in problems)
            continue

        source = record["source"]
        expected = f'{path.parent.name}.{record["kind"]}.'
        profile_id = record["id"]
        if source["book_id"] != path.parent.name or not profile_id.startswith(expected):
            errors.append(f"{label}: book folder, source book ID, and profile ID disagree")
        if profile_id in records:
            errors.append(f"{label}: duplicate ID {profile_id}")
        records[profile_id] = (label, record)

        reference = record["reference"]
        markdown = path.with_name(reference["file"])
        if not markdown.is_file():
            errors.append(f"{label}: missing Markdown reference {markdown.name}")
        elif f'## {reference["heading"]}' not in markdown.read_text(encoding="utf-8").splitlines():
            errors.append(f'{label}: missing reference heading {reference["heading"]}')
        ocr = source.get("ocr")
        if ocr and ocr["line_start"] > ocr["line_end"]:
            errors.append(f"{label}: OCR line range is reversed")

    for label, record in records.values():
        data = record["data"]
        grants = data.get("granted_skills", []) + [
            option for choice in data.get("skill_choices", []) for option in choice["options"]
        ]
        references = [data.get("table_ref"), *(grant.get("skill_ref") for grant in grants)]
        for reference in references:
            if reference and reference not in records:
                errors.append(f"{label}: missing rule profile {reference}")

    if not paths:
        errors.append("No rule profiles found")
    return len(paths), errors


def main() -> None:
    count, errors = validate_rules(RULES)
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Validated {count} rule profiles")


if __name__ == "__main__":
    main()
