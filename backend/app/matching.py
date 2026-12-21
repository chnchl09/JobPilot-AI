"""Deterministic profile-to-description phrase matching with explicit evidence."""

import re


TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:[+#]+)?", re.IGNORECASE)


def _phrase_tokens(value):
    return [token.casefold() for token in TOKEN_PATTERN.findall(value)]


def _contains_phrase(description_tokens, phrase):
    candidate = _phrase_tokens(phrase)
    if not candidate or len(candidate) > len(description_tokens):
        return False
    width = len(candidate)
    return any(
        description_tokens[index : index + width] == candidate
        for index in range(len(description_tokens) - width + 1)
    )


def match_profile_to_description(profile, job_description):
    signals = [
        *(("skill", value) for value in profile.skills),
        *(("teaching subject", value) for value in profile.teaching_subjects),
        *(("target role", value) for value in profile.target_roles),
    ]
    if not signals:
        raise ValueError("Add at least one skill, subject, or target role to your profile")

    description_tokens = _phrase_tokens(job_description)
    matched = []
    not_found = []
    for category, signal in signals:
        item = {"category": category, "signal": signal}
        (matched if _contains_phrase(description_tokens, signal) else not_found).append(item)

    score = round(100 * len(matched) / len(signals))
    return {
        "score": score,
        "matched_signals": matched,
        "not_found_signals": not_found,
        "signal_count": len(signals),
        "matched_count": len(matched),
        "method": "exact profile phrase coverage in the supplied job description",
        "limitations": (
            "This is a phrase-overlap indicator, not a hiring prediction or a "
            "verification of candidate qualifications. Review the source text yourself."
        ),
    }
