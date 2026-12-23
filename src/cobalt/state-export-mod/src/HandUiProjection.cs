using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace HuginStateExport;

// These rectangles come from G.boxes AFTER rendering, not CardUtils.FanOut.
// Cobalt 1.2.9: Card.Render constructs its rounded, animated input rectangle;
// Combat.RenderCards narrows cards before the last at hand.Count >= 9 and
// renders foreground cards later with depth 1. G.BubbleEvents selects by depth
// then list order. A pointer hover changes the NEXT frame's card depth/shape:
// this is a current-frame address, never a promise about future hit geometry.
internal static class HandUiProjection
{
    private const int MaxBoxes = 4096;
    private const int MaxPieces = 512;

    public static byte[] Build(G g, Combat combat)
        => JsonSerializer.SerializeToUtf8Bytes(Capture(g, combat));

    public static HandUiGeometry CaptureGeometry(G g)
    {
        if (g == null) throw new ArgumentNullException(nameof(g));
        // Reflection here avoids adding a MonoGame reference just to expose a
        // matrix. Invoke the GAME's exact mouse transform, including camera
        // translation/screenshake and letterboxing, not a reimplementation.
        object mg = typeof(G).GetField("mg")!.GetValue(g)
            ?? throw new InvalidOperationException("No graphics host is available.");
        object graphics = mg.GetType().GetField("graphics")!.GetValue(mg)
            ?? throw new InvalidOperationException("No graphics manager is available.");
        int width = Convert.ToInt32(graphics.GetType().GetProperty("PreferredBackBufferWidth")!.GetValue(graphics));
        int height = Convert.ToInt32(graphics.GetType().GetProperty("PreferredBackBufferHeight")!.GetValue(graphics));
        object matrix = typeof(G).GetMethod("GetMouseMatrix", Type.EmptyTypes)!.Invoke(g, null)
            ?? throw new InvalidOperationException("No mouse transform is available.");
        double Field(string name) => Convert.ToDouble(matrix.GetType().GetField(name)!.GetValue(matrix));
        return Geometry(width, height, new HandUiTransform(
            Field("M11"), Field("M12"), Field("M21"), Field("M22"), Field("M41"), Field("M42")));
    }

    public static HandUiFrame Capture(G g, Combat combat)
        => Capture(g, combat, CaptureGeometry(g));

    // Explicit geometry overload is also the offline test seam. Production
    // should use Capture(g, combat), which obtains the real rendered transform.
    public static HandUiFrame Capture(G g, Combat combat, HandUiGeometry geometry)
    {
        if (g == null || combat == null || g.state == null)
            throw new ArgumentException("A current game state and combat are required.");
        if (g.boxes == null || g.boxes.Count > MaxBoxes || combat.hand == null || combat.hand.Count > 64)
            throw new InvalidOperationException("Rendered UI exceeds supported bounds.");
        geometry.Validate();
        var frame = new HandUiFrame(geometry);
        var seen = new HashSet<int>();
        var hits = new List<HitBox>();
        for (int index = 0; index < g.boxes.Count; index++)
        {
            Box box = g.boxes[index];
            if (box == null) throw new InvalidOperationException("A rendered UI box is missing.");
            var rect = new HandUiRect(box.rect.x, box.rect.y, box.rect.w, box.rect.h);
            if (!rect.Finite) throw new InvalidOperationException("A rendered UI rectangle is invalid.");
            bool focus = g.tutorial != null && g.tutorial.WillAllowFocusOn(box);
            hits.Add(new HitBox(index, box, rect, focus));
        }

        bool canAct = ReferenceEquals(g.state.route, combat) && g.metaRoute == null &&
            combat.routeOverride == null && combat.peekRouteOverride == null && !combat.eyeballPeek &&
            combat.isPlayerTurn && combat.PlayerCanAct(g.state);
        for (int handIndex = 0; handIndex < combat.hand.Count; handIndex++)
        {
            Card card = combat.hand[handIndex];
            if (card == null || !seen.Add(card.uuid))
                throw new InvalidOperationException("The hand has a missing or duplicate card identity.");
            var row = new HandUiCard { hand_index = handIndex, card_id = card.uuid,
                key = card.Key(), flipped = card.flipped };
            frame.cards.Add(row);
            try
            {
                CardData data = card.GetDataWithOverrides(g.state);
                row.flippable = data.flippable;
                row.floppable = data.floppable;
            }
            catch
            {
                row.reason = "card_data_unavailable";
                continue;
            }
            // Newly drawn cards can be in the hand before Card.Render creates
            // their input boxes. These native animation fields establish that
            // specific transient state without guessing from a missing box.
            // Keep the position-based native movement check below, where an
            // actual target exists, rather than adding a new callback here.
            if (card.waitBeforeMoving > 0 || card.drawAnim < 1 ||
                Math.Abs(card.flipAnim) > 0.0001 || Math.Abs(card.flopAnim) > 0.0001)
            { row.reason = "card_animation_pending"; continue; }
            var candidates = hits.Where(h => h.Box.key.HasValue &&
                h.Box.key.Value.IsKey(UK.card, card.uuid) && ReferenceEquals(h.Box.onMouseDown, combat)).ToList();
            if (candidates.Count != 1)
            {
                row.reason = candidates.Count == 0 ? "no_rendered_input_box" : "ambiguous_rendered_input_box";
                continue;
            }
            HitBox target = candidates[0];
            row.box = target.Rect;
            row.client_box = geometry.native_to_client.MapRect(target.Rect);
            row.depth = target.Box.depth;
            row.hovered = target.Box._isHover;
            if (!canAct) { row.reason = "combat_not_actionable"; continue; }
            if (Input.gamepadIsActiveInput) { row.reason = "gamepad_input_active"; continue; }
            if (!target.Eligible || g.tutorial == null || !g.tutorial.WillAllowInputOn(target.Box))
            { row.reason = "input_blocked"; continue; }
            if (card.GetCardIsMovingTooMuchToPlay(g.state))
            { row.reason = "card_animation_pending"; continue; }

            var visible = target.Rect.Intersect(new HandUiRect(0, 0, geometry.native_width, geometry.native_height));
            var pieces = visible == null ? new List<HandUiRect>() : new List<HandUiRect> { visible };
            foreach (HitBox blocker in hits)
            {
                if (!blocker.Eligible || ReferenceEquals(blocker.Box, target.Box) ||
                    (blocker.Box.depth < target.Box.depth) ||
                    (blocker.Box.depth == target.Box.depth && blocker.Index < target.Index)) continue;
                // Hover-only boxes are conservatively treated as blockers too:
                // they can raise the priority threshold in BubbleEvents.
                var next = new List<HandUiRect>();
                foreach (HandUiRect piece in pieces) next.AddRange(piece.Subtract(blocker.Rect));
                pieces = next;
                if (pieces.Count > MaxPieces)
                { pieces.Clear(); row.reason = "complex_overlap"; break; }
            }
            foreach (HandUiRect piece in pieces.OrderByDescending(p => p.w * p.h))
            {
                HandUiRect? inset = piece.Inset(0.5);
                if (inset == null) continue;
                HandUiPoint desired = geometry.native_to_client.Map(inset.Center);
                var client = new HandUiClientPoint((int)Math.Floor(desired.x), (int)Math.Floor(desired.y));
                if (client.x < 0 || client.y < 0 || client.x >= geometry.client_width || client.y >= geometry.client_height) continue;
                HandUiPoint actual = geometry.native_to_client.Inverse(new HandUiPoint(client.x, client.y));
                if (!inset.Contains(actual) || !ReferenceEquals(Winner(hits, actual), target.Box)) continue;
                row.safe_box = inset;
                row.client_safe_box = geometry.native_to_client.MapRect(inset);
                row.target_client = client;
                row.target_native = actual;
                row.available = true;
                row.right_click_available = ReferenceEquals(target.Box.onMouseDownRight, combat) &&
                    (row.flippable == true || row.floppable == true);
                row.reason = null;
                break;
            }
            if (!row.available && row.reason == null) row.reason = "no_uncovered_input_region";
        }
        return frame;
    }

    public static HandUiGeometry Geometry(int clientWidth, int clientHeight, HandUiTransform transform)
    {
        var geometry = new HandUiGeometry { client_width = clientWidth, client_height = clientHeight,
            native_width = G.screenSize.x, native_height = G.screenSize.y, native_to_client = transform };
        geometry.Validate();
        return geometry;
    }

    // Mirror the relevant read-only branch of G.BubbleEvents. In particular,
    // a right-only box can consume left-down selection even if it has no left
    // handler, so both handlers participate in candidate precedence.
    private static Box? Winner(List<HitBox> hits, HandUiPoint point)
    {
        int depth = int.MinValue;
        Box? winner = null;
        foreach (HitBox hit in hits)
        {
            if (!hit.Eligible || hit.Box.depth < depth || !hit.Rect.Contains(point)) continue;
            if (hit.Box._isHover_listen) depth = hit.Box.depth;
            if (hit.Box.onMouseDown != null || hit.Box.onMouseDownRight != null)
            { depth = hit.Box.depth; winner = hit.Box; }
        }
        return winner;
    }

    private sealed record HitBox(int Index, Box Box, HandUiRect Rect, bool FocusAllowed)
    {
        public bool Eligible => FocusAllowed && Box.key.HasValue && !Box.noInput && Rect.w > 0 && Rect.h > 0 &&
            (Box.onMouseDown != null || Box.onMouseDownRight != null || Box._isHover_listen);
    }
}

internal class HandUiGeometry
{
    public int v { get; init; } = 1;
    public string coordinate_space { get; init; } = "native_ui";
    public double native_width { get; init; } = 480;
    public double native_height { get; init; } = 270;
    public int client_width { get; init; }
    public int client_height { get; init; }
    public HandUiTransform native_to_client { get; init; } = new(1, 0, 0, 1, 0, 0);
    public void Validate()
    {
        if (native_width != 480 || native_height != 270 || client_width < 1 || client_height < 1 ||
            client_width > 16384 || client_height > 16384) throw new InvalidOperationException("Unsupported UI/client geometry.");
        native_to_client.Validate();
    }
}

internal sealed class HandUiFrame : HandUiGeometry
{
    public List<HandUiCard> cards { get; } = new();
    public HandUiFrame(HandUiGeometry geometry)
    {
        native_width = geometry.native_width; native_height = geometry.native_height;
        client_width = geometry.client_width; client_height = geometry.client_height;
        native_to_client = geometry.native_to_client;
    }
}

internal sealed class HandUiCard
{
    public int hand_index { get; init; }
    public int card_id { get; init; }
    public string key { get; init; } = "";
    public bool? flippable { get; set; }
    public bool? floppable { get; set; }
    public bool flipped { get; init; }
    public bool available { get; set; }
    public bool right_click_available { get; set; }
    public string? reason { get; set; }
    public HandUiRect? box { get; set; }
    public HandUiRect? safe_box { get; set; }
    public HandUiRect? client_box { get; set; }
    public HandUiRect? client_safe_box { get; set; }
    public HandUiClientPoint? target_client { get; set; }
    public HandUiPoint? target_native { get; set; }
    public int depth { get; set; }
    public bool hovered { get; set; }
}

internal sealed record HandUiPoint(double x, double y);
internal sealed record HandUiClientPoint(int x, int y);
internal sealed record HandUiTransform(double m11, double m12, double m21, double m22, double tx, double ty)
{
    public void Validate()
    {
        if (!new[] { m11, m12, m21, m22, tx, ty }.All(double.IsFinite) || m11 <= 0 || m22 <= 0 ||
            Math.Abs(m12) > 0.000001 || Math.Abs(m21) > 0.000001)
            throw new InvalidOperationException("Unsupported mouse transform; no guessed target is exported.");
    }
    public HandUiPoint Map(HandUiPoint p) => new(p.x * m11 + p.y * m21 + tx, p.x * m12 + p.y * m22 + ty);
    public HandUiPoint Inverse(HandUiPoint p)
    {
        double det = m11 * m22 - m12 * m21;
        return new(((p.x - tx) * m22 - (p.y - ty) * m21) / det,
            ((p.y - ty) * m11 - (p.x - tx) * m12) / det);
    }
    public HandUiRect MapRect(HandUiRect r)
    {
        HandUiPoint a = Map(new(r.x, r.y)), b = Map(new(r.x + r.w, r.y + r.h));
        return new(a.x, a.y, b.x - a.x, b.y - a.y);
    }
}

internal sealed record HandUiRect(double x, double y, double w, double h)
{
    [JsonIgnore]
    public bool Finite => new[] { x, y, w, h }.All(double.IsFinite);
    [JsonIgnore]
    public HandUiPoint Center => new(x + w / 2, y + h / 2);
    public bool Contains(HandUiPoint p) => p.x >= x && p.y >= y && p.x < x + w && p.y < y + h;
    public HandUiRect? Intersect(HandUiRect other)
    {
        double left = Math.Max(x, other.x), top = Math.Max(y, other.y);
        double right = Math.Min(x + w, other.x + other.w), bottom = Math.Min(y + h, other.y + other.h);
        return right > left && bottom > top ? new(left, top, right - left, bottom - top) : null;
    }
    public HandUiRect? Inset(double amount)
        => w > amount * 2 && h > amount * 2 ? new(x + amount, y + amount, w - amount * 2, h - amount * 2) : null;
    public IEnumerable<HandUiRect> Subtract(HandUiRect other)
    {
        HandUiRect? cut = Intersect(other);
        if (cut == null) { yield return this; yield break; }
        if (cut.x > x) yield return new(x, y, cut.x - x, h);
        if (cut.x + cut.w < x + w) yield return new(cut.x + cut.w, y, x + w - cut.x - cut.w, h);
        if (cut.y > y) yield return new(cut.x, y, cut.w, cut.y - y);
        if (cut.y + cut.h < y + h) yield return new(cut.x, cut.y + cut.h, cut.w, y + h - cut.y - cut.h);
    }
}
