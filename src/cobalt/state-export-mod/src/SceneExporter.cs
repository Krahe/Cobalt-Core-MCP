using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;

namespace HuginStateExport;

/// <summary>Current rendered scene only; never walks scripts or sends game input.</summary>
internal static class SceneExporter
{
    private static long seq;
    private static long lastTick = long.MinValue;
    private static byte[]? lastSemantic;
    private static byte[]? lastAuthority;
    private static byte[]? lastOffer;
    private static MenuProjection.Preview? preview;
    private static long offerOwner, offerEpoch;
    private static long semanticSeq, ownerEpoch, lastAuthorityOwnerEpoch;
    private static RenderStamp? lastObservedStamp;
    private static RenderStamp? renderStart;
    private static RenderStamp? lastPublishedStamp;
    private static readonly FieldInfo? TextCache = typeof(Shout).GetField("_textCache", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    private static readonly FieldInfo? ChoicesCache = typeof(Shout).GetField("_choicesCache", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    private static readonly FieldInfo? BrowseCards = typeof(CardBrowse).GetField("_listCache", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    private static readonly FieldInfo? UpgradeCards = typeof(CardUpgrade).GetField("upgradeCards", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    private static readonly FieldInfo? AdvancedThisFrame = typeof(Dialogue).GetField("alreadyAdvancedThisFrame", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    public static string ScenePath => Path.Combine(Path.GetDirectoryName(Exporter.StatePath) ?? ".", "scene.json");

    public static void Init()
    {
        seq = 0; lastTick = long.MinValue; lastSemantic = null; renderStart = null; lastPublishedStamp = null;
        preview = null; lastOffer = null; offerOwner = offerEpoch = 0;
        lastAuthority = null; semanticSeq = ownerEpoch = lastAuthorityOwnerEpoch = 0; lastObservedStamp = null;
        PublishFailure("render_not_observed");
    }

    // G.Render invokes OnAfterFrame tasks after drawing. A route/line changed by
    // those tasks must not be presented as what the just-finished frame displayed.
    // Prefix/postfix compare identities without advancing or rendering anything.
    public static void OnRenderStarted(G g)
    {
        TutorialProjection.Begin(g);
        CombatSpeech.Begin(g);
        CombatEnvironment.Begin(g);
        renderStart = null;
        try { renderStart = TakeStamp(g); }
        catch (Exception e) { Log.Error("rendered scene prefix", e); }
    }

    // Harmony's outer G.Render finalizer calls this when the original render
    // throws. A previous ready file must not attest a partially drawn frame.
    public static void OnRenderFailed()
    {
        TutorialProjection.Begin(null);
        CombatSpeech.Begin(null);
        CombatEnvironment.Begin(null);
        renderStart = null;
        try { PublishFailure("render_failed"); }
        catch { /* Export failures must never escape back into the game. */ }
    }

    public static void OnRenderedFrame(G g)
    {
        var start = renderStart;
        renderStart = null; // A stamp can attest exactly one render invocation.
        try
        {
            // Invalidation precedes cadence limiting: never leave a recently-ready
            // file behind when this frame cannot establish its route ownership.
            var end = TakeStamp(g);
            if (start == null || !start.Same(end))
            {
                PublishFailure("render_route_changed");
                return;
            }
            if (g.state == null)
            {
                PublishFailure("state_unavailable");
                return;
            }
            long tick = Environment.TickCount64;
            bool changedRouteOrLine = lastPublishedStamp == null || !lastPublishedStamp.Same(end);
            if (lastObservedStamp == null || !lastObservedStamp.Same(end)) ownerEpoch++;
            lastObservedStamp = end;
            // Noncombat projections are checked on EVERY rendered frame. Readiness,
            // blockers or choices can change and return within one heartbeat even
            // when route ownership is unchanged. Disk writes remain cadence-limited
            // for camera-only changes. Combat retains its existing strict contract.
            bool noncombat = g.metaRoute != null || g.tutorial?.item != null ||
                ActiveRoute(g.metaRoute ?? g.state.routeOverride ?? g.state.route) is not Combat;
            if (!noncombat && !changedRouteOrLine && lastTick != long.MinValue && tick - lastTick < Exporter.HeartbeatIntervalMs) return;
            BuildAndPublish(g);
            lastPublishedStamp = end;
        }
        catch (Exception e)
        {
            Log.Error("rendered scene", e);
            PublishFailure(e.GetType().Name);
        }
        finally { TutorialProjection.Begin(null); CombatSpeech.Begin(null); CombatEnvironment.Begin(null); }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void BuildAndPublish(G g)
    {
        var s = g.state;
        if (s == null)
        {
            PublishFailure("state_unavailable");
            return;
        }
        Route? top = ActiveRoute(g.metaRoute ?? s.routeOverride ?? s.route);
        if (top == null)
        {
            PublishFailure("route_unavailable");
            return;
        }
        byte[]? offer = null;
        var payload = new Dictionary<string, object?>();
        if (g.metaRoute != null && !ReferenceEquals(top, g.metaRoute) &&
            !(top is NewRunOptions && g.metaRoute is MainMenu outer && ReferenceEquals(outer.subRoute, top)))
        {
            // MainMenu delegates the entire frame to its subroute. Keep the
            // visible route name but give neither layer any text targets.
            payload["kind"] = "other";
            payload["ready"] = false;
        }
        else if (top is Dialogue && DialogueProjection.TryCapture(g, out var dialogue))
        {
            payload["kind"] = "dialogue";
            payload["ready"] = dialogue.TryGetValue("ready", out var ready) && ready is true;
            payload["dialogue"] = dialogue;
            payload["geometry"] = HandUiProjection.CaptureGeometry(g);
        }
        else if (top is Combat tutorialCombat && g.tutorial?.item != null)
        {
            // A blocking prompt has its own input authority. The underlying
            // hand must never escape as actionable, including the hidden delay.
            var tutorial = TutorialProjection.Capture(g, tutorialCombat);
            payload["kind"] = "tutorial";
            payload["ready"] = tutorial["ready"];
            payload["tutorial"] = tutorial;
            payload["geometry"] = HandUiProjection.CaptureGeometry(g);
        }
        else if (top is Combat c)
        {
            // The production combat renderer pushes this exact owner before its
            // hand. Missing/stale boxes cannot certify a newly switched combat.
            bool rendered = false;
            foreach (var box in g.boxes)
                if (box?.key?.IsKey(UK.combat_root) == true && ReferenceEquals(box.onInputPhase, c))
                    rendered = true;
            if (!rendered)
            {
                PublishFailure("combat_not_rendered");
                return;
            }
            Exporter.OnCombatFrame(c, s);
            payload["kind"] = "combat";
            payload["ready"] = Exporter.Ready && c.routeOverride == null && c.peekRouteOverride == null && !c.eyeballPeek;
            payload["hand_ui"] = HandUiProjection.Capture(g, c);
            var effects = RenderedCardEffects.Capture(g, c.hand);
            payload["card_effects"] = effects;
            payload["rules"] = RuleDefinitions.Build(s, c, effects);
            if (payload["ready"] is true && CombatSpeech.Capture(g) is { Count: > 0 } speech)
                payload["speech"] = speech;
            if (payload["ready"] is true && CombatEnvironment.Capture(g, c) is { } environment)
                payload["environment"] = environment;
            if (payload["ready"] is true && CombatEnvironment.CaptureWalls(g, c) is { } walls)
                payload["walls"] = walls;
            if (payload["ready"] is true && CombatEnvironment.CaptureForcefields(g, c) is { } fields)
                payload["forcefields"] = fields;
            if (payload["ready"] is true)
            {
                if (CombatEnvironment.CaptureComputerTooltip(g, c) is { } tooltip)
                    payload["computer_tooltip"] = tooltip;
                if (CombatEnvironment.CaptureGemini(g, c) is { } gemini)
                    payload["gemini"] = gemini;
                if (CombatEnvironment.CaptureBossRepair(g, c) is { } repair)
                    payload["boss_repair"] = repair;
                var counters = CombatEnvironment.CaptureCounters(g, c);
                if (counters.wheel is int wheel) payload["flywheel_counter"] = wheel;
                if (counters.regenerator is int regen) payload["regenerator_counter"] = regen;
                if (counters.generator is int generator) payload["overclocked_generator_counter"] = generator;
                if (counters.crosslink is int crosslink) payload["crosslink_counter"] = crosslink;
                if (counters.distiller is int distiller) payload["heat_distiller_counter"] = distiller;
                if (counters.overcharger is int overcharger) payload["overcharger_counter"] = overcharger;
                if (counters.drum is int drum) payload["dakka_drum_counter"] = drum;
                if (counters.engines is int engines) payload["dirty_engines_counter"] = engines;
            }
        }
        else if (MapProjection.TryCapture(g, top, out var map))
        {
            payload["kind"] = "map";
            payload["ready"] = map.TryGetValue("ready", out var ready) && ready is true;
            payload["map"] = map;
            payload["geometry"] = HandUiProjection.CaptureGeometry(g);
        }
        else if (MenuProjection.TryCapture(g, top, out var menu))
        {
            payload["kind"] = "menu";
            payload["ready"] = menu.TryGetValue("ready", out var ready) && ready is true;
            payload["menu"] = menu;
            var geometry = HandUiProjection.CaptureGeometry(g);
            payload["geometry"] = geometry;
            if (top is CardReward r && geometry != null &&
                MenuProjection.Offer(g, r, menu, offerOwner == ownerEpoch ? preview : null, out var nextPreview) is { } stable)
            {
                // Compare every rendered frame, including disabled flip
                // intervals. Replacing an owner, losing any target or changing
                // a blocker revokes continuity even on an immediate return.
                offer = JsonSerializer.SerializeToUtf8Bytes(new {
                    menu = stable, geometry.native_width, geometry.native_height,
                    geometry.client_width, geometry.client_height,
                    scale = geometry.native_to_client with { tx = 0, ty = 0 }
                });
                if (lastOffer == null || offerOwner != ownerEpoch ||
                    !offer.AsSpan().SequenceEqual(lastOffer)) offerEpoch++;
                offerOwner = ownerEpoch;
                preview = nextPreview;
                payload["reward_epoch"] = offerEpoch;
            }
        }
        else
        {
            payload["kind"] = "other";
            payload["ready"] = false;
        }
        lastOffer = offer;
        if (offer == null) preview = null;
        payload["route"] = top.GetType().Name;
        // Combat's snapshot is irrelevant to a rendered menu/dialogue. A still
        // changing completed combat must not churn a noncombat receipt's seq.
        payload["combat_state_seq"] = payload["kind"] is "combat" ? Exporter.CurrentSeq : 0;
        Publish(payload);
    }

    private static Route? ActiveRoute(Route? route)
    {
        for (int i = 0; route != null && i < 16; i++)
        {
            Route? next = route switch
            {
                Combat c when !c.eyeballPeek => c.peekRouteOverride ?? c.routeOverride,
                Dialogue d when d.titleCard == null => d.routeOverride,
                MainMenu m => m.subRoute,
                NewRunOptions n => n.subRoute,
                Vault v => v.subRoute,
                CardBrowse b => b.subRoute,
                CardReward r => r.ugpradePreview,
                _ => null
            };
            if (next == null) return route;
            route = next;
        }
        return null;
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static RenderStamp TakeStamp(G g)
    {
        if (g == null) throw new ArgumentNullException(nameof(g));
        var stamp = new RenderStamp();
        stamp.Ref(g); stamp.Ref(g.state); stamp.Ref(g.metaRoute);
        stamp.Ref(DB.currentLocale); stamp.Value(DB.currentLocale?.locale);
        stamp.Value(Input.gamepadIsActiveInput);
        StampTutorial(stamp, g.tutorial);
        stamp.Ref(g.state?.route); stamp.Ref(g.state?.routeOverride);
        Route? route = g.metaRoute ?? g.state?.routeOverride ?? g.state?.route;
        for (int i = 0; route != null && i < 16; i++)
        {
            stamp.Ref(route);
            switch (route)
            {
                case Combat c:
                    stamp.Ref(c.routeOverride); stamp.Ref(c.peekRouteOverride); stamp.Value(c.eyeballPeek);
                    StampCards(stamp, c.hand);
                    route = c.eyeballPeek ? null : c.peekRouteOverride ?? c.routeOverride;
                    break;
                case Dialogue d:
                    stamp.Ref(d.ctx); stamp.Ref(d.bg); stamp.Ref(d.shout); stamp.Value(d.titleCard);
                    stamp.Value(d.ctx?.idx); stamp.Value(d.ctx?.script); stamp.Value(d.ctx?.running);
                    stamp.Ref(d.currentAction); stamp.Ref(d.actionQueue); stamp.Value(d.actionQueue?.Count);
                    if (d.actionQueue != null)
                    {
                        if (d.actionQueue.Count > 2048) throw new InvalidOperationException("Dialogue action queue exceeds supported bound.");
                        foreach (var action in d.actionQueue) stamp.Ref(action);
                    }
                    stamp.Value(d.ctx?.waitTimer); stamp.Value(d.ctx?.waitingForBg);
                    stamp.Value(d.shout?.choiceFunc); stamp.Value(d.shout?.delay <= 0);
                    stamp.Value(AdvancedThisFrame?.GetValue(d));
                    if (d.shout != null)
                    {
                        stamp.Value(d.shout.who);
                        stamp.Value(DialogueProjection.DisplaySpeaker(d.shout.who, g.state));
                        stamp.Value(TextCache?.GetValue(d.shout));
                        var choices = ChoicesCache?.GetValue(d.shout) as List<Choice>;
                        stamp.Ref(choices);
                        if (choices != null)
                            foreach (var choice in choices) { stamp.Ref(choice); stamp.Value(choice?.label); }
                        foreach (var hint in DialogueProjection.ChoicePreviews(g, d, choices)) stamp.Value(hint);
                    }
                    route = d.titleCard == null ? d.routeOverride : null;
                    break;
                case MapRoute m:
                    MapProjection.Stamp(g, m, stamp.Ref, stamp.Value);
                    route = null;
                    break;
                case MainMenu m:
                    MenuProjection.StampTitle(g, m, stamp.Ref, stamp.Value);
                    route = m.subRoute;
                    break;
                case NewRunOptions n:
                    MenuProjection.StampNewRun(g, n, stamp.Ref, stamp.Value);
                    route = n.subRoute;
                    break;
                case ShowCards or RunSummaryRoute or RunSummaryProgress or UnlockedDeck or UnlockedShip:
                    MenuProjection.StampConfirmation(g, route, stamp.Ref, stamp.Value);
                    route = null;
                    break;
                case ShipUpgrades upgrades:
                    MenuProjection.StampShipStatus(g, upgrades, stamp.Ref, stamp.Value);
                    route = null;
                    break;
                case Vault v:
                    VaultProjection.Stamp(g, v, stamp.Ref, stamp.Value);
                    route = v.subRoute;
                    break;
                case CardReward r:
                    stamp.Ref(r.ugpradePreview); stamp.Value(r.takeCardAnimation.HasValue);
                    stamp.Value(r.canSkip); stamp.Value(r.flourishTimer > 0.7);
                    // The native reward timer can change the highlighted
                    // side inside Render before Card.Render. ReadRendered
                    // binds the observed side again at the end of the frame.
                    StampCards(stamp, r.cards, r.GetType() == typeof(CardReward));
                    route = r.ugpradePreview;
                    break;
                case ArtifactReward a:
                    stamp.Ref(a.artifacts); stamp.Value(a.canSkip);
                    if (a.artifacts != null)
                        foreach (var artifact in a.artifacts)
                        {
                            stamp.Ref(artifact);
                            if (artifact != null)
                            {
                                string key = artifact.Key();
                                stamp.Value(Localized("artifact." + key + ".name"));
                                stamp.Value(Localized("artifact." + key + ".desc"));
                            }
                        }
                    route = null;
                    break;
                case CardBrowse b:
                    stamp.Ref(b.subRoute); stamp.Value(b.mode); stamp.Value(b.browseSource);
                    stamp.Ref(b.browseAction); stamp.Value(b.sortMode); stamp.Value(b.scrollTarget);
                    stamp.Value(MenuProjection.TryPickerPrompt(b.browseAction, out string? pickerPrompt, out string? pickerError));
                    stamp.Value(pickerPrompt); stamp.Value(pickerError);
                    StampCards(stamp, BrowseCards?.GetValue(b) as List<Card>);
                    route = b.subRoute;
                    break;
                case CardUpgrade u:
                    stamp.Ref(u.cardCopy); stamp.Value(u.isPreview); stamp.Value(u.isCodex);
                    stamp.Value(u.animationTimer.HasValue); stamp.Value(u.chosenCardIdx);
                    StampCards(stamp, UpgradeCards?.GetValue(u) as List<Card>);
                    route = null;
                    break;
                case ConfirmCard c:
                    stamp.Value(c.cardId); stamp.Value(c.deleteAnimationTimer.HasValue);
                    // Native ConfirmCard.Render/confirmation selects this known
                    // UUID. Bind its current object too: replacement under the
                    // same UUID must not inherit the old face's remove authority.
                    Card? selected = g.state?.FindCard(c.cardId);
                    stamp.Ref(selected); stamp.Value(selected?.uuid);
                    stamp.Value(selected?.upgrade); stamp.Value(selected?.flipped);
                    route = null;
                    break;
                default: route = null; break;
            }
        }
        return stamp;
    }

    private static void StampTutorial(RenderStamp stamp, Tutorial? tutorial)
    {
        stamp.Ref(tutorial);
        var item = tutorial?.item;
        // Tutorial.OnFrameDone clears the item and Add reconstructs it
        // before Render. Compare the instruction and native input contract.
        stamp.Value(item != null);
        if (item == null) return;
        stamp.Value(item.key); stamp.Value(item.textKeyOverride);
        stamp.Value(Localized("tutorial." + (item.textKeyOverride ?? item.key)));
        stamp.Value(item.dir); stamp.Value(item.align); stamp.Value(item.showStem);
        stamp.Value(item.order); stamp.Value(item.focusSize);
        // Hovering a hand card raises it by two native pixels. The projection
        // verifies the same inner rectangle in the real box on every frame.
        if (item.allowBoxKey?.IsKey(UK.card) != true)
        {
            stamp.Value(item.pos);
            stamp.Value(item.focusPos);
        }

        // UIKey.Equals omits str; stamp its fields rather than that equality.
        stamp.Value(item.allowBoxKey?.k);
        stamp.Value(item.allowBoxKey?.v);
        stamp.Value(item.allowBoxKey?.str);
        stamp.Value(item.allowBtn);
        // Native Tutorial uses these effective states for IsReadyToShow and
        // IsReadyForInput. Its counters also run with no item, and idle time
        // has no effect outside the demo timeout. Those irrelevant threshold
        // crossings must not invalidate an otherwise unchanged rendered scene.
        bool withinIdleWindow = !FeatureFlags.DemoEyecatchTimeout || tutorial!.idleTime < 20;
        stamp.Value(withinIdleWindow && tutorial!.timeShown >= 0.5);
        stamp.Value(withinIdleWindow && tutorial!.timeShown >= 1);
    }

    private static void StampCards(RenderStamp stamp, List<Card>? cards, bool reward = false)
    {
        stamp.Ref(cards);
        if (cards == null) return;
        if (cards.Count > 2048) throw new InvalidOperationException("Rendered card cache exceeds supported bounds.");
        foreach (var card in cards)
        {
            stamp.Ref(card); stamp.Value(card?.uuid); stamp.Value(card?.upgrade);
            if (!reward || !MenuProjection.Cycles(card)) stamp.Value(card?.flipped);
            if (card != null) stamp.Value(Localized("card." + card.Key() + ".name"));
        }
    }

    private static string? Localized(string key)
        => DB.currentLocale?.strings?.TryGetValue(key, out var value) == true ? value : null;

    private sealed class RenderStamp
    {
        private readonly List<(object? value, bool identity)> items = new();
        public void Ref(object? value) => items.Add((value, true));
        public void Value(object? value) => items.Add((value, false));
        public bool Same(RenderStamp other)
        {
            if (items.Count != other.items.Count) return false;
            for (int i = 0; i < items.Count; i++)
            {
                var a = items[i]; var b = other.items[i];
                if (a.identity != b.identity || (a.identity ? !ReferenceEquals(a.value, b.value) : !Equals(a.value, b.value)))
                    return false;
            }
            return true;
        }
    }

    private static void PublishFailure(string error)
    {
        preview = null; lastOffer = null;
        lastPublishedStamp = null;
        lastObservedStamp = null;
        ownerEpoch++;
        try
        {
            Publish(new Dictionary<string, object?> {
                ["kind"] = "other", ["route"] = "unverified", ["ready"] = false,
                ["combat_state_seq"] = 0, ["err_scene"] = error
            });
        }
        catch (Exception e)
        {
            // If replacement fails, try removing the old ready proof. An open
            // external handle may prevent either; reader freshness is the backstop.
            try { File.Delete(ScenePath); } catch { }
            lastSemantic = null;
            Log.Error("scene invalidation", e);
        }
    }

    private static void Publish(Dictionary<string, object?> payload)
    {
        bool noncombat = payload.TryGetValue("kind", out var kind) && kind is "dialogue" or "menu" or "map" or "tutorial";
        byte[]? authority = null;
        long nextAuthority = semanticSeq;
        bool authorityChanged = false;
        if (noncombat)
        {
            // Only the animated camera translation is excluded. Logical hitboxes,
            // dimensions, scale, readiness and visible content stay authoritative.
            // The bridge must still inverse-check its fixed pixel against fresh
            // geometry immediately before button-down.
            var stable = new Dictionary<string, object?>(payload);
            stable.Remove("combat_state_seq");
            stable.Remove("rules"); // Descriptive glossary is not input authority.
            if (stable.TryGetValue("menu", out var menu) && menu is Dictionary<string, object?> items)
            {
                var menuAuthority = new Dictionary<string, object?>(items);
                menuAuthority.Remove("rules");
                stable["menu"] = menuAuthority;
            }
            if (stable.TryGetValue("geometry", out var geometry) && geometry is HandUiGeometry ui)
                stable["geometry"] = new HandUiGeometry {
                    native_width = ui.native_width, native_height = ui.native_height,
                    client_width = ui.client_width, client_height = ui.client_height,
                    native_to_client = ui.native_to_client with { tx = 0, ty = 0 }
                };
            authority = JsonSerializer.SerializeToUtf8Bytes(stable);
            authorityChanged = lastAuthority == null || lastAuthorityOwnerEpoch != ownerEpoch ||
                !authority.AsSpan().SequenceEqual(lastAuthority);
            if (authorityChanged) nextAuthority++;
            payload["semantic_v"] = 1;
            payload["semantic_seq"] = nextAuthority;
        }
        byte[] semantic = JsonSerializer.SerializeToUtf8Bytes(payload);
        long next = lastSemantic == null || !semantic.AsSpan().SequenceEqual(lastSemantic) ? seq + 1 : seq;
        long tick = Environment.TickCount64;
        if (((noncombat && !authorityChanged) || (!noncombat && next == seq)) &&
            lastTick != long.MinValue && tick - lastTick < Exporter.HeartbeatIntervalMs) return;
        var envelope = new Dictionary<string, object?>(payload) {
            ["v"] = 1, ["producer_pid"] = Exporter.ProducerPid,
            ["session_id"] = Exporter.SessionId, ["seq"] = next,
            ["ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()
        };
        byte[] bytes = JsonSerializer.SerializeToUtf8Bytes(envelope);
        // Preserve the combat scene if optional descriptions would push the
        // normally valid export over the reader's maximum payload size.
        if (bytes.Length > 65536 && (payload.Remove("boss_repair") || payload.Remove("gemini") ||
            payload.Remove("dirty_engines_counter") ||
            payload.Remove("dakka_drum_counter") ||
            payload.Remove("overcharger_counter") || payload.Remove("heat_distiller_counter") || payload.Remove("crosslink_counter") ||
            payload.Remove("overclocked_generator_counter") || payload.Remove("computer_tooltip") ||
            payload.Remove("regenerator_counter") || payload.Remove("flywheel_counter") ||
            payload.Remove("speech") || payload.Remove("environment") || payload.Remove("forcefields") ||
            payload.Remove("walls")))
        {
            Publish(payload);
            return;
        }
        if (bytes.Length > 65536) throw new IOException("Rendered scene exceeds reader bound.");
        Exporter.AtomicWrite(ScenePath, bytes);
        seq = next;
        lastSemantic = semantic;
        lastTick = tick;
        if (noncombat)
        {
            semanticSeq = nextAuthority;
            lastAuthority = authority;
            lastAuthorityOwnerEpoch = ownerEpoch;
        }
        // Even one frame of missing or obscured controls revokes the prior
        // receipt. An identical title returning needs a new semantic sequence.
        else if (kind is "other") lastAuthority = null;
    }
}
