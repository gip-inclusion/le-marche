import re

from django.core.exceptions import ValidationError


PERSON_NAME_MAX_LENGTH = 50
# Words made of letters only (accented letters included, no digits nor underscore),
# separated by a single space, hyphen or apostrophe: "Jean-Pierre", "D'Arc", "Le Gall", "N’Diaye".
# Anything else (dots, slashes, digits, @, ":"...) is refused, so that a URL or an email address cannot be
# typed as a name and then sent in the emails greeting the user (e.g. the email confirmation).
PERSON_NAME_REGEX = re.compile(r"[^\W\d_]+(?:[ '’-][^\W\d_]+)*")


def person_name_validator(value):
    if not value:
        return
    if len(value) > PERSON_NAME_MAX_LENGTH:
        raise ValidationError(f"Ce champ ne doit pas dépasser {PERSON_NAME_MAX_LENGTH} caractères.")
    if not PERSON_NAME_REGEX.fullmatch(value):
        raise ValidationError(
            "Seuls les lettres, les espaces, les traits d'union et les apostrophes sont autorisés "
            "(pas de chiffres, de liens ni de caractères spéciaux)."
        )


def professional_email_validator(value):
    # Skip validation for empty values or values without "@" (handled by required field validation)
    if not value or "@" not in value:
        return

    excluded_domains = [
        "gmail.com",
        "hotmail.com",
        "hotmail.fr",
        "yahoo.com",
        "yahoo.fr",
        "laposte.net",
        "live.com",
        "live.fr",
        "outlook.com",
        "outlook.fr",
        "sfr.fr",
        "free.fr",
        "orange.fr",
        "wanadoo.fr",
        "bbox.fr",
        "icloud.com",
        "aol.com",
        "msn.com",
        "gmx.com",
    ]

    domain = value.split("@")[1]

    if domain in excluded_domains:
        raise ValidationError(f"Seules les adresses professionnelles sont autorisées, {domain} n'en fait pas partie")
