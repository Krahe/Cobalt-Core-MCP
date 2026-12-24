using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

namespace HuginStateExport;

/// <summary>
/// Copies values the native card renderer actually consumed. It never invokes
/// GetActions/GetIcon/GetData to manufacture a preview. All rows expire when the
/// containing G.Render invocation ends, including renders which fail halfway.
/// </summary>
internal static class RenderedCardEffects
{
    private const int MaxCards = 64, MaxActions = 64, MaxText = 1024;
    private static G? frame;
    private static bool active;
    private static readonly Stack<Context> contexts = new();
    private static readonly Dictionary<Card, Snapshot> cards = new(ReferenceEqualityComparer.Instance);

    // A rotating reward briefly renders its back. Its pose and intrinsic
    // fields can attest continuity, never a name, effect or input target.
    private static readonly Dictionary<Card, Snapshot> backs = new(ReferenceEqualityComparer.Instance);

    internal static Dictionary<string, object?>? ReadBack(G g, Card card)
    {
        if (!active || !ReferenceEquals(g, frame) || !backs.TryGetValue(card, out var snap)
            || snap.Id != card.uuid || snap.Flipped != card.flipped || snap.Upgrade != card.upgrade)
            return null;
        return snap.Row;
    }

    public sealed class Context
    {
        internal required G G;
        internal required State State;
        internal required Card Card;
        internal required int StartId;
        internal required bool StartFlipped;
        internal required Upgrade StartUpgrade;
        internal Deck? FaceDeck;
        internal bool IgnoreAnim;
        internal double[]? RenderAnchor;
        internal bool Face, Back, HasData, Icons, IconsCompleted, Overflow;
        internal CardData Data;
        internal string? Name;
        internal int? Cost;
        internal int Expected = -1, Seen;
        internal readonly List<string> Effects = new();
        internal readonly List<Dictionary<string, object?>> Spawns = new();
        internal readonly List<Dictionary<string, object?>> Catches = new();
        internal bool Complete = true;
        internal CardAction? Action;
        internal CardAction? FlipDivider;
        internal Icon? Icon;
        internal int Stun, Bubble;
        internal int? Shards;
    }

    private sealed class Snapshot
    {
        internal required Card Card;
        internal required int Id;
        internal required bool Flipped;
        internal required Upgrade Upgrade;
        internal Deck? FaceDeck;
        internal bool IgnoreAnim;
        internal required Dictionary<string, object?> Row;
    }

    public static void BeginFrame(G g)
    {
        frame = g; active = true; contexts.Clear(); cards.Clear(); backs.Clear();
    }

    public static void EndFrame(G g)
    {
        // Any mismatched/failed outer invocation invalidates rather than retaining
        // a convenient previous frame. Consumers run before this call.
        active = false; frame = null; contexts.Clear(); cards.Clear(); backs.Clear();
    }

    public static Dictionary<string, object?>? ReadRendered(G g, Card card)
    {
        if (!active || !ReferenceEquals(g, frame) || !cards.TryGetValue(card, out var snap)
            || snap.Id != card.uuid || snap.Flipped != card.flipped || snap.Upgrade != card.upgrade)
            return null;
        if (!DrawsFace(card, snap.IgnoreAnim) || MetadataDeck(card) != snap.FaceDeck)
            return null;
        return new Dictionary<string, object?>(snap.Row);
    }

    public static Dictionary<string, object?>? ReadRenderedById(G g, int cardId)
    {
        Dictionary<string, object?>? found = null;
        foreach (var card in cards.Keys)
        {
            if (card.uuid != cardId) continue;
            var row = ReadRendered(g, card);
            if (row == null) continue;
            if (found != null) return null; // e.g. distinct upgrade preview clones
            found = row;
        }
        return found;
    }

    public static List<Dictionary<string, object?>> Capture(G g, IEnumerable<Card> hand)
    {
        var rows = new List<Dictionary<string, object?>>();
        foreach (var card in hand)
        {
            if (rows.Count >= MaxCards) break;
            var full = ReadRendered(g, card);
            var row = new Dictionary<string, object?> {
                ["card_id"] = card.uuid, ["effects_source"] = "rendered", ["effects_complete"] = false
            };
            if (full == null) row["effects_error"] = "not_rendered_in_current_frame";
            else
            {
                foreach (var key in new[] { "card_deck", "effects", "effects_complete", "effects_error", "spawns", "catches", "radio_control" })
                    if (full.TryGetValue(key, out var value)) row[key] = value;
            }
            rows.Add(row);
        }
        return rows;
    }

    // Card.Render picks the outline and border via GetMeta().deck. Read
    // the same table, without guessing from a title, class or effect.
    private static Deck? MetadataDeck(Card card) =>
        DB.cardMetas != null && DB.cardMetas.TryGetValue(card.Key(), out var meta) ? meta?.deck : null;

    // Card.Render can still issue icon/tooltip callbacks during a flip.
    // A preview explicitly ignoring animation renders the full face.
    private static bool DrawsFace(Card card, bool ignoreAnim) =>
        ignoreAnim || (card.drawAnim >= 1 && card.flipAnim == 0);
    private static bool DrawsBack(Card card) =>
        card.drawAnim >= 1 && card.flipAnim > 0 && card.flipAnim <= 1;

    // Public hook entry points also permit constructed-object contract tests
    // without constructing a graphics device or asking the game to render.
    public static Context? BeginCard(G g, Card card, State? fakeState, bool hideFace, bool ignoreAnim, Vec? posOverride = null)
    {
        if (!active || !ReferenceEquals(g, frame) || contexts.Count >= 16) return null;
        var ctx = new Context {
            G = g, Card = card, State = fakeState ?? g.state,
            StartId = card.uuid, StartFlipped = card.flipped, StartUpgrade = card.upgrade,
            IgnoreAnim = ignoreAnim, Face = !hideFace && DrawsFace(card, ignoreAnim),
            Back = !hideFace && !ignoreAnim && DrawsBack(card)
        };
        if (ctx.Face) ctx.FaceDeck = MetadataDeck(card);
        // Card.Render adds GetScreenRect's (-1,-1) to its actual supplied
        // pose, rounds that local rectangle, then G.Push adds the parent's
        // already-native rect.xy. Capture the neutral, hover-independent
        // anchor BEFORE the native push; do not reverse-round a hover box.
        if (g.uiStack != null)
        {
            Vec pose = posOverride ?? card.pos;
            Vec parent = g.uiStack.Count == 0 ? new Vec() : g.uiStack.Peek().rect.xy;
            double x = Math.Round(pose.x - 1) + parent.x;
            double y = Math.Round(pose.y - 1) + parent.y;
            if (double.IsFinite(x) && double.IsFinite(y) && Math.Abs(x) <= 1_000_000 && Math.Abs(y) <= 1_000_000)
                ctx.RenderAnchor = new[] { x, y };
        }
        contexts.Push(ctx);
        return ctx;
    }

    public static void EndCard(Context? ctx)
    {
        if (ctx == null) return;
        if (contexts.Count == 0 || !ReferenceEquals(contexts.Peek(), ctx))
        { contexts.Clear(); cards.Clear(); backs.Clear(); return; }
        contexts.Pop();
        // A later hidden or incomplete draw supersedes this object's earlier
        // face even when both calls were in the same outer frame.
        cards.Remove(ctx.Card);
        backs.Remove(ctx.Card);
        if (ctx.StartId != ctx.Card.uuid || ctx.StartFlipped != ctx.Card.flipped || ctx.StartUpgrade != ctx.Card.upgrade)
            return;
        bool back = ctx.Back && DrawsBack(ctx.Card) && ctx.Data.floppable
            && ctx.RenderAnchor != null && ctx.Name == null;
        bool face = ctx.Face && DrawsFace(ctx.Card, ctx.IgnoreAnim) && ctx.Name != null;
        if (!active || !ctx.HasData || (!face && !back) ||
            !ctx.Cost.HasValue || cards.Count + backs.Count >= MaxCards)
            return;
        bool complete = ctx.IconsCompleted && ctx.Expected >= 0 && ctx.Expected == ctx.Seen
            && ctx.Seen > 0 && ctx.Complete && !ctx.Overflow;
        var row = new Dictionary<string, object?> {
            ["card_id"] = ctx.Card.uuid, ["name"] = Bounded(ctx.Name ?? ""), ["cost"] = ctx.Cost,
            ["flipped"] = ctx.Card.flipped, ["flippable"] = ctx.Data.flippable,
            ["floppable"] = ctx.Data.floppable, ["effects_source"] = "rendered",
            ["effects_complete"] = complete
        };
        if (ctx.RenderAnchor != null) row["render_anchor"] = ctx.RenderAnchor;
        if (ctx.Card.upgrade != Upgrade.None) row["up"] = ctx.Card.upgrade.ToString();
        string flags = (ctx.Data.exhaust ? "E" : "") + (ctx.Data.retain ? "R" : "")
            + (ctx.Data.recycle ? "Y" : "") + (ctx.Data.infinite ? "I" : "")
            + (ctx.Data.unplayable ? "U" : "") + (ctx.Data.temporary ? "T" : "")
            + (ctx.Data.singleUse ? "S" : "") + (ctx.Data.buoyant ? "B" : "");
        if (flags.Length > 0) row["f"] = flags;
        if (back)
        {
            backs[ctx.Card] = new Snapshot { Card = ctx.Card, Id = ctx.Card.uuid,
                Flipped = ctx.Card.flipped, Upgrade = ctx.Card.upgrade, Row = row };
            return;
        }
        var deck = MetadataDeck(ctx.Card);
        if (deck != ctx.FaceDeck) return;
        // Unknown numeric/modded deck IDs have no native name to export.
        if (deck.HasValue && Enum.GetName(deck.Value) is string key) row["card_deck"] = key;
        // Render may use a preview state distinct from g.state. Match its
        // native gate before exposing even description-only EXE rewards.
        if (ctx.State?.ship != null && deck.HasValue && ctx.State.CharacterIsMissing(deck.Value))
        {
            string owner = deck == Deck.colorless ? "CAT" : "owner";
            row["effects"] = new[] { owner + " missing. Play to restore " + owner + ". No normal card actions." };
            row["effects_complete"] = true;
        }
        else if ((ctx.Card.GetType() == typeof(ColorlessTrash) || ctx.Card.GetType() == typeof(NonTempTrash)
            || ctx.Card.GetType() == typeof(AbyssalVisions) || ctx.Card.GetType() == typeof(Fear)
            || ctx.Card.GetType() == typeof(TrashFumes) || ctx.Card.GetType() == typeof(TrashAnnoyance))
            && ctx.Data.description == null
            && ctx.IconsCompleted && ctx.Expected == 0 && ctx.Seen == 0 && !ctx.Overflow)
        {
            // Only these exact native types with a captured *empty* action
            // list. Missing icons or a modified list are not evidence.
            row["effects"] = new[] { "no card actions" };
            row["effects_complete"] = true;
        }
        else
        {
            if (ctx.Data.description != null)
            {
                string description = StripTags(ctx.Data.description);
                row["desc"] = Bounded(description);
                if (description.Length > MaxText) row["desc_truncated"] = true;
            }
            if (ctx.Effects.Count > 0) row["effects"] = ctx.Effects.ToArray();
            if (ctx.Spawns.Count > 0) row["spawns"] = ctx.Spawns;
            if (ctx.Catches.Count > 0) row["catches"] = ctx.Catches;
            if (!complete)
                row["effects_error"] = ctx.Overflow ? "action_bound_exceeded"
                    : ctx.Data.description != null && ctx.Seen == 0 ? "description_only"
                    : !ctx.IconsCompleted || ctx.Seen != ctx.Expected ? "icons_not_fully_rendered"
                    : ctx.Seen == 0 ? "no_action_icons" : "unsupported_action";
            // Radio Control and both upgrades use one native description.
            // Match the face, never a translated title or a deck alone. No
            // GetActions/GetTooltips calls: even a highlight can touch state.
            if (ctx.Card.GetType() == typeof(DroneTurnCard) && deck == Deck.goat
                && ctx.Card.upgrade is Upgrade.None or Upgrade.A or Upgrade.B
                && ctx.Seen == 0 && !ctx.Overflow && ctx.Effects.Count == 0
                && row.TryGetValue("desc", out var text) && text is string desc
                && !string.IsNullOrWhiteSpace(desc) && !row.ContainsKey("desc_truncated"))
                row["radio_control"] = true;
        }
        cards[ctx.Card] = new Snapshot { Card = ctx.Card, Id = ctx.Card.uuid,
            Flipped = ctx.Card.flipped, Upgrade = ctx.Card.upgrade, Row = row,
            FaceDeck = ctx.FaceDeck, IgnoreAnim = ctx.IgnoreAnim };
    }

    private static Context? Current(Card card, State? state = null)
        => active && contexts.Count > 0 && ReferenceEquals(contexts.Peek().Card, card)
            && (state == null || ReferenceEquals(contexts.Peek().State, state)) ? contexts.Peek() : null;

    public static void OnData(Card card, State state, CardData data)
    {
        var ctx = Current(card, state);
        if (ctx == null || ctx.HasData) return;
        ctx.Data = data; ctx.HasData = true;
    }
    public static void OnCost(Card card, State state, int cost) { var ctx = Current(card, state); if (ctx != null) ctx.Cost = cost; }
    public static void OnName(Card card, string name) { var ctx = Current(card); if (ctx != null) ctx.Name = name; }
    public static void BeginIcons(Card card, G g, State state) { var ctx = Current(card, state); if (ctx != null && ReferenceEquals(ctx.G, g)) ctx.Icons = true; }
    public static void EndIcons(Card card) { var ctx = Current(card); if (ctx != null && ctx.Icons) { ctx.IconsCompleted = true; ctx.Icons = false; } }
    public static void OnActionList(Card card, State state, List<CardAction> actions)
    {
        var ctx = Current(card, state);
        if (ctx?.Icons != true) return;
        ctx.Expected = actions.Count;
        ctx.FlipDivider = ctx.Data.floppable ? FindFlipDivider(card, actions) : null;
    }

    // Match exact native layouts and opposing active halves. A floppable
    // card alone does not imply a divider (Release has none).
    private static CardAction? FindFlipDivider(Card card, List<CardAction> actions)
    {
        static bool PlayerStatus(CardAction action, Status status) =>
            action?.GetType() == typeof(AStatus) && action is AStatus a && a.targetPlayer && a.status == status;
        var type = card.GetType();
        int divider = actions.Count - 2;
        if (divider is not (1 or 2) || actions[divider]?.GetType() != typeof(ADummyAction)) return null;
        for (int i = 0; i < actions.Count; ++i)
            if (i != divider && actions[i]?.disabled != (i < divider ? card.flipped : !card.flipped)) return null;
        bool native = divider == 1
            ? (type == typeof(AdaptabilityCard) && PlayerStatus(actions[0], Status.shield)
                && PlayerStatus(actions[2], Status.evade))
              || (type == typeof(BoxedShot) && actions[0].GetType() == typeof(ASpawn)
                && ((ASpawn)actions[0]).thing?.GetType() == typeof(Asteroid) && actions[2].GetType() == typeof(AAttack))
            : PlayerStatus(actions[1], Status.shard) &&
              ((type == typeof(MiningDrillCard) && actions[0].GetType() == typeof(AAttack)
                && actions[3].GetType() == typeof(AAttack))
              || (type == typeof(OverflowingPowerAlt) && PlayerStatus(actions[0], Status.maxShard)
                && PlayerStatus(actions[3], Status.powerdrive)));
        return native ? actions[divider] : null;
    }

    public static void BeginAction(G g, State state, CardAction action, bool dontDraw, int stunChargeAvailable, int bubbleJuiceAvailable, int? shardAvailable = null)
    {
        if (!active || contexts.Count == 0) return;
        var ctx = contexts.Peek();
        if (!ctx.Icons || !ReferenceEquals(ctx.G, g) || !ReferenceEquals(ctx.State, state)) return;
        ctx.Action = dontDraw ? null : action; ctx.Icon = null;
        ctx.Stun = stunChargeAvailable; ctx.Bubble = bubbleJuiceAvailable;
        ctx.Shards = shardAvailable;
    }

    public static void OnIcon(CardAction action, State state, Icon? icon)
    {
        if (!active || contexts.Count == 0) return;
        var ctx = contexts.Peek();
        if (ReferenceEquals(ctx.Action, action) && ReferenceEquals(ctx.State, state)) ctx.Icon = icon;
    }

    public static void EndAction(G g, State state, CardAction action, bool dontDraw, int renderedWidth)
    {
        if (!active || contexts.Count == 0 || dontDraw) return;
        var ctx = contexts.Peek();
        if (!ctx.Icons || !ReferenceEquals(ctx.G, g) || !ReferenceEquals(ctx.State, state)
            || !ReferenceEquals(ctx.Action, action)) return;
        ctx.Seen++;
        if (ctx.Effects.Count >= MaxActions) { ctx.Overflow = true; ctx.Action = null; return; }
        // ADummyAction.Begin only zeroes its timer. Keep this row in place
        // so indices, disabled flags and shard funding retain their meaning.
        if (ctx.Seen == ctx.Expected - 1 && renderedWidth == 0 && !ctx.Icon.HasValue &&
            ReferenceEquals(ctx.FlipDivider, action) && action is ADummyAction {
                halfAction: false, disabled: false, shardcost: null, xHint: null,
                statusPulse: null, artifactPulse: null, dialogueSelector: null })
        {
            ctx.Effects.Add("flip divider (no action)");
            ctx.Action = null;
            return;
        }
        // The native 1.2.9 RenderAction subtracts 9 from the width of the
        // 8-pixel total-stun icon. Keep the non-icon guard for every other
        // action and require the intercepted matching glyph in Describe.
        bool known = ctx.Icon.HasValue && (renderedWidth > 0 ||
            (renderedWidth == -1 && action.GetType() == typeof(AStunShip)
                && !action.shardcost.HasValue && !action.xHint.HasValue));
        string text = known ? Describe(action, ctx.Icon!.Value, ctx.Stun, ctx.Bubble, out known)
            : renderedWidth > 0 ? "unknown(" + action.GetType().Name + ")" : "unknown(non_icon_action)";
        int? catchWorldX = null;
        if (known && action.GetType() == typeof(ASlurpMidrowObject)
            && ((ASlurpMidrowObject)action).fromX is int relativeX)
        {
            long resolvedX = (long)ctx.State.ship.x + relativeX;
            if (resolvedX < int.MinValue || resolvedX > int.MaxValue)
            { known = false; text = "unknown(ASlurpMidrowObject_world_x)"; }
            else catchWorldX = (int)resolvedX;
        }
        if (!known) ctx.Complete = false;
        if (known && action.GetType() == typeof(ASpawn))
        {
            var spawn = (ASpawn)action;
            var descriptor = new Dictionary<string, object?> {
                ["index"] = ctx.Seen - 1, ["kind"] = spawn.thing?.GetType().Name ?? "unknown",
                ["native_kind"] = spawn.thing?.GetType().Assembly == typeof(StuffBase).Assembly,
                ["from_player"] = spawn.fromPlayer, ["from_x"] = spawn.fromX,
                ["offset"] = spawn.offset, ["multi_bay_volley"] = spawn.multiBayVolley,
                ["disabled"] = action.disabled,
                ["bubble"] = spawn.thing?.bubbleShield == true || ctx.Bubble > 0
            };
            if (spawn.thing?.GetType() == typeof(AttackDrone)) descriptor["upgraded"] = ((AttackDrone)spawn.thing).upgraded;
            if (spawn.thing?.GetType() == typeof(SpaceMine)) descriptor["upgraded"] = ((SpaceMine)spawn.thing).bigMine;
            ctx.Spawns.Add(descriptor);
        }
        if (known && action.GetType() == typeof(ASlurpMidrowObject))
        {
            // Native GetWorldX adds the selected ship's x to explicit fromX;
            // it does not look up a part at that index. Export WORLD x once,
            // under the exact current render context, for the consumer. A null
            // value retains native first-active-player-bay selection. Neither
            // the unused offset nor preceding actions are simulated here.
            ctx.Catches.Add(new Dictionary<string, object?> {
                ["index"] = ctx.Seen - 1,
                ["from_player"] = true, ["world_x"] = catchWorldX,
                ["disabled"] = action.disabled
            });
        }
        if (action.disabled) text = "disabled(" + text + ")";
        if (action.shardcost.HasValue)
        {
            int cost = action.shardcost.Value;
            string funding;
            if (cost < 0) { funding = "invalid_cost"; ctx.Complete = false; }
            else if (!ctx.Shards.HasValue) { funding = "funding_unknown"; ctx.Complete = false; }
            else
            {
                // Native MakeAllActionIcons passes its running preview budget.
                // Copy that argument; do not simulate future actions or inspect
                // ship resources again. Disabled state remains independent.
                int funded = Math.Clamp(ctx.Shards.Value, 0, cost);
                funding = funded == cost ? "funded" : funded == 0 ? "unfunded" : "partial" + funded + "/" + cost;
            }
            text = "shardCost" + cost + "[" + funding + "]:" + text;
        }
        if (action.xHint.HasValue) text += " [xHint=" + action.xHint.Value + "]";
        ctx.Effects.Add(Bounded(text)); ctx.Action = null;
    }

    private static string Describe(CardAction action, Icon icon, int stun, int bubble, out bool known)
    {
        known = true;
        int n = icon.number ?? 0;
        switch (action)
        {
            case AVariableHint a:
                // These are the sources of the native X= assignment glyph.
                // handAmount is the card's already-evaluated preview, which can
                // anticipate a preceding draw. It is NOT the attack's xHint
                // multiplier, and we do not derive a new damage formula here.
                string variable = a.hand ? "otherCardsInHand [preview=" + a.handAmount + "]"
                    : a.status.HasValue ? a.status.Value.ToString() : "unknown";
                if (!a.hand && !a.status.HasValue) known = false;
                if (a.secondStatus.HasValue) variable += "+" + a.secondStatus.Value;
                return "X=" + variable;
            case AMedusaField when action.GetType() == typeof(AMedusaField):
                // Begin replaces every occupied column, carrying its bubble.
                // GetTooltips mutates hilight and must never run for export.
                return "allMidrow->Geodes (both sides, keeps bubbles, no destruction)";
            case ABubbleField:
                // Native Begin affects all existing objects. In particular,
                // GetTooltips is NOT used as a fallback: it mutates hilight.
                return "bubbleShield allMidrow bothSides";
            case AAttack a:
                string shot = (a.targetPlayer ? "selfAttack" : "attack") + n;
                if (a.piercing) shot += " piercing";
                if (a.isBeam) shot += " beam";
                if (a.stunEnemy || stun > 0) shot += " stun";
                if (a.weaken) shot += " weaken";
                if (a.brittle) shot += " brittle";
                if (a.armorize) shot += " armorize";
                // AAttack queues this move on contact with a ship part, even
                // if the damage is absorbed. A separate AMove has no hit gate.
                if (a.moveEnemy != 0) shot += " moveEnemy" + Direction(a.moveEnemy) + " (on ship hit)";
                if (a.status.HasValue) shot += " onHit:" + a.status.Value + a.statusAmount;
                if (icon.path == Spr.icons_attackFail || icon.path == Spr.icons_attackPiercingFail) shot += " no_cannon";
                if (a.fromDroneX.HasValue) shot += " fromDroneX" + a.fromDroneX;
                if (a.fromX.HasValue) shot += " fromPart" + a.fromX;
                if (a.cardOnHit != null || a.onKillActions?.Count > 0 || a.givesEnergy.HasValue)
                { known = false; shot += " unknown(extra_attack_effect)"; }
                return shot;
            case AStatus a:
                return (a.targetPlayer ? "" : "enemy:") + a.status
                    + (a.mode == AStatusMode.Set ? "=" + a.statusAmount : a.mode == AStatusMode.Mult ? "*" + n : n.ToString());
            case AMove a:
                string move = a.targetPlayer ? "move" : "moveEnemy";
                if (a.isRandom) move += icon.path == Spr.icons_moveRandomLeft ? "RandomLeft" : "Random";
                else move += icon.path == Spr.icons_moveRight || icon.path == Spr.icons_moveRightEnemy ? "R" : "L";
                if (a.isTeleport) move += "Teleport";
                return move + Math.Abs(n);
            case ADroneMove a: return "shiftAll" + (a.isRandom ? "Random" + Math.Abs(n) : Direction(a.dir));
            case ADrawCard: return "draw" + n;
            case AStunShip a when action.GetType() == typeof(AStunShip)
                    && icon.path == Spr.icons_stunShip && !icon.number.HasValue && !icon.flipY:
                // Begin skips PStunMod.unstunnable even though the glossary says all.
                return a.targetPlayer ? "total stun (cancel all stunnable intents on your ship)"
                    : "total stun (cancel all stunnable enemy intents)";
            case AEndTurn when action.GetType() == typeof(AEndTurn)
                    && icon.path == Spr.icons_endTurn && !icon.number.HasValue && !icon.flipY:
                return "END YOUR TURN";
            case AExhaustEntireHand when action.GetType() == typeof(AExhaustEntireHand):
                // Begin queues each card still in the hand when this runs.
                return "exhaust entire hand at resolution";
            case ADiscard a:
                // Native DiscardHand selects from the hand when this queued
                // action executes. Infinite cards may still be there, but a
                // normal played card has already left it. Do not forecast the
                // pool after earlier actions or consume the shuffle RNG.
                if (action.GetType() != typeof(ADiscard)
                    || (a.count.HasValue ? a.count.Value < 0 || icon.number != a.count.Value : icon.number.HasValue))
                { known = false; return "unknown(" + action.GetType().Name + ")"; }
                return (a.count.HasValue ? "discardRandom" + n : "discardAll")
                    + " currentHand [retained=" + (a.ignoreRetain ? "excluded" : "eligible")
                    + "; playedCard=eligibleIfStillInEligiblePool]";
            case AReverseHand: return "reverseHand";
            case AShuffleHand: return "shuffleHand";
            case AEnergy: return "energy" + (n >= 0 ? "+" : "") + n;
            case AHeal a: return (a.targetPlayer ? "heal" : "enemyHeal") + n;
            case AHurt a: return (a.targetPlayer ? "selfHurt" : "enemyHurt") + n
                + (a.hurtShieldsFirst ? " shieldsFirst" : " hull") + (a.cannotKillYou ? " nonlethal" : "");
            case ASpawn a:
                if (action.GetType() != typeof(ASpawn))
                { known = false; return "unknown(" + action.GetType().Name + ")"; }
                string spawn = "spawn " + (a.thing?.GetType().Name ?? "unknown");
                if (a.thing is Missile m) spawn += ":" + m.missileType;
                if (a.thing is AttackDrone d && d.upgraded) spawn += " upgraded";
                if (a.thing?.GetType() == typeof(SpaceMine) && ((SpaceMine)a.thing).bigMine) spawn += "Big";
                if (a.thing?.bubbleShield == true || bubble > 0) spawn += " bubble";
                if (a.offset != 0) spawn += " offset" + Direction(a.offset);
                if (a.fromX.HasValue) spawn += " fromPart" + a.fromX.Value;
                if (a.multiBayVolley) spawn += " singleVolleyBay";
                if (!a.fromPlayer) spawn += " enemyBay";
                spawn += " iconDirection=" + (icon.flipY ? "down" : "up");
                return spawn;
            case ASlurpMidrowObject a:
                // The compact descriptor supports native player-side Catch.
                // Subclasses and enemy-side variants have no asserted native
                // semantics or player-bay guidance under this schema.
                if (action.GetType() != typeof(ASlurpMidrowObject) || !a.spawnedByPlayer)
                { known = false; return "unknown(" + action.GetType().Name + ")"; }
                return "catchMidrow";
            default: known = false; return "unknown(" + action.GetType().Name + ")";
        }
    }

    private static string Direction(int amount) => (amount < 0 ? "L" : "R") + Math.Abs(amount);
    private static string Bounded(string text) => text.Length <= MaxText ? text : text.Substring(0, MaxText - 1) + "~";
    private static string StripTags(string text)
    {
        var output = new System.Text.StringBuilder(); bool tag = false;
        foreach (char ch in text) { if (ch == '<') tag = true; else if (ch == '>') tag = false; else if (!tag) output.Append(ch == '\n' ? ' ' : ch); }
        return output.ToString();
    }

    public static void Apply(Harmony harmony)
    {
        Patch(harmony, typeof(Card), nameof(Card.Render), nameof(CardPrefix), nameof(CardPostfix));
        Patch(harmony, typeof(Card), nameof(Card.GetDataWithOverrides), null, nameof(DataPostfix));
        Patch(harmony, typeof(Card), nameof(Card.GetCurrentCost), null, nameof(CostPostfix));
        Patch(harmony, typeof(Card), nameof(Card.GetLocName), null, nameof(NamePostfix));
        Patch(harmony, typeof(Card), nameof(Card.MakeAllActionIcons), nameof(IconsPrefix), nameof(IconsPostfix));
        Patch(harmony, typeof(Card), nameof(Card.GetActionsOverridden), null, nameof(ActionsPostfix));
        Patch(harmony, typeof(Card), nameof(Card.RenderAction), nameof(ActionPrefix), nameof(ActionPostfix));
        foreach (var type in new[] { typeof(AAttack), typeof(AStatus), typeof(AMove), typeof(ADroneMove),
            typeof(ADrawCard), typeof(ADiscard), typeof(AReverseHand), typeof(AShuffleHand), typeof(AEnergy), typeof(AHeal), typeof(AHurt), typeof(ASpawn),
            typeof(AVariableHint), typeof(ABubbleField), typeof(AMedusaField), typeof(ASlurpMidrowObject),
            typeof(AExhaustEntireHand), typeof(AStunShip), typeof(AEndTurn) })
            Patch(harmony, type, nameof(CardAction.GetIcon), null, nameof(IconPostfix));
    }

    private static void Patch(Harmony harmony, Type type, string method, string? prefix, string? postfix)
    {
        try
        {
            var target = AccessTools.DeclaredMethod(type, method);
            if (target == null) { Log.Warn("rendered-card patch missing: " + type.Name + "." + method); return; }
            harmony.Patch(target,
                prefix: prefix == null ? null : new HarmonyMethod(typeof(RenderedCardEffects), prefix),
                postfix: postfix == null ? null : new HarmonyMethod(typeof(RenderedCardEffects), postfix));
        }
        catch (Exception e) { Log.Error("rendered-card patch " + type.Name + "." + method, e); }
    }

    public static void CardPrefix(Card __instance, G g, State? fakeState, bool hideFace, bool ignoreAnim, Vec? posOverride, out Context? __state)
    { __state = null; try { __state = BeginCard(g, __instance, fakeState, hideFace, ignoreAnim, posOverride); } catch (Exception e) { Log.Error("card capture prefix", e); } }
    public static void CardPostfix(Context? __state) { try { EndCard(__state); } catch (Exception e) { Log.Error("card capture postfix", e); } }
    public static void DataPostfix(Card __instance, State state, CardData __result) { try { OnData(__instance, state, __result); } catch (Exception e) { Log.Error("card data capture", e); } }
    public static void CostPostfix(Card __instance, State s, int __result) { try { OnCost(__instance, s, __result); } catch (Exception e) { Log.Error("card cost capture", e); } }
    public static void NamePostfix(Card __instance, string __result) { try { OnName(__instance, __result); } catch (Exception e) { Log.Error("card name capture", e); } }
    public static void IconsPrefix(Card __instance, G g, State s) { try { BeginIcons(__instance, g, s); } catch (Exception e) { Log.Error("card icons prefix", e); } }
    public static void IconsPostfix(Card __instance) { try { EndIcons(__instance); } catch (Exception e) { Log.Error("card icons postfix", e); } }
    public static void ActionsPostfix(Card __instance, State s, List<CardAction> __result) { try { OnActionList(__instance, s, __result); } catch (Exception e) { Log.Error("card action list capture", e); } }
    public static void ActionPrefix(G g, State state, CardAction action, bool dontDraw, int stunChargeAvailable, int bubbleJuiceAvailable, int shardAvailable)
    { try { BeginAction(g, state, action, dontDraw, stunChargeAvailable, bubbleJuiceAvailable, shardAvailable); } catch (Exception e) { Log.Error("card action prefix", e); } }
    public static void ActionPostfix(G g, State state, CardAction action, bool dontDraw, int __result)
    { try { EndAction(g, state, action, dontDraw, __result); } catch (Exception e) { Log.Error("card action postfix", e); } }
    public static void IconPostfix(CardAction __instance, State s, Icon? __result)
    { try { OnIcon(__instance, s, __result); } catch (Exception e) { Log.Error("card icon capture", e); } }
}
