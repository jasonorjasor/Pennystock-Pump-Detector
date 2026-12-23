"""Ticker extraction and text comparison."""
import re

# Uppercase only: "$can" and "$aim" are far more often words than tickers.
CASHTAG = re.compile(r"(?<![\w$])\$([A-Z]{1,5}(?:\.[A-Z])?)(?![\w])")
URL = re.compile(r"https?://\S+|\b[\w-]+\.(?:com|net|org|io|co|ly)/\S*")


def cashtags(text):
    return sorted(set(CASHTAG.findall(text)))


def skeleton(text):
    """The template behind a post: links, tickers and numbers become placeholders."""
    text = URL.sub(" <url> ", text)
    text = CASHTAG.sub(" <tag> ", text)
    text = re.sub(r"[-+]?[$€£]?\d[\d,.:]*[%kKmMbBxX]?", " <num> ", text)
    return " ".join(re.findall(r"<\w+>|[^\W\d_]+", text.casefold()))


def shingles(text, size=3):
    words = text.split()
    if len(words) < size:
        return frozenset([" ".join(words)]) if words else frozenset()
    return frozenset(" ".join(words[i:i + size]) for i in range(len(words) - size + 1))


def similarity(a, b):
    """Jaccard overlap of two shingle sets, 0 to 1."""
    return len(a & b) / len(a | b) if a and b else 0.0
