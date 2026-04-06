import re

PLACEHOLDER_PATTERN = re.compile(r"\{\{(\w+)\}\}")


def extract_placeholders(content: str) -> list[str]:
    """Extract placeholder keys from template content."""
    return PLACEHOLDER_PATTERN.findall(content)


def fill_template(content: str, values: dict[str, str]) -> str:
    """Replace {{key}} placeholders with provided values."""
    result = content
    for key, value in values.items():
        result = result.replace(f"{{{{{key}}}}}", value)
    return result


def get_unfilled_placeholders(content: str, values: dict[str, str]) -> list[str]:
    """Return list of placeholders that haven't been filled."""
    all_keys = extract_placeholders(content)
    return [k for k in all_keys if k not in values]


def validate_template_fill(
    content: str,
    values: dict[str, str],
    required_keys: list[str],
) -> list[str]:
    """Return list of missing required placeholder values."""
    return [k for k in required_keys if k not in values or not values[k].strip()]
