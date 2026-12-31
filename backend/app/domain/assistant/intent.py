"""Local command normalization and multinomial Naive Bayes classification."""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(
        "".join(char if unicodedata.category(char)[0] in "LMN" else " " for char in text).split()
    )


def synonymize(text: str, synonyms: Mapping[str, str]) -> str:
    if not synonyms:
        return text
    alternatives = sorted(synonyms, key=len, reverse=True)
    pattern = r"(?<!\S)(?:" + "|".join(map(re.escape, alternatives)) + r")(?!\S)"
    return re.sub(pattern, lambda match: synonyms[match.group()], text)


def _features(text: str) -> list[str]:
    words = text.split()
    return [*words, *(f"{first} {second}" for first, second in zip(words, words[1:]))]


class IntentClassifier:
    def __init__(self, samples: Iterable[tuple[str, str]]) -> None:
        self.features: dict[str, Counter[str]] = defaultdict(Counter)
        self.vocabulary: set[str] = set()
        self.add_samples(samples)

    def add_samples(self, samples: Iterable[tuple[str, str]]) -> None:
        for phrase, action in samples:
            features = _features(phrase)
            self.features[action].update(features)
            self.vocabulary.update(features)

    def export(self) -> dict[str, dict[str, int]]:
        return {action: dict(counts) for action, counts in self.features.items()}

    @classmethod
    def restore(cls, features: Mapping[str, Mapping[str, int]]) -> "IntentClassifier":
        classifier = cls(())
        for action, counts in features.items():
            classifier.features[action].update(counts)
            classifier.vocabulary.update(counts)
        return classifier

    def rank(self, phrase: str, allowed_actions: set[str] | None = None) -> list[tuple[str, float]]:
        known = [feature for feature in _features(phrase) if feature in self.vocabulary]
        if not known:
            return []

        scores: dict[str, float] = {}
        for action, counts in self.features.items():
            if allowed_actions is not None and action not in allowed_actions:
                continue
            denominator = counts.total() + len(self.vocabulary)
            scores[action] = sum(math.log((counts[feature] + 1) / denominator) for feature in known)

        if not scores:
            return []
        highest = max(scores.values())
        weights = {action: math.exp(score - highest) for action, score in scores.items()}
        total = sum(weights.values())
        return sorted(((action, weight / total) for action, weight in weights.items()), key=lambda entry: -entry[1])
