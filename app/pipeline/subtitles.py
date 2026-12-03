"""Legenda palavra a palavra: agrupa as palavras em páginas e diz qual página
e qual palavra estão ativas em cada instante.
"""

from dataclasses import dataclass

from app.pipeline.clip_export import words_in_range

SENTENCE_END = (".", "!", "?", "…")
GAP_BREAK_SECONDS = 0.6
HOLD_AFTER_LAST_WORD = 0.6


@dataclass(frozen=True)
class CaptionWord:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class CaptionPage:
    words: tuple[CaptionWord, ...]
    start: float
    end: float

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def _clean(word: str) -> str:
    return word.strip()


def build_caption_pages(
    words: list[dict],
    start_time: float,
    end_time: float,
    *,
    max_words: int = 4,
    max_chars: int = 24,
    gap_break: float = GAP_BREAK_SECONDS,
    always_visible: bool = False,
) -> list[CaptionPage]:
    """Tempos relativos ao início do clipe. Com `always_visible` a legenda
    nunca some: cada página fica até a próxima entrar."""
    duration = end_time - start_time
    relevant = [w for w in words_in_range(words, start_time, end_time) if _clean(w["word"])]

    groups: list[list[CaptionWord]] = []
    for raw in relevant:
        word = CaptionWord(
            text=_clean(raw["word"]),
            start=min(max(raw["start"] - start_time, 0.0), duration),
            end=min(max(raw["end"] - start_time, 0.0), duration),
        )
        current = groups[-1] if groups else None
        if current is not None:
            prev = current[-1]
            chars = sum(len(w.text) for w in current) + len(current) + len(word.text)
            should_break = (
                len(current) >= max_words
                or chars > max_chars
                or word.start - prev.end >= gap_break
                or prev.text.endswith(SENTENCE_END)
            )
            if not should_break:
                current.append(word)
                continue
        groups.append([word])

    pages: list[CaptionPage] = []
    for i, group in enumerate(groups):
        if always_visible:
            page_start = 0.0 if i == 0 else group[0].start
            page_end = groups[i + 1][0].start if i + 1 < len(groups) else duration
            pages.append(CaptionPage(words=tuple(group), start=page_start, end=max(page_end, group[-1].end)))
            continue
        page_start = group[0].start
        natural_end = min(group[-1].end + HOLD_AFTER_LAST_WORD, duration)
        # fica até a próxima página, mas não durante uma pausa longa
        page_end = min(groups[i + 1][0].start, natural_end) if i + 1 < len(groups) else natural_end
        pages.append(CaptionPage(words=tuple(group), start=page_start, end=max(page_end, group[-1].end)))
    return pages


def active_caption(pages: list[CaptionPage], t: float) -> tuple[int, int] | None:
    # a palavra ativa é a última que já começou
    for page_index, page in enumerate(pages):
        if page.start <= t < page.end:
            word_index = 0
            for i, word in enumerate(page.words):
                if word.start <= t:
                    word_index = i
            return page_index, word_index
    return None
