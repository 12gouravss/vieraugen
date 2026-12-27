"""Find the company rules that fit a text: BM25 on words plus TF-IDF on letter groups, joined by rank fusion.

Letter groups help with typos and word forms. Nothing has to be downloaded, so it also runs offline.
"""
import re
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

FOLDER = Path(__file__).resolve().parent.parent / "policies"
STOP = set("a an and are as at be been by can for from get has have i in is it its my no not of on or our please so that "
           "the this to was we will with you your".split())


def words(text):
    return [re.sub(r"(ing|ed|es|s)$", "", w) for w in re.findall(r"[a-zäöüß0-9]+", text.lower()) if w not in STOP]


def read(workflow, folder=FOLDER):
    path = Path(folder) / f"{workflow}.md"
    if not re.fullmatch(r"[a-z0-9_]+", workflow) or not path.exists():
        return []
    parts = re.findall(r"^## (\S+) (.+)\n([^#]+)", path.read_text(encoding="utf-8"), re.M)
    return [dict(id=i, title=t.strip(), text=b.strip()) for i, t, b in parts]


class PolicySearch:
    def __init__(self, workflow, folder=FOLDER):
        self.docs = read(workflow, folder)
        if not self.docs:
            return
        full = [f"{d['title']}. {d['text']}" for d in self.docs]
        self.tokens = [words(t) for t in full]
        self.mean = np.mean([len(t) for t in self.tokens])
        self.vectoriser = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.matrix = self.vectoriser.fit_transform(full)

    def bm25(self, query, k=1.5, b=0.75):
        n, score = len(self.docs), np.zeros(len(self.docs))
        for w in set(words(query)):
            count = np.array([t.count(w) for t in self.tokens])
            idf = np.log(1 + (n - (count > 0).sum() + 0.5) / ((count > 0).sum() + 0.5))
            score += idf * count * (k + 1) / (count + k * (1 - b + b * np.array([len(t) for t in self.tokens]) / self.mean))
        return score

    def search(self, query, top=3):
        if not self.docs or not str(query).strip():
            return []
        letters = (self.matrix @ self.vectoriser.transform([str(query)]).T).toarray().ravel()
        total = np.zeros(len(self.docs))
        for score in (self.bm25(str(query)), letters):
            for place, i in enumerate(np.argsort(-score, kind="stable")):
                if score[i] > 0:
                    total[i] += 1 / (60 + place)
        return [self.docs[i] for i in np.argsort(-total, kind="stable")[:top] if total[i] > 0]
