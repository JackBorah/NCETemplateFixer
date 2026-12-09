"""Resolve all 15 module/overview pairs before making course changes."""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class ModulePlan:
    number: int
    title: str
    module_id: str
    overview_title: str
    topic_id: str


class NoModulesFound(ValueError):
    """Course has no matching top-level modules; safe to skip before editing."""


class MissingOverviewError(ValueError):
    def __init__(self, module, number, overview_title):
        self.module_id = _id(module['ModuleId'])
        self.title = module['Title']
        self.number = number
        self.overview_title = overview_title
        super().__init__(f"{self.title}: expected one overview topic for Module/Unit {number}, found 0.")


def _id(value) -> str:
    text = str(value)
    if not text.isascii() or not text.isdecimal():
        raise ValueError(f"Invalid Brightspace content ID: {value!r}")
    return text


def _topics(module):
    yield from module.get("Topics", [])
    for child in module.get("Modules", []):
        yield from _topics(child)


def normalize_title(title: str) -> str:
    """Match cosmetic whitespace/case differences without changing stored titles."""
    return ' '.join(title.split()).casefold()


def module_number(title: str) -> int | None:
    """Read the complete leading Module number, allowing any suffix."""
    match = re.match(r'module\s+([1-9][0-9]*)(?!\d)', normalize_title(title))
    return int(match.group(1)) if match else None


def is_overview_title(title: str, number: int) -> bool:
    normalized = normalize_title(title)
    if module_number(title) == number:
        return re.search(r'\boverview\b', normalized) is not None
    # Module numbers must match. Unit numbering is independent: Unit 2 can
    # start in Module 5. Both candidates are scoped to the containing module.
    return re.fullmatch(
        r'unit [1-9][0-9]*(?:\s*[:\-–—]\s*|\s+)(?:.*\s+)?overview',
        normalized,
    ) is not None


def build_module_plan(toc: dict, start: int = 1, end: int = 15, *, completed_ids=frozenset(), skipped_ids=frozenset()) -> list[ModulePlan]:
    if not 1 <= start <= end <= 15:
        raise ValueError("Module range must satisfy 1 <= start <= end <= 15.")
    found = {}
    module_numbers = set()
    for module in toc["Modules"]:
        title = module["Title"]
        number = module_number(title)
        if number is None:
            continue
        if number not in range(1, 16):
            continue
        if number in module_numbers:
            raise ValueError(f"Duplicate top-level Module {number}; no changes made.")
        module_numbers.add(number)
        if not start <= number <= end:
            continue
        overview_title = f"Module {number} Overview"
        topics = [topic for topic in _topics(module)
                  if is_overview_title(topic["Title"], number)]
        if not topics:
            if _id(module['ModuleId']) in completed_ids or _id(module['ModuleId']) in skipped_ids:
                continue
            raise MissingOverviewError(module, number, overview_title)
        if len(topics) != 1:
            raise ValueError(f"{title}: expected one overview topic for Module/Unit {number}, "
                             f"found {len(topics)}: {[topic['Title'] for topic in topics]!r}.")
        found[number] = ModulePlan(number, title, _id(module["ModuleId"]),
                                   topics[0]["Title"], _id(topics[0]["TopicId"]))
    if not module_numbers:
        titles = [module['Title'] for module in toc['Modules']]
        raise NoModulesFound(f'No matching top-level modules discovered. Top-level titles received: {titles!r}. No course changes made.')
    missing = sorted(set(range(1, 16)) - module_numbers)
    if missing:
        titles = [module['Title'] for module in toc['Modules']]
        raise ValueError(f"Missing top-level modules {missing}; no changes made. "
                         f"Top-level titles received: {titles!r}")
    plans = [found[number] for number in range(start, end + 1) if number in found]
    if len({p.module_id for p in plans}) != len(plans) or len({p.topic_id for p in plans}) != len(plans):
        raise ValueError("Duplicate content IDs in module plan; no changes made.")
    return plans


def read_toc(page, base_url: str, course_id: str) -> dict:
    """Use the signed-in browser's cookies for read-only content discovery."""
    def get_json(url):
        response = page.context.request.get(url)
        try:
            if not response.ok:
                raise ValueError(f"HTTP {response.status}")
            return response.json()
        except Exception as exc:
            raise ValueError(
                "Could not read the course structure using this signed-in session. "
                f"Endpoint: {url}. "
                "Check login and permission to read course content."
            ) from exc
        finally:
            response.dispose()

    versions = get_json(f"{base_url}/d2l/api/le/versions/")
    version = versions["LatestVersion"]
    if not re.fullmatch(r"\d+\.\d+", version):
        raise ValueError("Unexpected LE API version response.")
    return get_json(f"{base_url}/d2l/api/le/{version}/{_id(course_id)}/content/toc")


def discover_modules(page, base_url: str, course_id: str, start: int = 1, end: int = 15, *, completed_ids=frozenset(), skipped_ids=frozenset()) -> list[ModulePlan]:
    return build_module_plan(read_toc(page, base_url, course_id), start, end,
                             completed_ids=completed_ids, skipped_ids=skipped_ids)


def contains_topic(toc: dict, topic_id: str) -> bool:
    return any(str(topic["TopicId"]) == topic_id
               for module in toc["Modules"] for topic in _topics(module))
