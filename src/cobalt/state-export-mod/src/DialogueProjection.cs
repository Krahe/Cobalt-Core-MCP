using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.Json.Serialization;
using daisyowl.text;

namespace HuginStateExport;

/// <summary>
/// Read-only projection of the CURRENT, rendered Dialogue. Call after G.Render on
/// the game thread, while g.boxes still describes that frame. This never executes
/// a script, fetches a story node, builds choices or invokes a dialogue action.
///
/// Output is flat {kind, route, ready, reason?, speaker?, text?, complete?, choices,
/// next_rect?, auto_next, auto_next_reason?, next_target?, next_safe_rect?,
/// screen_width, screen_height}. Rectangles are [x,y,w,h] in the game's
/// logical render space (usually 480x270), never physical/client/image pixels.
/// A not-ready result deliberately omits unrevealed line text and unseen labels.
/// </summary>
internal static class DialogueProjection
{
    private const int MaxBoxes = 4096;
    private const int MaxPieces = 512;
    private static readonly FieldInfo? TextCache = PrivateField(typeof(Shout), "_textCache");
    private static readonly FieldInfo? TextLocale = PrivateField(typeof(Shout), "_lastLocaleText");
    private static readonly FieldInfo? ChoicesCache = PrivateField(typeof(Shout), "_choicesCache");
    private static readonly FieldInfo? ChoicesLocale = PrivateField(typeof(Shout), "_lastLocaleChoices");
    private static readonly FieldInfo? ChoiceTimer = PrivateField(typeof(Dialogue), "timerSinceChoicesShown");
    private static readonly FieldInfo? AdvancedThisFrame = PrivateField(typeof(Dialogue), "alreadyAdvancedThisFrame");

    /// <returns>false when no currently displayed dialogue route can be found.</returns>
    public static bool TryCapture(G g, out Dictionary<string, object?> snapshot)
    {
        snapshot = new Dictionary<string, object?>();
        try
        {
            if (!Capture(g, out snapshot)) return false;
            if (g?.state?.route is Dialogue owner && g.state.routeOverride == null && owner.routeOverride == null)
            {
                // The same unlabeled portrait appears on several backgrounds.
                // Describe it without guessing the speaker's identity.
                if (owner.shout?.who == "void" && snapshot.TryGetValue("ready", out var ready) && ready is true)
                    snapshot["portrait"] = "fractured";
                try { DialogueGifts.Attach(g.state, owner, snapshot); }
                catch { /* A missing optional deck notice cannot block a line. */ }
            }
            return true;
        }
        catch (Exception e)
        {
            // The integration may log err_dialogue; no exception or speculative line
            // text escapes the projection, including JIT failures after game drift.
            snapshot = new Dictionary<string, object?>
            {
                ["kind"] = "dialogue", ["route"] = "Dialogue", ["ready"] = false,
                ["reason"] = "dialogue_projection_unavailable", ["err_dialogue"] = e.GetType().Name,
                ["auto_next"] = false, ["auto_next_reason"] = "dialogue_projection_unavailable"
            };
            return true;
        }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static bool Capture(G g, out Dictionary<string, object?> snapshot)
    {
        snapshot = new Dictionary<string, object?>();
        if (g == null || g.state == null || g.metaRoute != null) return false;
        var dialogue = FindDialogue(g.state.routeOverride ?? g.state.route);
        if (dialogue == null) return false;

        snapshot = new Dictionary<string, object?>
        {
            ["kind"] = "dialogue", ["route"] = dialogue.GetType().Name,
            ["ready"] = false, ["choices"] = new List<Dictionary<string, object?>>(),
            ["auto_next"] = false, ["auto_next_reason"] = "not_ready",
            ["screen_width"] = G.screenSize.x, ["screen_height"] = G.screenSize.y
        };
        if (dialogue.titleCard != null)
        {
            // No input box proves that this title was rendered in the current
            // frame. Leave noninteractive titles to image observation.
            return NotReady(snapshot, "title_card");
        }
        if (dialogue.routeOverride != null) return NotReady(snapshot, "dialogue_overlay");
        if (!dialogue.IsVisible() || !dialogue.IsTalkingStarted()) return NotReady(snapshot, "dialogue_intro");
        if (dialogue.ctx == null || !dialogue.ctx.running) return NotReady(snapshot, "dialogue_not_running");
        var shout = dialogue.shout;
        if (shout == null) return NotReady(snapshot, "no_current_line");

        // Matching the actual handler owner avoids stale boxes from another route.
        Box? lineBox = null;
        foreach (var box in g.boxes)
            if (box.key?.IsKey(UK.dialogue_box) == true && ReferenceEquals(box.onInputPhase, dialogue))
            {
                if (lineBox != null) return NotReady(snapshot, "ambiguous_dialogue_box");
                lineBox = box;
            }
        if (lineBox == null || !FullyVisible(lineBox.rect)) return NotReady(snapshot, "line_not_rendered");

        string? locale = DB.currentLocale?.locale;
        if (locale == null || TextCache == null || TextLocale == null) return NotReady(snapshot, "text_cache_unavailable");
        if (TextLocale.GetValue(shout) as string != locale) return NotReady(snapshot, "text_locale_pending");
        if (TextCache.GetValue(shout) is not string text) return NotReady(snapshot, "text_not_rendered");
        // IsDonePrinting uses strict >, not >=. At exactly Length, the next
        // physical click still means "finish printing", rather than Next.
        bool complete = double.IsFinite(shout.progress) && shout.progress > TextParser.GetTextWithoutTags(text).Length;
        snapshot["complete"] = complete;
        if (!complete) return NotReady(snapshot, "line_printing");
        snapshot["speaker"] = DisplaySpeaker(shout.who, g.state);
        snapshot["text"] = VisibleText(text);

        bool inputIdle = dialogue.currentAction == null && dialogue.actionQueue.Count == 0
            && dialogue.ctx.waitTimer == null && !dialogue.ctx.waitingForBg && shout.delay <= 0;
        if (!inputIdle) return NotReady(snapshot, "dialogue_busy");
        if (AdvancedThisFrame?.GetValue(dialogue) is not bool advanced) return NotReady(snapshot, "input_state_unavailable");
        if (advanced) return NotReady(snapshot, "already_advanced_this_frame");
        if (lineBox.noInput || !TutorialAllows(g, lineBox)) return NotReady(snapshot, "dialogue_input_blocked");

        if (shout.choiceFunc == null)
        {
            if (!ReferenceEquals(lineBox.onMouseDown, dialogue)) return NotReady(snapshot, "next_input_unavailable");
            snapshot["next_rect"] = RectArray(lineBox.rect);
            snapshot["ready"] = true;
            AttestAutoNext(g, dialogue, lineBox, snapshot);
            return true;
        }

        // Even one native story choice belongs to the player. It is never an
        // automatic Next, regardless of how many choices happen to be enabled.
        snapshot["auto_next_reason"] = "choice_present";
        if (g.boxes.Count > MaxBoxes) return NotReady(snapshot, "choice_input_bounds");

        // GetChoices(g) can run arbitrary Choice.BuildChoices callbacks and mutate
        // cached action objects. Read only the cache that the game already rendered.
        if (ChoicesCache == null || ChoicesLocale == null || ChoiceTimer == null)
            return NotReady(snapshot, "choice_cache_unavailable");
        if (ChoicesLocale.GetValue(shout) as string != locale)
            return NotReady(snapshot, "choice_locale_pending");
        if (ChoicesCache.GetValue(shout) is not List<Choice> choices)
            return NotReady(snapshot, "choices_not_rendered");
        if (choices.Count > 128) return NotReady(snapshot, "choice_input_bounds");

        var visibleChoices = (List<Dictionary<string, object?>>)snapshot["choices"]!;
        bool mousePriorityKnown = !Input.gamepadIsActiveInput && g.tutorial != null && g.lastFrameHoverListeners != null;
        bool allUsable = choices.Count > 0;
        bool nativeHover = true;
        for (int i = 0; i < choices.Count; i++)
        {
            Box? choiceBox = null;
            foreach (var box in g.boxes)
                if (box.key?.IsKey(UK.dialogue_choice, i) == true && ReferenceEquals(box.onMouseDown, dialogue))
                {
                    if (choiceBox != null) { choiceBox = null; break; }
                    choiceBox = box;
                }
            if (choiceBox == null || !FullyVisible(choiceBox.rect) || choices[i].label == null)
            {
                allUsable = false;
                continue; // Do not expose labels without proof they were displayed.
            }
            bool enabled = mousePriorityKnown && !choiceBox.noInput && TutorialAllows(g, choiceBox);
            nativeHover &= choiceBox._isHover_listen && choiceBox.depth == 0 && choiceBox.rect.w == 170 &&
                choiceBox.onMouseDownRight == null && choiceBox.key?.str == null;
            Rect region = choiceBox.rect;
            if (enabled)
            {
                // A semantic choice ID attests the actual native mouse winner,
                // including unrelated right-only and cached-hover blockers.
                // Keep the visible cached label/index, but authorize only an
                // uncovered interior of THIS rendered choice box.
                Rect? safe = SafeRegion(g, choiceBox);
                if (safe == null) enabled = false;
                else region = safe.Value;
            }
            visibleChoices.Add(new Dictionary<string, object?>
            {
                ["index"] = i, ["label"] = VisibleText(choices[i].label!),
                ["rect"] = RectArray(region), ["enabled"] = enabled
            });
            allUsable &= enabled;
        }
        if (!allUsable) return NotReady(snapshot, "choice_input_unavailable");
        if (ChoiceTimer.GetValue(dialogue) is not double timer || !double.IsFinite(timer) || timer < 0.5)
            return NotReady(snapshot, "choice_input_delay");
        if (dialogue.bg is BGBootSequence && shout.who == "void")
            snapshot["illustration"] = "fault_screen";
        snapshot["ready"] = true;
        if (nativeHover)
        {
            var previews = ChoicePreviews(g, dialogue, choices);
            if (previews.Length == visibleChoices.Count)
                for (int i = 0; i < previews.Length; i++) visibleChoices[i]["preview"] = previews[i];
        }
        return true;
    }

    internal sealed record Preview(string kind,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? name = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] int? amount = null);

    // Dialogue.DrawChoice uses the cached choices' tooltip actions. Match only
    // complete native sets. Never call a factory, tooltip, Card.Key or renderer,
    // follow a branch, or look at a reward pool. "label" adds no extra text.
    // The render stamp compares these same immutable values across G.Render.
    internal static Preview[] ChoicePreviews(G g, Dialogue dialogue, List<Choice>? choices)
    {
        var none = Array.Empty<Preview>();
        try
        {
            var shout = dialogue.shout;
            if (choices is not { Count: 2 or 3 } || dialogue.GetType() != typeof(Dialogue) ||
                shout?.GetType() != typeof(Shout) || shout.choiceFunc is not string func ||
                func is not (nameof(Events.SashaYouWin) or nameof(Events.SashaYouLose) or
                    nameof(Events.EphemeralCardGift) or nameof(Events.AddScaffold)) ||
                !ReferenceEquals(ChoicesCache?.GetValue(shout), choices) ||
                dialogue.routeOverride != null || dialogue.titleCard != null || g.metaRoute != null ||
                g.tutorial?.item != null || g.state.ship is not { hull: > 0 } ||
                g.state.route is Combat c && (c.otherShip.hull <= 0 || c.otherShip.ai is TheCobaltV2 { specialExplosion: not null }) ||
                FeatureFlags.DisableTooltips || FeatureFlags.LocWithJibberish ||
                DB.currentLocale?.strings is not { } strings ||
                ChoicesLocale?.GetValue(shout) as string != DB.currentLocale.locale ||
                DB.eventChoiceFns?.TryGetValue(func, out var factory) != true ||
                factory?.DeclaringType != typeof(Events) || factory.Name != func || !factory.IsStatic) return none;

            static bool Shown(CardAction? action) => action is
                { disabled: false, omitFromTooltips: false, shardcost: null };
            foreach (var choice in choices)
                if (choice?.GetType() != typeof(Choice) || choice.chance != null ||
                    choice.actionsChance is not { Count: 0 } || choice.actions is not { Count: <= 1 } ||
                    choice.actions.Count == 1 && !Shown(choice.actions[0])) return none;

            bool Label(int i, string key) => strings.TryGetValue(key, out var raw) &&
                raw is { Length: > 0 and <= 8192 } && choices[i].label == raw &&
                !string.IsNullOrWhiteSpace(VisibleText(raw));
            CardAction? Action(int i) => choices[i].actions.Count == 1 ? choices[i].actions[0] : null;
            Preview? Deck(int i, string label, Type type, string kind)
            {
                if (!Label(i, label) || Action(i) is not AAddCard add || add.GetType() != typeof(AAddCard) ||
                    add.destination != CardDestination.Deck || add.amount != 1 || !add.callItTheDeckNotTheDrawPile ||
                    add.showCardTraitTooltips != (type != typeof(SashaSoccerCard)) ||
                    add.card is not Card card || card.GetType() != type || card.upgrade != Upgrade.None ||
                    card.discount != 0 || card.flipped || card.temporaryOverride != null ||
                    card.singleUseOverride != null || card.exhaustOverride != null || card.retainOverride != null ||
                    card.buoyantOverride != null || card.recycleOverride != null || card.unplayableOverride != null ||
                    !strings.TryGetValue("card." + type.Name + ".name", out var raw) ||
                    raw is not { Length: > 0 and <= 512 }) return null;
                var name = VisibleText(raw).Trim();
                if (name.Length is < 1 or > 128) return null;
                foreach (char ch in name)
                    if (char.IsControl(ch) || ch is '<' or '>' or '{' or '}' or '\u2028' or '\u2029') return null;
                return new(kind, name);
            }

            if (func == nameof(Events.EphemeralCardGift) && choices.Count == 3 &&
                Deck(0, "EphemeralCardGift_Healing", typeof(EphemeralRepairs), "repairs") is { } repairs &&
                Deck(1, "EphemeralCardGift_Damage", typeof(EphemeralCannon), "blast") is { } blast &&
                Deck(2, "EphemeralCardGift_Evasion", typeof(EphemeralDodge), "dodge") is { } dodge)
                return new[] { repairs, blast, dodge };
            if (choices.Count != 2) return none;
            if (func == nameof(Events.SashaYouWin) && Label(0, "Sasha_YouWin_Artifact_Label") &&
                Action(0) is AArtifactOffering { amount: 3, limitDeck: null } offer &&
                offer.GetType() == typeof(AArtifactOffering) &&
                Deck(1, "Sasha_YouWin_Ball_Label", typeof(SashaSoccerCard), "orb") is { } ball)
                return new[] { new Preview("artifacts", amount: offer.amount), ball };
            if (Action(1) != null) return none;
            if (func == nameof(Events.SashaYouLose) && Label(1, "Sasha_YouLose_No_Label") &&
                Deck(0, "Sasha_YouLose_Ball_Label", typeof(SashaSoccerCard), "orb") is { } consolation)
                return new[] { consolation, new Preview("label") };
            // AShipUpgrades delegates to AInsertPart, whose tooltip list is empty.
            if (func == nameof(Events.AddScaffold) && Label(1, "AddScaffold_No") &&
                g.state.ship.parts is { Count: > 0 and <= 256 } slots &&
                Label(0, slots.Count % 2 == 0 ? "AddScaffold_Middle" : "AddScaffold_MiddleRight") &&
                Action(0) is AShipUpgrades { actions.Count: 1 } upgrades && upgrades.GetType() == typeof(AShipUpgrades) &&
                upgrades.actions[0] is AInsertPart { targetPlayer: true, centerX: null, part.type: PType.empty } insert &&
                insert.GetType() == typeof(AInsertPart) && Shown(insert) && insert.x == (slots.Count + 1) / 2 &&
                insert.part.GetType() == typeof(Part) && insert.part.skin is "scaffolding" or "scaffolding_boat")
                return new[] { new Preview("label"), new Preview("label") };
        }
        catch { /* Optional preview uncertainty leaves the ordinary hover path intact. */ }
        return none;
    }

    // Dialogue.Render draws the current Shout's non-mini portrait. Mirror
    // Character.GetDisplayName's locale key, including the player's Spike
    // alias. Loc.T can mutate DB.missingStrings, so read the loaded table
    // directly. Never fall back to the internal ID for a masked speaker.
    internal static string DisplaySpeaker(string? who, State? state)
    {
        if (FeatureFlags.LocWithJibberish) return Loc.jibberish;
        if (string.IsNullOrEmpty(who) || who.Length > 512) return "???";
        if (who == "spike")
        {
            who = state?.storyVars?.spikeName switch
            {
                StoryVars.SpikeNames.spike => "spike",
                StoryVars.SpikeNames.george => "george",
                StoryVars.SpikeNames.bramblepelt => "bramblepelt",
                StoryVars.SpikeNames.spiketwo => "spiketwo",
                _ => null
            };
        }
        if (who == null || DB.currentLocale?.strings?.TryGetValue("char." + who, out string? name) != true ||
            name == null || name.Length > 2048) return "???";
        // A blank portrait label is intentional for some speakers.
        string visible = VisibleText(name);
        if (visible.Length > 512) return "???";
        foreach (char c in visible)
            if (char.IsControl(c) || c == '\u2028' || c == '\u2029') return "???";
        return visible;
    }

    private static void AttestAutoNext(G g, Dialogue dialogue, Box lineBox,
        Dictionary<string, object?> snapshot)
    {
        string? reason = null;
        if (dialogue.GetType() != typeof(Dialogue) || dialogue.shout?.GetType() != typeof(Shout))
            reason = "unknown_dialogue_type";
        else if (Input.gamepadIsActiveInput) reason = "gamepad_input_active";
        else if (g.tutorial == null || g.lastFrameHoverListeners == null)
            reason = "input_priority_unavailable";
        else if (g.boxes == null || g.boxes.Count > MaxBoxes) reason = "rendered_input_bounds";
        else if (lineBox.onMouseDownRight != null || !Eligible(g, lineBox) || !TutorialAllows(g, lineBox))
            reason = "next_input_blocked";
        else
        {
            int continuationBoxes = 0;
            foreach (Box box in g.boxes)
            {
                if (box == null) { reason = "rendered_input_unavailable"; break; }
                // Every rendered story-choice box is a handoff, including a
                // disabled or inconsistent lingering choice. Other unrelated
                // UI handlers do not themselves create a story decision.
                if (box.key?.IsKey(UK.dialogue_choice) == true)
                { reason = "choice_input_present"; break; }
                if (box.noInput) continue;
                if (box.key?.IsKey(UK.dialogue_box) == true) continuationBoxes++;
            }
            if (reason == null && continuationBoxes != 1) reason = "ambiguous_next_input";
            if (reason == null)
            {
                Rect? safe = SafeRegion(g, lineBox);
                if (safe == null) reason = "next_input_occluded";
                else
                {
                    Rect region = safe.Value;
                    snapshot["auto_next"] = true;
                    snapshot.Remove("auto_next_reason");
                    snapshot["next_target"] = new[] { region.x + region.w / 2, region.y + region.h / 2 };
                    snapshot["next_safe_rect"] = RectArray(region);
                    return;
                }
            }
        }
        snapshot["auto_next_reason"] = reason ?? "next_input_unavailable";
    }

    private static Rect? SafeRegion(G g, Box target)
    {
        var pieces = new List<Rect> { target.rect };
        int targetIndex = g.boxes.IndexOf(target);
        for (int i = 0; i < g.boxes.Count; i++)
        {
            Box blocker = g.boxes[i];
            if (ReferenceEquals(blocker, target) || !Eligible(g, blocker) ||
                blocker.depth < target.depth || (blocker.depth == target.depth && i < targetIndex)) continue;
            if (!FiniteRect(blocker.rect)) return null;
            var next = new List<Rect>();
            foreach (Rect piece in pieces) Subtract(piece, blocker.rect, next);
            pieces = next;
            if (pieces.Count > MaxPieces) return null;
        }
        pieces.Sort((a, b) => (b.w * b.h).CompareTo(a.w * a.h));
        foreach (Rect piece in pieces)
        {
            // Export the full safe interior as well as its point. Python must
            // inverse-check the actually sampled receipt pixel inside this
            // region after geometry transforms/rounding; no clamping.
            if (piece.w <= 1 || piece.h <= 1) continue;
            var inset = new Rect(piece.x + 0.5, piece.y + 0.5, piece.w - 1, piece.h - 1);
            double x = inset.x + inset.w / 2, y = inset.y + inset.h / 2;
            if (ReferenceEquals(Winner(g, x, y), target)) return inset;
        }
        return null;
    }

    private static void Subtract(Rect source, Rect blocker, List<Rect> output)
    {
        double left = Math.Max(source.x, blocker.x), top = Math.Max(source.y, blocker.y);
        double right = Math.Min(source.x + source.w, blocker.x + blocker.w);
        double bottom = Math.Min(source.y + source.h, blocker.y + blocker.h);
        if (left >= right || top >= bottom) { output.Add(source); return; }
        if (top > source.y) output.Add(new Rect(source.x, source.y, source.w, top - source.y));
        if (bottom < source.y + source.h) output.Add(new Rect(source.x, bottom, source.w, source.y + source.h - bottom));
        if (left > source.x) output.Add(new Rect(source.x, top, left - source.x, bottom - top));
        if (right < source.x + source.w) output.Add(new Rect(right, top, source.x + source.w - right, bottom - top));
    }

    // Match the mouse branch of native G.BubbleEvents: depth then later box
    // order. Right-only and current/cached hover listeners affect priority too.
    private static Box? Winner(G g, double x, double y)
    {
        int depth = int.MinValue;
        Box? winner = null;
        foreach (Box box in g.boxes)
        {
            if (!Eligible(g, box) || box.depth < depth || !Contains(box.rect, x, y)) continue;
            if (HoverListens(g, box)) depth = box.depth;
            if (box.onMouseDown != null || box.onMouseDownRight != null)
            { depth = box.depth; winner = box; }
        }
        return winner;
    }

    private static bool HoverListens(G g, Box box)
        => box._isHover_listen || (box.key.HasValue && g.lastFrameHoverListeners.Contains(box.key.Value));

    private static bool Eligible(G g, Box box)
        => box != null && box.key.HasValue && !box.noInput && g.tutorial != null &&
            g.tutorial.WillAllowFocusOn(box) &&
            (box.onMouseDown != null || box.onMouseDownRight != null || HoverListens(g, box));

    private static bool Contains(Rect rect, double x, double y)
        => x >= rect.x && x < rect.x + rect.w && y >= rect.y && y < rect.y + rect.h;

    private static bool FiniteRect(Rect rect)
        => double.IsFinite(rect.x) && double.IsFinite(rect.y) && double.IsFinite(rect.w) &&
            double.IsFinite(rect.h) && rect.w > 0 && rect.h > 0;

    private static Dialogue? FindDialogue(Route? route)
    {
        // Follow only known render precedence, never arbitrary fields/script nodes.
        // Memories switch State.route directly to Dialogue; wrappers are supported
        // conservatively for present and future callers using the same route types.
        for (int depth = 0; route != null && depth < 8; depth++)
        {
            switch (route)
            {
                case Dialogue d: return d;
                case Combat c: route = c.peekRouteOverride ?? c.routeOverride; break;
                case NewRunOptions n: route = n.subRoute; break;
                case Vault v: route = v.subRoute; break;
                default: return null;
            }
        }
        return null;
    }

    private static bool TutorialAllows(G g, Box box)
        => g.tutorial == null || g.tutorial.WillAllowInputOn(box);

    internal static bool FullyVisible(Rect rect)
        => double.IsFinite(rect.x) && double.IsFinite(rect.y) && double.IsFinite(rect.w) && double.IsFinite(rect.h)
        && rect.w > 0 && rect.h > 0 && rect.x >= 0 && rect.y >= 0
        && rect.x + rect.w <= G.screenSize.x && rect.y + rect.h <= G.screenSize.y;

    private static double[] RectArray(Rect r) => new[] { r.x, r.y, r.w, r.h };

    private static FieldInfo? PrivateField(Type type, string name)
        // Nickel publicizes private game fields before loading the assembly.
        => type.GetField(name, BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);

    private static bool NotReady(Dictionary<string, object?> snapshot, string reason)
    {
        snapshot["reason"] = reason;
        snapshot["auto_next"] = false;
        snapshot["auto_next_reason"] = reason;
        snapshot.Remove("next_target");
        snapshot.Remove("next_safe_rect");
        return true;
    }

    internal static string VisibleText(string text)
    {
        // Draw.Text consumes all angle-bracket tags. Preserve every visible
        // character/line break without exporting the colour/formatting markup.
        var output = new StringBuilder(text.Length);
        bool inTag = false;
        foreach (char ch in text)
        {
            if (ch == '<') { inTag = true; continue; }
            if (ch == '>') { if (inTag) { inTag = false; continue; } }
            if (!inTag) output.Append(ch);
        }
        return output.ToString();
    }
}
