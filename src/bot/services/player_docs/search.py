from collections import Counter
from functools import lru_cache
from math import log, sqrt

from .pages import WORD, DocPage, DocTopic, normalize, stems, topics

FILLER = stems("больше свои моих мои хочу пожалуйста подскажите могу узнать сделать свой the how can you for with want what where")
MIN_SCORE = 0.58
TIE_MARGIN = 0.08


def features(text: str) -> set[str]:
    # Snowball сокращает «опыт» до «оп», но оставляет «опыта» основой «опыт».
    forms = {"опыт": "опыта", "денег": "деньги"}
    words = [forms.get(m.group(), m.group()) for m in WORD.finditer(normalize(text))]
    return (stems(" ".join(words)) - FILLER) | (set(words) & {"хп", "hp", "рп", "бм"})


class TopicIndex:
    def __init__(self, pages: tuple[DocPage, ...], examples: str) -> None:
        samples = {}
        for line in examples.splitlines():
            heading, *phrases = line.split("\t")
            samples[heading] = phrases
        self.rows: list[tuple[DocTopic, list[set[str]], list[set[str]]]] = []
        frequency: Counter[str] = Counter()
        for page in pages:
            for topic in topics(page):
                labels = [features(s) for s in (*topic.words, *samples.get(topic.heading, []))]
                body = [features(p) for p in topic.markdown.split("\n\n")[1:]]
                frequency.update(set().union(*labels, *body))
                self.rows.append((topic, labels, body))
        self.weights = {
            term: (1 + log((1 + len(self.rows)) / (1 + count))) ** 2 for term, count in frequency.items()
        }

    def rank(self, question: str) -> list[DocTopic]:
        query = features(question)
        if not query or "не" in normalize(question).split() or "not" in normalize(question).split():
            return []

        def weight(words: set[str]) -> float:
            return sum(self.weights.get(word, 12.0) for word in words)

        total = weight(query)

        def cosine(words: set[str]) -> float:
            overlap = words & query
            return weight(overlap) / sqrt(total * weight(words)) if overlap else 0.0

        scores = []
        for topic, labels, body in self.rows:
            score = max(map(cosine, labels), default=0.0)
            combined = query.intersection(set().union(*labels))
            if len(combined) >= 2:
                score = max(score, 0.88 * weight(combined) / total)
            for paragraph in body:
                if len(query & paragraph) >= 2:
                    score = max(score, cosine(paragraph) * 0.9)
            if score >= MIN_SCORE:
                scores.append((score, topic))
        scores.sort(key=lambda pair: pair[0], reverse=True)
        return [topic for score, topic in scores[:3] if scores[0][0] - score <= TIE_MARGIN]


@lru_cache(maxsize=4)
def topic_index(pages: tuple[DocPage, ...], examples: str) -> TopicIndex:
    return TopicIndex(pages, examples)
