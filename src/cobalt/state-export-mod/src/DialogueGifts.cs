using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;

namespace HuginStateExport;

// Only the result of a native action that has already put the exact card
// in the player's deck. Never inspect a choice's actions or a future line.
internal static class DialogueGifts
{
    private const int MaxGifts = 8;
    private static readonly ConditionalWeakTable<Dialogue, Batch> Gifts = new();
    private sealed class Batch
    {
        internal readonly State State;
        internal readonly List<Card> Added = new();
        internal Shout? Line;
        internal Batch(State state) { State = state; }
    }

    internal static Dialogue? Owner(AAddCard action, G g, State s)
        => g != null && s != null && ReferenceEquals(g.state, s) && g.metaRoute == null
            && s.routeOverride == null && s.route is Dialogue d && d.routeOverride == null
            && ReferenceEquals(d.currentAction, action) && action.destination == CardDestination.Deck
            && s.deck is { Count: <= 4096 } ? d : null;

    private static bool InDeck(State s, Card card)
        => s.deck.Exists(c => ReferenceEquals(c, card));

    internal static Card? Before(AAddCard action, G g, State s)
        => Owner(action, g, s) != null && action.card is Card card && !InDeck(s, card) ? card : null;

    internal static void After(AAddCard action, G g, State s, Card? added)
    {
        if (added == null || !ReferenceEquals(action.card, added) || Owner(action, g, s) is not Dialogue d
            || !InDeck(s, added)) return;
        if (Gifts.TryGetValue(d, out var old) && (old.Line != null || !ReferenceEquals(old.State, s)))
            Gifts.Remove(d);
        var batch = Gifts.GetValue(d, _ => new Batch(s));
        if (batch.Added.Count < MaxGifts && !batch.Added.Exists(c => ReferenceEquals(c, added)))
            batch.Added.Add(added);
    }

    // Bind the notice to the first fully printed response. Re-reading this
    // line (or refreshing an expired receipt) must give the same information.
    internal static void Attach(State state, Dialogue d, Dictionary<string, object?> line)
    {
        if (!Gifts.TryGetValue(d, out var batch)) return;
        if (!ReferenceEquals(state, batch.State) || !ReferenceEquals(state.route, d) ||
            (batch.Line != null && !ReferenceEquals(batch.Line, d.shout)))
        {
            Gifts.Remove(d);
            return;
        }
        if (d.shout == null || !line.TryGetValue("ready", out var ready) || ready is not true) return;
        batch.Line = d.shout;
        if (state.deck == null || state.deck.Count > 4096 || FeatureFlags.LocWithJibberish ||
            DB.currentLocale?.strings == null) return;
        var notices = new List<Dictionary<string, string>>();
        foreach (Card card in batch.Added)
        {
            if (!InDeck(state, card)) continue;
            var type = card.GetType();
            if (type.Assembly != typeof(Card).Assembly ||
                !DB.currentLocale.strings.TryGetValue("card." + type.Name + ".name", out var label) ||
                string.IsNullOrWhiteSpace(label) || label.Length > 512) continue;
            string name = DialogueProjection.VisibleText(label).Trim();
            if (name.Length is < 1 or > 128 || Array.Exists(name.ToCharArray(),
                c => char.IsControl(c) || c == '\u2028' || c == '\u2029')) continue;
            var entry = new Dictionary<string, string> { ["name"] = name };
            // Known base effects for the three vanilla gifts. Do not run
            // card actions, tooltip builders or combat modifiers in dialogue.
            if (card.upgrade == Upgrade.None)
            {
                if (type == typeof(EphemeralDodge)) entry["base"] = "dodge";
                if (type == typeof(EphemeralCannon)) entry["base"] = "blast";
                if (type == typeof(EphemeralRepairs)) entry["base"] = "repairs";
            }
            notices.Add(entry);
        }
        if (notices.Count > 0) line["gained_cards"] = notices;
    }
}
