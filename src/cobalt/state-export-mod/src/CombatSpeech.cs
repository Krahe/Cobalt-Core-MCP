using System;
using System.Collections.Generic;
using daisyowl.text;

namespace HuginStateExport;

/// <summary>
/// Lines from Blurbs.Render in the current G.Render only. Reading a Character's
/// Shout would also see delayed, hidden or newly queued lines. The native draw
/// call instead supplies exactly the text, progress and rectangle it used.
/// </summary>
internal static class CombatSpeech
{
    internal sealed record Line(string speaker, string text);
    [ThreadStatic] private static G? frame;
    [ThreadStatic] private static List<Line>? lines;

    internal static void Begin(G? g)
    {
        frame = g;
        lines = null;
    }

    internal static void Record(G g, string raw, double? progress, Rect rect)
    {
        if (g == null || !ReferenceEquals(g, frame) || g.metaRoute != null ||
            g.state?.routeOverride != null || g.state?.route is not Combat combat ||
            combat.routeOverride != null || combat.peekRouteOverride != null || combat.eyeballPeek ||
            g.uiStack == null || g.uiStack.Count is < 2 or > 128 ||
            g.uiStack.Peek()?.key is not UIKey portrait ||
            !(portrait.IsKey(UK.character) || portrait.IsKey(UK.char_mini)) ||
            lines?.Count >= 8 || string.IsNullOrWhiteSpace(raw) || raw.Length > 4096 ||
            !DialogueProjection.FullyVisible(rect) || progress is not double printed ||
            !double.IsFinite(printed) || printed <= TextParser.GetTextWithoutTags(raw).Length)
            return;

        // Also require the portrait's ancestor to be the currently drawn combat.
        foreach (var parent in g.uiStack)
        {
            if (parent?.key?.IsKey(UK.combat_root) != true) continue;
            if (!ReferenceEquals(parent.onInputPhase, combat)) return;
            string text = DialogueProjection.VisibleText(raw).ReplaceLineEndings("\n");
            if (string.IsNullOrWhiteSpace(text) || text.Length > 2048) return;
            foreach (char ch in text)
                if (char.IsControl(ch) && ch != '\n') return;
            string name = DialogueProjection.DisplaySpeaker(portrait.str, g.state);
            (lines ??= new()).Add(new Line(name, text));
            return;
        }
    }

    internal static List<Line>? Capture(G g) => ReferenceEquals(frame, g) ? lines : null;
}
