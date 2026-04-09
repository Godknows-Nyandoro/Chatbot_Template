import csv
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import List


@dataclass
class FAQExample:
    question: str
    sql_query: str


class FAQStore:
    def __init__(self, csv_path: Path):
        self.csv_path = csv_path
        self.examples: List[FAQExample] = []

    def load(self) -> None:
        if not self.csv_path.exists():
            self.examples = []
            return

        loaded: List[FAQExample] = []
        with self.csv_path.open("r", encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            for row in reader:
                question = (row.get("question") or "").strip()
                sql_query = (row.get("sql_query") or "").strip()
                if question and sql_query:
                    loaded.append(FAQExample(question=question, sql_query=sql_query))
        self.examples = loaded

    def top_matches(self, question: str, limit: int = 5) -> List[FAQExample]:
        q = question.strip().lower()
        if not q or not self.examples:
            return []

        scored = []
        for ex in self.examples:
            ratio = SequenceMatcher(None, q, ex.question.lower()).ratio()
            scored.append((ratio, ex))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def best_match(self, question: str) -> tuple[FAQExample | None, float]:
        q = question.strip().lower()
        if not q or not self.examples:
            return None, 0.0

        best_example: FAQExample | None = None
        best_score = 0.0
        for ex in self.examples:
            ratio = SequenceMatcher(None, q, ex.question.lower()).ratio()
            if ratio > best_score:
                best_score = ratio
                best_example = ex
        return best_example, best_score
