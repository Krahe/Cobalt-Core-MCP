using System;
using System.Collections.Generic;

namespace HuginStateExport;

// Tutorial.OnFrameDone replaces the item every render. Match its values
// across frames, but bind the actual blurb to the exact item that drew it
// within this frame. Never synthesize instructions from the game's script.
internal static class TutorialProjection
{
    [ThreadStatic] private static G? frame;
    [ThreadStatic] private static TutorialItem? drawing, painted;
    [ThreadStatic] private static string? text;
    [ThreadStatic] private static Rect bubble;
    [ThreadStatic] private static bool ambiguous;

    internal static void Begin(G? game)
    {
        frame = game;
        drawing = painted = null;
        text = null;
        bubble = default;
        ambiguous = false;
    }

    internal static void Enter(TutorialItem item, G g)
    {
        if (g == null || !ReferenceEquals(frame, g) || drawing != null || painted != null ||
            !ReferenceEquals(g.tutorial?.item, item)) { ambiguous = true; return; }
        drawing = item;
    }

    internal static void Record(G g, string source, double? progress, Rect rect)
    {
        if (drawing == null) return;
        if (!ReferenceEquals(frame, g) || !ReferenceEquals(g?.tutorial?.item, drawing) ||
            text != null || progress != null || !DialogueProjection.FullyVisible(rect) ||
            string.IsNullOrWhiteSpace(source) || source.Length > 8192)
        { ambiguous = true; return; }
        text = DialogueProjection.VisibleText(source).ReplaceLineEndings("\n").Trim();
        bubble = rect;
    }

    internal static void Leave(TutorialItem item, G g, bool ran)
    {
        if (!ran || !ReferenceEquals(frame, g) || !ReferenceEquals(drawing, item) ||
            !ReferenceEquals(g?.tutorial?.item, item) || text == null) ambiguous = true;
        painted = drawing;
        drawing = null;
    }

    internal static Dictionary<string, object?> Capture(G g, Combat combat)
    {
        var result = new Dictionary<string, object?> {
            ["ready"] = false, ["screen_width"] = G.screenSize.x, ["screen_height"] = G.screenSize.y,
            ["reason"] = "tutorial_not_ready"
        };
        var tutor = g.tutorial;
        if (tutor?.item is not TutorialItem item || ambiguous || !ReferenceEquals(g, frame) ||
            !ReferenceEquals(painted, item) || drawing != null || string.IsNullOrEmpty(item.key) ||
            tutor.lastKey != item.key || !double.IsFinite(tutor.timeShown) || tutor.timeShown < 1 ||
            (FeatureFlags.DemoEyecatchTimeout && !(tutor.idleTime < 20)) ||
            Input.gamepadIsActiveInput || item.allowBtn != null ||
            g.metaRoute != null || g.state?.routeOverride != null || !ReferenceEquals(g.state?.route, combat) ||
            combat.routeOverride != null || combat.peekRouteOverride != null || combat.eyeballPeek ||
            !combat.PlayerCanAct(g.state!) || g.boxes == null || g.boxes.Count > 4096 ||
            text == null || text.Length is < 1 or > 2048)
            return result;
        foreach (char c in text)
            if ((char.IsControl(c) && c != '\n') || c is '\u2028' or '\u2029') return result;
        int roots = 0;
        Box? target = null;
        foreach (var box in g.boxes)
        {
            if (box == null) return result;
            if (box.key?.IsKey(UK.combat_root) == true)
            {
                if (!ReferenceEquals(box.onInputPhase, combat)) return result;
                roots++;
            }
            if (item.allowBoxKey is not UIKey key || !tutor.WillAllowFocusOn(box)) continue;
            // WillAllowFocusOn uses UIKey's operator (including str).
            // UIKey.Equals omits str, so never use dictionary equality here.
            if (target != null || box.key?.str != key.str || box.noInput ||
                !ReferenceEquals(box.onMouseDown, combat) || !tutor.WillAllowInputOn(box) ||
                !DialogueProjection.FullyVisible(box.rect)) return result;
            target = box;
        }
        if (roots != 1) return result;
        // With neither key nor gamepad button, Tutorial.DoInput accepts a
        // left click anywhere while all underlying boxes have focus denied.
        Rect rect = bubble;
        string action = "dismiss";
        if (item.allowBoxKey is UIKey allowed)
        {
            if (target == null || !combat.isPlayerTurn) return result;
            rect = target.rect;
            switch (allowed.k)
            {
                case UK.card:
                    if (combat.hand == null || combat.hand.Count > 64) return result;
                    Card? card = null;
                    foreach (var candidate in combat.hand)
                    {
                        if (candidate?.uuid != allowed.v) continue;
                        if (card != null) return result;
                        card = candidate;
                    }
                    if (card == null || card.waitBeforeMoving > 0 || card.drawAnim < 1 ||
                        Math.Abs(card.flipAnim) > 0.0001 || Math.Abs(card.flopAnim) > 0.0001 ||
                        card.GetCardIsMovingTooMuchToPlay(g.state!)) return result;
                    // Card.Render rounds a -2 * hoverAnim lift and also
                    // changes the height on hover. Use an interior band that
                    // stays still and remains inside the real box throughout.
                    if (!double.IsFinite(card.hoverAnim) || card.hoverAnim is < 0 or > 1 ||
                        rect.w < 16 || rect.h < 56) return result;
                    double y = rect.y + Math.Round(2 * card.hoverAnim) + 32;
                    if (y < rect.y || y + 16 > rect.y + rect.h) return result;
                    rect = new Rect(rect.x + 4, y, rect.w - 8, 16);
                    action = "card";
                    break;
                case UK.combat_endTurn when allowed.v == 0: action = "end_turn"; break;
                case UK.btn_move_left when allowed.v == 0: action = "evade_left"; break;
                case UK.btn_move_right when allowed.v == 0: action = "evade_right"; break;
                default: return result;
            }
        }
        result.Remove("reason");
        result["ready"] = true;
        result["text"] = text;
        result["action"] = action;
        result["rect"] = new[] { rect.x, rect.y, rect.w, rect.h };
        return result;
    }
}
