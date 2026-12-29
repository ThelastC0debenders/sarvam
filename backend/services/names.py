"""Keep shop and building names out of translation.

Mayura takes no glossary or prompt. Each name is swapped for a number, which the translator
copies unchanged, and swapped back afterwards. The extractor capitalises names in its cues.
"""

import re

from utils.mock_data import COLOURS, LANDMARKS

WORD = re.compile(r"[A-Za-z0-9](?:[\w&'’.-]*\w)?")
FIRST_TOKEN = 7001

INSTRUCTION_WORDS = set(
    """turn take go pass stop halt walk ride drive cross continue keep enter exit look find follow
    reach move head wait then and say tell from at to the on in into near by after before behind beside
    opposite past through towards until left right straight next there please your slow
    first second third fourth fifth sixth seventh eighth ninth tenth""".split()
)
# Capitalised everyday words alone ("Red Gate", "Main Road") are not names.
EVERYDAY_WORDS = {word.lower() for name in [*LANDMARKS, *COLOURS] for word in name.split()} | set(
    "store pharmacy road street lane house home door entrance main light board".split()
)


def _name_span(run: list[re.Match[str]]) -> tuple[int, int] | None:
    while run and run[0][0].lower() in INSTRUCTION_WORDS:
        run = run[1:]
    while run and run[-1][0].lower() in INSTRUCTION_WORDS:
        run = run[:-1]
    known = INSTRUCTION_WORDS | EVERYDAY_WORDS
    if all(word[0].lower() in known or word[0].isdigit() for word in run):
        return None
    return run[0].start(), run[-1].end()


def find_names(cue: str) -> list[tuple[int, int]]:
    """Return the position of each name: a run of capitalised words, with any number after it."""
    runs: list[list[re.Match[str]]] = [[]]
    for word in WORD.finditer(cue):
        run = runs[-1]
        if run and cue[run[-1].end() : word.start()] != " ":
            run = []
            runs.append(run)
        if word[0][0].isupper() or (run and word[0][0].isdigit()):
            run.append(word)
        elif run:
            runs.append([])
    return [span for run in runs if (span := _name_span(run))]


def lock_names(cue: str) -> tuple[str, dict[str, str]]:
    """'Turn left at Apollo Pharmacy' -> ('Turn left at 7001', {'7001': 'Apollo Pharmacy'})."""
    names: dict[str, str] = {}
    locked, position, number = "", 0, FIRST_TOKEN
    for start, end in find_names(cue):
        while str(number) in cue:
            number += 1
        names[str(number)] = cue[start:end]
        locked += cue[position:start] + str(number)
        position, number = end, number + 1
    return locked + cue[position:], names


def restore_names(text: str, names: dict[str, str]) -> str:
    return re.sub(r"\d+", lambda match: names.get(match[0], match[0]), text)
