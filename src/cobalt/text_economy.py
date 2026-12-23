"""Transactional combat-display history; never authorizes or changes an input.

The controller supplies a known (producer session, combat identity) and proof
of continuity. Preparing text does not mark anything as shown. Commit exactly
the plan whose text is being served; failed observations must not commit it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any


HAND_RULE_MAX_GAP = 10
CARD_CACHE_MAX_ENTRIES = 128
CARD_CACHE_MAX_BYTES = 128 * 1024


@dataclass(frozen=True)
class PreparedCombatText:
    text: str
    full: bool
    _owner: object = field(repr=False)
    _generation: int = field(repr=False)
    _context: tuple[str, str] | None = field(repr=False)
    _sequence: int | None = field(repr=False)
    _cards: tuple[tuple[int, str], ...] = field(repr=False)
    _card_proofs: tuple[tuple[int, str], ...] = field(repr=False)
    _sections: tuple[tuple[str, Any], ...] = field(repr=False)
    source_prefix: str = ""
    _rule_steps: tuple[tuple[int, int], ...] = field(default=(), repr=False)


def _intent_baseline(data, text):
    """A same-turn display proof only. Omit nothing on ambiguous boards."""
    if (data.get('phase') != 'player_turn' or type(data.get('turn')) is not int
            or type(data.get('midrow')) is not list
            or any(str(k).startswith('err_') for k in data)
            or 'EXPORT ERRORS:' in text or ' · STALE' in text):
        return None
    lines = [s for s in text.splitlines() if s.startswith('ENEMY intents: ')]
    if len(lines) != 1 or len(lines[0]) < 60:
        return None
    line = lines[0]
    if any(term in line.lower() for term in ('unknown', 'unavailable', 'blocker', 'incomplete', '?')):
        return None
    geometry = []
    for key in ('player', 'enemy'):
        ship = data.get(key)
        if type(ship) is not dict or type(ship.get('x')) is not int or type(ship.get('parts')) is not list:
            return None
        geometry.append((ship['x'], ship['parts']))
    try:
        board = json.dumps([data['turn'], geometry, data['midrow']], sort_keys=True,
                           ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    except (ValueError, TypeError, RecursionError):
        return None
    if len(board) <= 16384:
        return line, board
    return None


class CombatTextHistory:
    """One combat's bounded, successfully served card rules and latest sections.

    A recurring card may reuse its last shown rule text only while its complete
    current card data and rendered rule string still match. Current hand order,
    identifiers, costs and flags remain freshly rendered. The cache keeps at
    most 128 card identities and 128 KiB of UTF-8 proof/rule strings, evicting
    least-recently-shown cards first. A full escape or lost combat continuity
    replaces the entire baseline; preparation never consumes that baseline.
    """
    def __init__(self):
        self._owner = object()
        self._generation = 0
        self._context = None
        self._sequence = None
        self._cards = {}
        self._card_proofs = {}
        self._rule_steps = {}
        self._sections = {}

    def reset(self) -> None:
        self._generation += 1
        self._context = None
        self._sequence = None
        self._cards = {}
        self._card_proofs = {}
        self._rule_steps = {}
        self._sections = {}

    @staticmethod
    def _current_card_proofs(data):
        """Bind all card metadata, including fields absent from the short label.

        Full-card canonical JSON additionally binds native type/key, captured
        effect metadata and future fields. Duplicate IDs, non-JSON metadata and
        truncated descriptions cannot manufacture an elision proof. The fixed
        renderer separately keeps incomplete/unknown effect diagnostics full.
        """
        hand = data.get('hand')
        if type(hand) is not list:
            return {}, set(), set()
        ids = [card.get('id') for card in hand if type(card) is dict]
        present = {ident for ident in ids if type(ident) is int}
        unique = {ident for ident in present if ids.count(ident) == 1}
        proofs, force_full = {}, set()
        for card in hand:
            if type(card) is not dict or type(card.get('id')) is not int or card['id'] not in unique:
                continue
            ident = card['id']
            try:
                proofs[ident] = json.dumps(card, ensure_ascii=False, sort_keys=True,
                                          separators=(',', ':'), allow_nan=False)
            except (TypeError, ValueError, RecursionError):
                continue  # Missing proof means a full rendering, never a guess.
            effects = card.get('effects')
            if (card.get('desc_truncated') is True or
                    (type(effects) is list and any(type(effect) is str and 'unknown(' in effect
                                                  for effect in effects))):
                force_full.add(ident)
        return proofs, present, force_full

    @staticmethod
    def _bounded_cards(prior_cards, prior_proofs, current_cards, current_proofs, present):
        """Create a detached LRU plan; no controller history is mutated here."""
        cards, proofs = dict(prior_cards), dict(prior_proofs)
        for ident in present:
            if ident not in current_proofs:
                cards.pop(ident, None)
                proofs.pop(ident, None)
        for ident, text in current_cards.items():
            cards.pop(ident, None)
            proofs.pop(ident, None)
            proof = current_proofs.get(ident)
            if type(proof) is str and type(text) is str:
                cards[ident], proofs[ident] = text, proof

        sizes = {ident: len(text.encode('utf-8')) + len(proofs[ident].encode('utf-8'))
                 for ident, text in cards.items()}
        total = sum(sizes.values())
        while cards and (len(cards) > CARD_CACHE_MAX_ENTRIES or total > CARD_CACHE_MAX_BYTES):
            oldest = next(iter(cards))
            total -= sizes[oldest]
            cards.pop(oldest)
            proofs.pop(oldest)
        return tuple(cards.items()), tuple(proofs.items())

    @staticmethod
    def _known_context(context: Any, snapshot) -> tuple[str, str] | None:
        data = getattr(snapshot, 'data', None)
        combat_id = data.get('combat_id') if type(data) is dict else None
        if (type(context) is tuple and len(context) == 2
                and all(type(value) is str and value for value in context)
                and context[0] == getattr(snapshot, 'session_id', None)
                and type(combat_id) is str and combat_id
                and context[1] == combat_id):
            return context
        return None

    def prepare(self, snapshot, *, context=None, continuous: bool = False,
                full: bool = False, now_ms: int | None = None,
                include_rules: bool = True, compact_intents: bool = False) -> PreparedCombatText:
        if type(full) is not bool or type(continuous) is not bool or type(include_rules) is not bool:
            raise ValueError('full, continuous and include_rules must be booleans.')
        if type(compact_intents) is not bool:
            raise ValueError('compact_intents must be a boolean.')
        context = self._known_context(context, snapshot)
        seq = getattr(snapshot, 'seq', None)
        seq = seq if type(seq) is int else None
        same_or_next = (seq is not None and self._sequence is not None
                        and seq in (self._sequence, self._sequence + 1))
        reuse = (not full and continuous and context is not None
                 and context == self._context and same_or_next)
        data = getattr(snapshot, 'data', None)
        if type(data) is dict:
            current_proofs, present, force_full = self._current_card_proofs(data)
            seen_cards = ({ident: self._cards[ident] for ident, proof in current_proofs.items()
                           if ident in self._cards and self._card_proofs.get(ident) == proof
                           and ident not in force_full} if reuse else None)
            # Limit the distance to a full rule in committed display frames.
            # Restoring the whole hand avoids labeling unchanged rules as new.
            # A stale card reappearing after a reshuffle also prompts a refresh.
            if seen_cards and any(self._generation - self._rule_steps[ident] > HAND_RULE_MAX_GAP
                                  for ident in seen_cards):
                seen_cards = None
            # Import lazily: this module is a display consumer of the existing
            # fixed renderer, and must not create a separate format authority.
            from combat_state import _renderer
            # A stationary combat export may be arbitrarily old while its
            # matched producer heartbeat remains fresh. The validated reader
            # owns freshness; preserve its policy rather than adding the CLI
            # renderer's unrelated 120-second warning to a valid receipt.
            plan = _renderer()(data, now_ms=now_ms, max_age_s=1e15,
                               seen_cards=seen_cards,
                               prev_sections=self._sections if reuse else None,
                               prev_seq=self._sequence if reuse else None,
                               include_history=True, include_rules=include_rules)
            text = plan['text']
            cards, card_proofs = self._bounded_cards(
                self._cards if reuse else {}, self._card_proofs if reuse else {},
                plan['cards'], current_proofs, present)
            # A timestamp never outlives its bounded proof. Count only cards
            # that we know printed in full. Extra reminders are harmless when
            # the renderer already kept a diagnostic row completely visible.
            rule_steps = tuple(
                (ident, self._generation if ident in present and
                 (not seen_cards or seen_cards.get(ident) != rule)
                 else self._rule_steps[ident])
                for ident, rule in cards)
            section_data = dict(plan['sections'])
            if compact_intents and context is not None and seq is not None:
                proof = _intent_baseline(data, text)
                if proof is not None:
                    # Always point back to a fully printed line, never a chain
                    # of references. A manual re-observation prints it again.
                    prior = self._sections.get('intent.baseline') if reuse else None
                    anchor = seq
                    if (prior and prior[0] == proof and seq == self._sequence + 1
                            and 0 < seq - prior[1] <= 5):
                        anchor = prior[1]
                        text = '\n'.join(
                            f'ENEMY intents: unchanged since seq {anchor}' if line == proof[0] else line
                            for line in text.split('\n'))
                    section_data['intent.baseline'] = (proof, anchor)
            source_prefix = ""
            source_text = getattr(snapshot, 'text', None)
            if type(source_text) is str and source_text.startswith('SOURCE: '):
                source_prefix = source_text.splitlines(keepends=True)[0]
                # Only the fixed known reader's exact source label is a
                # reusable definition. Unknown/changed labels always print.
                if source_prefix == 'SOURCE: live mod snapshot\n':
                    section_data['source.prefix'] = source_prefix
                    if reuse and self._sections.get('source.prefix') == source_prefix:
                        source_prefix = ""
            sections = tuple(section_data.items())
        else:
            # Legacy/fake snapshots lacking data remain full and cannot prime
            # elision, even when their text happens to look like combat text.
            text = getattr(snapshot, 'text', None)
            if type(text) is not str:
                raise ValueError('A snapshot must provide data or full text.')
            context, reuse = None, False
            cards, card_proofs, sections, rule_steps = (), (), (), ()
            source_prefix = ""
        return PreparedCombatText(text, not reuse, self._owner, self._generation,
                                  context, seq, cards, card_proofs, sections, source_prefix, rule_steps)

    def commit(self, prepared: PreparedCombatText) -> None:
        if (type(prepared) is not PreparedCombatText or prepared._owner is not self._owner
                or prepared._generation != self._generation):
            raise ValueError('Display plan is stale or belongs to another controller.')
        self._context = prepared._context
        self._sequence = prepared._sequence
        self._cards = dict(prepared._cards)
        self._card_proofs = dict(prepared._card_proofs)
        self._rule_steps = dict(prepared._rule_steps)
        self._sections = dict(prepared._sections)
        self._generation += 1
