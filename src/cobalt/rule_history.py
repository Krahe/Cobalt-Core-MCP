"""Transactional descriptive-rule history across scenes; no input authority."""
from __future__ import annotations

from dataclasses import dataclass, field

from combat_state import render_rule_definitions


@dataclass(frozen=True)
class PreparedRulesText:
    text: str
    _owner: object = field(repr=False)
    _generation: int = field(repr=False)
    _context: str | tuple[str, int] | None = field(repr=False)
    _sections: tuple = field(repr=False)


class RulesTextHistory:
    """One producer session's publicly shown rules, independent of scene kind.

    The owned manifest is compared in full on every available snapshot. Known
    status meanings persist across intervening scenes; stack amounts never
    enter the glossary comparison. A full escape restores current definitions.
    Preparing a reply never marks it as shown. The serving controller commits
    only the exact reply it returns and resets on producer changes/handoff.
    """
    def __init__(self):
        self._owner = object()
        self._generation = 0
        self._context = None
        self._sections = {}

    def reset(self):
        self._generation += 1
        self._context = None
        self._sections = {}

    def prepare(self, rules, *, context=None, full=False):
        if type(full) is not bool:
            raise ValueError('full must be a boolean.')
        valid = type(context) is str and 0 < len(context) <= 128
        valid = valid or (type(context) is tuple and len(context) == 2
                          and type(context[0]) is str and 0 < len(context[0]) <= 128
                          and type(context[1]) is int and 0 < context[1] < 2**32)
        context = context if valid else None
        reuse = not full and context is not None and context == self._context
        # No rules in an intervening image/dialogue is no new information;
        # preserve an already-served baseline, without manufacturing rule text.
        if rules is None:
            lines = []
            sections = dict(self._sections) if reuse else {}
        else:
            lines, sections = render_rule_definitions(rules, self._sections if reuse else None)
            # A failed optional projection is no evidence that an owned item
            # vanished. Keep old comparisons only for absent rule categories;
            # unknown/malformed categories deliberately do not gain elision.
            if reuse:
                for key, value in self._sections.items():
                    if key not in sections and key in ('rules.statuses', 'rules.midrow'):
                        sections[key] = value
        return PreparedRulesText('\n'.join(lines), self._owner, self._generation,
                                 context, tuple(sections.items()))

    def commit(self, prepared):
        if (type(prepared) is not PreparedRulesText or prepared._owner is not self._owner
                or prepared._generation != self._generation):
            raise ValueError('Rule display plan is stale or belongs to another controller.')
        self._context = prepared._context
        self._sections = dict(prepared._sections)
        self._generation += 1
