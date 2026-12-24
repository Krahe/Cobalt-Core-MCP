using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text;

namespace HuginStateExport;

/// <summary>
/// Current rendered menu items, never a generated offering/card list. Card face
/// data comes from the same-frame renderer capture. Rectangles are an uncovered
/// native-UI input region, not a guessed fan/grid position.
/// </summary>
internal static partial class MenuProjection
{
    private const int MaxBoxes = 4096, MaxItems = 96, MaxPieces = 512;
    private static readonly FieldInfo? BrowseCache = PrivateField(typeof(CardBrowse), "_listCache");
    private static readonly FieldInfo? BrowseGrid = PrivateField(typeof(CardBrowse), "_uuidToXY");
    private static readonly FieldInfo? UpgradeCache = PrivateField(typeof(CardUpgrade), "upgradeCards");

    public static bool TryCapture(G g, Route route, out Dictionary<string, object?> menu)
        => TryCapture(g, route, card => RenderedCardEffects.ReadRendered(g, card),
            id => RenderedCardEffects.ReadRenderedById(g, id), out menu);

    // Explicit metadata provider is an offline test seam. Production uses only
    // the readback of native Card.Render, never additional GetActions/GetData.
    internal static bool TryCapture(G g, Route route,
        Func<Card, Dictionary<string, object?>?> renderedCard,
        out Dictionary<string, object?> menu)
        => TryCapture(g, route, renderedCard, _ => null, out menu);

    internal static bool TryCapture(G g, Route route,
        Func<Card, Dictionary<string, object?>?> renderedCard,
        Func<int, Dictionary<string, object?>?> renderedById,
        out Dictionary<string, object?> menu)
    {
        menu = new();
        if (route is NewRunOptions run)
        {
            try { return TryNewRun(g, run, menu); }
            catch { menu.Clear(); return false; }
        }
        // G.Render gives the title exclusive ownership through g.metaRoute.
        // Keep every other menu's prohibition on a meta overlay intact.
        if (route is MainMenu title)
        {
            try { return TryTitle(g, title, menu); }
            catch { menu.Clear(); return false; }
        }
        if (route is not CardReward && route is not ArtifactReward &&
            route is not CardBrowse && route is not CardUpgrade && route is not ConfirmCard &&
            route?.GetType() != typeof(Vault) && route?.GetType() != typeof(ShipUpgrades) &&
            !(route?.GetType() == typeof(ShowCards) && ((ShowCards)route).messageKey == "showcards.duped") &&
            route?.GetType() != typeof(RunSummaryRoute) && route?.GetType() != typeof(RunSummaryProgress) &&
            route?.GetType() != typeof(UnlockedDeck) && route?.GetType() != typeof(UnlockedShip)) return false;
        menu = new Dictionary<string, object?> {
            ["kind"] = "menu", ["route"] = route.GetType().Name, ["ready"] = false,
            ["screen_width"] = G.screenSize.x, ["screen_height"] = G.screenSize.y,
            ["items"] = new List<Dictionary<string, object?>>()
        };
        try { return Capture(g, route, renderedCard, renderedById, menu); }
        catch (Exception e)
        {
            // Clear partial results on an invalid/ambiguous projection. An old
            // actionable item must not survive a subsequent failed check.
            menu["items"] = new List<Dictionary<string, object?>>();
            menu.Remove("browse_window");
            menu.Remove("ship_status");
            menu.Remove("shown_cards");
            menu.Remove("run_result");
            menu.Remove("progress");
            menu.Remove("unlocked");
            menu["ready"] = false;
            menu["reason"] = "menu_projection_unavailable";
            menu["err_menu"] = e.GetType().Name;
            return true;
        }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static bool Capture(G g, Route route,
        Func<Card, Dictionary<string, object?>?> renderedCard,
        Func<int, Dictionary<string, object?>?> renderedById, Dictionary<string, object?> menu)
    {
        if (g == null || g.state == null || g.metaRoute != null) return NotReady(menu, "menu_overlay");
        if (g.boxes == null || g.boxes.Count > MaxBoxes) return NotReady(menu, "menu_boxes_unavailable");
        bool owned = g.boxes.Any(b => b != null && (ReferenceEquals(b.onInputPhase, route) ||
            ReferenceEquals(b.onMouseDown, route) || ReferenceEquals(b.onMouseDownRight, route)));
        if (!owned) return NotReady(menu, "menu_not_rendered");
        var items = (List<Dictionary<string, object?>>)menu["items"]!;
        bool canInput = !Input.gamepadIsActiveInput && g.tutorial != null;

        switch (route)
        {
            case ShowCards shown:
            {
                string? title = Localized(shown.messageKey);
                var labels = DuplicatedFaces(g, shown, renderedCard);
                if (!ScreenLabel(title) || labels == null) return NotReady(menu, "duplicated_cards_unavailable");
                if (!AddContinue(UK.shipUpgrades_continue)) return NotReady(menu, "continue_unavailable");
                menu["title"] = title;
                menu["shown_cards"] = labels;
                break;
            }
            case RunSummaryRoute or RunSummaryProgress or UnlockedDeck or UnlockedShip:
            {
                var projection = PostRun(g, route);
                if (projection is not { } screen || !ScreenLabel(screen.title))
                    return NotReady(menu, "post_run_unavailable");
                if (!AddContinue(screen.key)) return NotReady(menu, "continue_unavailable");
                menu["title"] = screen.title;
                menu[screen.field] = screen.data;
                break;
            }
            case ShipUpgrades status:
                // ShipUpgrades.Render draws the status panel well before it
                // draws the button. Timers alone never authorize an input.
                if (!ShipStatusSettled(status)) return NotReady(menu, "ship_status_animation");
                if (g.state.ship is not { isPlayerShip: true } ship || ship.hull < 0 ||
                    ship.hull > ship.hullMax || ship.hullMax is < 1 or > 1000000)
                    return NotReady(menu, "ship_status_unavailable");
                if (!AddContinue(UK.shipUpgrades_continue))
                    return NotReady(menu, "ship_status_continue_unavailable");
                menu["title"] = Localized("shipUpgrades.shipStatus") ?? "SHIP STATUS";
                // The settled preview shows the hull bar. Never invoke
                // GetUpgradeText again: AHeal can call arbitrary artifact code.
                menu["ship_status"] = new { hull = ship.hull, hull_max = ship.hullMax };
                break;
            case Vault vault:
                if (!VaultProjection.IsCurrent(g, vault) || vault.subRoute != null)
                    return NotReady(menu, "menu_overlay");
                if (!VaultProjection.Settled(vault)) return NotReady(menu, "vault_intro_animation");
                // Native Vault.Render owns an unkeyed input-phase root even
                // when every memory is locked. Individual stale boxes cannot
                // establish ownership of the newly active Vault instance.
                if (!g.boxes.Any(b => b != null && !b.key.HasValue && ReferenceEquals(b.onInputPhase, vault)))
                    return NotReady(menu, "menu_not_rendered");
                menu["mode"] = "vault";
                var memories = VaultProjection.Memories(g.state);
                foreach (var set in memories)
                    for (int i = 0; i < set.memoryKeys.Count; i++)
                    {
                        var memory = set.memoryKeys[i];
                        Box? box = UniqueBox(g, new UIKey(UK.vault_memory, 0, memory.key));
                        if (box == null || !FullyVisible(box.rect)) continue;
                        if (box.onMouseDown != null && (!memory.unlocked || !ReferenceEquals(box.onMouseDown, vault)))
                            throw new InvalidOperationException("Unexpected Vault memory handler.");
                        // Locked native rows have an empty label and no mouse
                        // handler. Do not expose their story key as a target.
                        if (!memory.unlocked || !ReferenceEquals(box.onMouseDown, vault)) continue;
                        string? label = VaultProjection.MemoryLabel(i);
                        if (label == null) continue;
                        label = Visible(label);
                        if (label.Length == 0) continue;
                        var item = Item(g, vault, box, "memory:" + memory.key, label, canInput);
                        item["deck"] = set.deck.Key();
                        item["character_name"] = DialogueProjection.DisplaySpeaker(set.deck.Key(), g.state);
                        item["memory_index"] = i;
                        item["selectable"] = true;
                        item["seen"] = memory.seen;
                        items.Add(item);
                    }
                AddVaultFinale(g, vault, memories, canInput, items);
                if (VaultProjection.CanContinue(g, vault, memories))
                    AddControl(g, vault, UK.vault_continue, "continue",
                        g.state.route is NewRunOptions ? "uiShared.btnBack" : "uiShared.btnContinue", canInput, items);
                break;
            case CardReward reward:
                if (reward.ugpradePreview != null) return NotReady(menu, "menu_overlay");
                menu["title"] = Localized("cardReward.title");
                canInput &= !reward.takeCardAnimation.HasValue && reward.flourishTimer > 0.7;
                if (reward.cards == null || reward.cards.Count > MaxItems) return NotReady(menu, "menu_items_unavailable");
                menu["skip_prevented"] = !reward.canSkip;
                foreach (Card card in reward.cards)
                {
                    if (Cycles(card) && card.flipAnim > 0) continue; // back only
                    AddCard(g, route, card, new UIKey(UK.card, card.uuid), "card:" + card.uuid,
                        canInput && CardSettled(card), renderedCard, items);
                }
                if (reward.canSkip)
                    AddControl(g, route, UK.cardReward_skip, "skip", "uiShared.btnSkipRewards", canInput, items);
                break;
            case ArtifactReward reward:
                menu["title"] = Localized("artifactReward.title");
                if (reward.artifacts == null || reward.artifacts.Count > MaxItems) return NotReady(menu, "menu_items_unavailable");
                for (int i = 0; i < reward.artifacts.Count; i++)
                {
                    Artifact artifact = reward.artifacts[i];
                    Box? box = UniqueBox(g, new UIKey(UK.artifactReward_artifact, i));
                    if (artifact == null || box == null || !Owns(box, route) || !FullyVisible(box.rect)) continue;
                    string key = artifact.Key();
                    string? label = Localized("artifact." + key + ".name");
                    if (label == null) continue;
                    var item = Item(g, route, box, "artifact:" + i + ":" + key, label, canInput);
                    string? details = Localized("artifact." + key + ".desc");
                    if (details != null)
                    {
                        item["details"] = details;
                        // This is the same pure locale lookup GetLocDesc uses.
                        // The offering is rendered; no claim a tooltip was open.
                        item["details_source"] = "localized_rule";
                    }
                    items.Add(item);
                }
                if (reward.canSkip)
                    AddControl(g, route, UK.artifactReward_skip, "skip", "uiShared.btnSkipRewards", canInput, items);
                break;
            case CardBrowse browse:
                if (browse.subRoute != null) return NotReady(menu, "menu_overlay");
                string? browseTitle = BrowseTitle(browse);
                if (browseTitle != null) menu["title"] = browseTitle;
                menu["mode"] = browse.mode.ToString();
                menu["source"] = browse.browseSource.ToString();
                bool pickerKnown = TryPickerPrompt(browse.browseAction, out string? prompt, out string? promptError);
                if (prompt != null)
                {
                    menu["prompt"] = prompt;
                    menu["prompt_source"] = "localized_rule";
                }
                else if (promptError != null)
                {
                    menu["prompt_source"] = "unavailable";
                    menu["prompt_error"] = promptError;
                }
                // An in-progress scroll changes target geometry between frames.
                canInput &= double.IsFinite(browse.scroll) && double.IsFinite(browse.scrollTarget) &&
                    Math.Abs(browse.scroll - browse.scrollTarget) <= 0.25;
                if (BrowseCache?.GetValue(browse) is not List<Card> cards || cards.Count > 2048)
                    return NotReady(menu, "rendered_card_cache_unavailable");
                // Upgrade and delete filter a copy of _listCache. The native
                // render grid is populated after every filter and sort, before
                // culling. It never supplies click geometry or face data.
                Card[]? grid = RenderedBrowseOrder(browse, cards);
                bool above = false, below = false;
                var positions = new List<int>();
                var ordered = (IReadOnlyList<Card>?)grid ?? cards;
                for (int i = 0; i < ordered.Count; i++)
                {
                    if (items.Count >= MaxItems) throw new InvalidOperationException("Too many rendered menu items.");
                    Card card = ordered[i];
                    int before = items.Count;
                    bool pick = browse.mode != CardBrowse.Mode.Browse || browse.browseAction != null;
                    Box? clipped = AddCard(g, route, card, new UIKey(UK.card, card.uuid), "card:" + card.uuid,
                        canInput && pick && pickerKnown, renderedCard, items);
                    if (items.Count > before) positions.Add(i + 1);
                    if (clipped != null && double.IsFinite(clipped.rect.y) &&
                        FullyVisible(new Rect(clipped.rect.x, 0, clipped.rect.w, clipped.rect.h)))
                    {
                        above |= clipped.rect.y < 0;
                        below |= clipped.rect.y + clipped.rect.h > G.screenSize.y;
                    }
                }
                if (canInput && grid != null)
                {
                    var window = new Dictionary<string, object?> {
                        ["total"] = grid.Length, ["above"] = above, ["below"] = below
                    };
                    // Only count faces AddCard actually exported. A missed
                    // face in the middle must leave a gap in the positions.
                    if (positions.Count > 0 && !(above && positions[0] == 1) &&
                        !(below && positions[^1] == grid.Length))
                    {
                        window["positions"] = positions;
                        if (SecondDrawPick(g.state, browse, grid, items, positions) &&
                            positions[0] == 1 && browse.scroll == 0 && browse.scrollTarget == 0)
                            window["second_pick_at_top"] = true;
                    }
                    menu["browse_window"] = window;
                }
                AddControl(g, route, UK.cardbrowse_back, "back", "uiShared.btnBack", canInput, items);
                AddControl(g, route, UK.cardbrowse_cancel, "cancel", "uiShared.btnCancel", canInput, items);
                foreach (CardBrowse.SortMode sort in CardBrowse.enabledSortModes)
                    AddControl(g, route, new UIKey(UK.cardbrowse_sort, (int)sort), "sort:" + (int)sort,
                        "cardBrowse.sort." + sort.ToString().ToLowerInvariant(), canInput, items);
                break;
            case CardUpgrade upgrade:
                menu["title"] = Localized(upgrade.isPreview ? "cardUpgrade.titlePreview" : "cardUpgrade.title");
                canInput &= !upgrade.animationTimer.HasValue;
                if (UpgradeCache?.GetValue(upgrade) is not List<Card> upgrades || upgrades.Count > MaxItems)
                    return NotReady(menu, "rendered_upgrade_cache_unavailable");
                for (int i = 0; i < upgrades.Count; i++)
                    AddCard(g, route, upgrades[i], new UIKey(UK.card_upgrade, i),
                        "upgrade:" + i + ":" + upgrades[i].uuid,
                        canInput && !upgrade.isPreview && CardSettled(upgrades[i]), renderedCard, items);
                AddControl(g, route, UK.upgradeCard_cancel, "cancel",
                    upgrade.isPreview ? "uiShared.btnBack" : "uiShared.btnCancel", canInput, items);
                break;
            case ConfirmCard confirm:
                menu["title"] = Localized("confirmCard.reallyRemoveCard");
                canInput &= !confirm.deleteAnimationTimer.HasValue;
                Box? preview = UniqueBox(g, new UIKey(UK.card, confirm.cardId));
                var previewFace = renderedById(confirm.cardId);
                if (preview != null && FullyVisible(preview.rect) && previewFace != null)
                    AddFace(g, route, preview, "card:" + confirm.cardId, confirm.cardId, false, previewFace, items);
                AddControl(g, route, UK.cardRemove_no, "cancel", "confirmCard.cancel", canInput, items);
                bool knownCard = items.Any(i => i.TryGetValue("card_id", out var value) && value is int id && id == confirm.cardId);
                AddControl(g, route, UK.cardRemove_yes, "remove", "confirmCard.remove", canInput && knownCard, items);
                break;
        }
        if (items.Count > MaxItems) throw new InvalidOperationException("Too many rendered menu items.");
        if (items.Select(i => (string)i["id"]!).Distinct().Count() != items.Count)
            throw new InvalidOperationException("Duplicate rendered menu identity.");
        // Never let another card in the offer authorize a partial preview.
        menu["ready"] = items.Any(i => i["enabled"] is true) &&
            !(route is CardReward offer && offer.cards.Any(c => Cycles(c) && c.flipAnim > 0));
        if (menu["ready"] is not true) menu["reason"] = "menu_input_unavailable";
        // Already-visible faces only. Optional descriptions never enable a
        // menu item or invoke card/tooltips to manufacture hidden rules.
        menu["rules"] = RuleDefinitions.Build(g.state, renderedFaces: items);
        return true;

        bool AddContinue(UK key)
        {
            AddControl(g, route, key, "continue", "uiShared.btnContinue", canInput, items);
            if (items.Count == 1 && items[0]["enabled"] is true) return true;
            items.Clear();
            return false;
        }
    }

    // CardSelectDuplicate puts the new objects in the deck, then ShowCards
    // renders those cards without selecting handlers. Publish only the faces
    // we actually saw. The one active control belongs to the route.
    private static string[]? DuplicatedFaces(G g, ShowCards shown,
        Func<Card, Dictionary<string, object?>?> renderedCard)
    {
        if (shown.messageKey != "showcards.duped" || shown.cardIds is not { Count: >= 1 and <= 8 } ||
            g.state.deck is not { Count: <= 4096 } || shown.cardIds.Distinct().Count() != shown.cardIds.Count)
            return null;
        var labels = new List<string>();
        foreach (int id in shown.cardIds)
        {
            Card? card = g.state.FindCard(id);
            var box = UniqueBox(g, new UIKey(UK.card, id));
            if (card == null || !CardSettled(card) || box == null || !FullyVisible(box.rect) ||
                renderedCard(card) is not { } face || InvariantCardBody(face, box, false) == null ||
                !face.TryGetValue("card_id", out var identity) || identity is not int observed || observed != id ||
                !face.TryGetValue("name", out var raw) || raw is not string name) return null;
            var suffix = face.TryGetValue("up", out var upgrade) ? upgrade as string : "";
            if (suffix != (card.upgrade == Upgrade.None ? "" : card.upgrade.ToString())) return null;
            string label = Visible(name).Trim();
            if (label.Length == 0) return null;
            if (suffix.Length > 0) label += " " + suffix;
            if (!ScreenLabel(label)) return null;
            labels.Add(label);
        }
        return labels.ToArray();
    }

    private static bool ScreenLabel(string? label) =>
        !string.IsNullOrWhiteSpace(label) && label.Length <= 128 &&
        !label.Any(c => char.IsControl(c) || c == '\u2028' || c == '\u2029');

    // 1.2.9 MainMenu.Render picks both labels from the current storyVars,
    // including the temporary instance when one is active. State.Save silently
    // skips a missing slot. Bind the slot locally, never include it in a scene.
    internal static void StampTitle(G g, MainMenu title, Action<object?> reference, Action<object?> value)
    {
        if (title.subRoute != null || !ReferenceEquals(g.metaRoute, title)) return;
        var vars = g.state?.storyVars;
        reference(vars); value(vars?.hasStartedGame);
        reference(g.settings); value(g.settings?.saveSlot); value(g.state?.slot);
        if (g.state?.route is Combat combat)
        {
            reference(combat.routeOverride); reference(combat.peekRouteOverride);
        }
        value(TitleBackground(g.state?.route, reference));
        value(title.abandonTimer.HasValue); value(Input.ctrl);
        value(FeatureFlags.Demo); value(FeatureFlags.NX); value(FeatureFlags.Debug);
        value(FeatureFlags.LocWithJibberish);
        bool started = vars?.hasStartedGame == true;
        value(Localized(started ? "mainMenu.continue" : "mainMenu.play"));
        if (started) value(Localized("mainMenu.saveAndExit"));
    }

    private static bool TryTitle(G g, MainMenu title, Dictionary<string, object?> menu)
    {
        if (title.GetType() != typeof(MainMenu) || !ReferenceEquals(g?.metaRoute, title) ||
            title.subRoute != null || title.abandonTimer.HasValue ||
            g.state?.storyVars is not { } vars || g.state.routeOverride != null ||
            !TitleBackground(g.state.route) ||
            g.state.slot is not int slot || slot < 0 || g.settings?.saveSlot != slot ||
            FeatureFlags.Demo != null || FeatureFlags.NX || FeatureFlags.Debug || FeatureFlags.LocWithJibberish ||
            Input.gamepadIsActiveInput || Input.ctrl || Input.mouseLeft || Input.mouseRight ||
            g.tutorial is not { item: null } || g.tooltips?.tooltips?.Count > 0 ||
            g.boxes is not { Count: >= 7 and <= 11 } boxes || g.uiStack?.Count != 0) return false;

        // Check the complete native frame, even for controls never exported.
        // G.Push creates UK.global and an unkeyed MainMenu input-phase root.
        // Reject foreign or additional boxes even when away from both targets.
        if (boxes.Any(b => b == null || b.noInput || b.depth != 0 || b.onAfterUI != null || b.onMouseDownRight != null) ||
            boxes[0].key != new UIKey(UK.global) || boxes[0].onInputPhase != null || boxes[0].onMouseDown != null ||
            boxes[1].key.HasValue || !ReferenceEquals(boxes[1].onInputPhase, title) || boxes[1].onMouseDown != null)
            return false;
        bool started = vars.hasStartedGame;
        int i = 2;
        if (!Button(UK.menu_play)) return false;
        if (started && boxes[i].key == UK.menu_abandon && !Button(UK.menu_abandon)) return false;
        if (started && !Button(UK.menu_codex)) return false;
        if (!Button(UK.menu_profile) || !Button(UK.menu_settings) || !Button(UK.menu_quit) ||
            !Button(UK.menu_discord)) return false;
        if (i < boxes.Count && boxes[i].key == UK.menu_riggsplush && !Button(UK.menu_riggsplush)) return false;
        if (i < boxes.Count && (i + 1 != boxes.Count || !ModSettingsButton(boxes[i]))) return false;
        for (int j = 2; j < boxes.Count; j++)
        {
            if (boxes[j].onInputPhase != null || !boxes[j]._isHover_listen || !FullyVisible(boxes[j].rect)) return false;
            for (int k = 2; k < j; k++)
                if (boxes[j].rect.Overlaps(boxes[k].rect)) return false;
        }

        // UK.menu_play closes this menu. UK.menu_quit first saves, then exits.
        // Never promote the initial plain EXIT or expose other title controls.
        var items = new List<Dictionary<string, object?>>();
        AddControl(g, title, UK.menu_play, started ? "title:continue" : "title:play",
            started ? "mainMenu.continue" : "mainMenu.play", true, items);
        if (started) AddControl(g, title, UK.menu_quit, "title:save_exit", "mainMenu.saveAndExit", true, items);
        if (items.Count != (started ? 2 : 1) ||
            items.Any(row => row["enabled"] is not true || !ScreenLabel(row["label"] as string))) return false;
        menu["kind"] = "menu"; menu["route"] = nameof(MainMenu); menu["mode"] = "title";
        menu["screen_width"] = G.screenSize.x; menu["screen_height"] = G.screenSize.y;
        menu["items"] = items; menu["ready"] = true;
        return true;

        bool Button(UK key)
        {
            if (i >= boxes.Count) return false;
            var box = boxes[i++];
            // UIKey == UK alone ignores both the index and string.
            return box.key == new UIKey(key) && ReferenceEquals(box.onMouseDown, title) && box.autoFocus;
        }
    }

    // Nickel.InfoScreens 1.21.3 can install a replacement in G.Render's
    // prefix, even while the bare MainMenu exclusively owns update and draw.
    // G.CloseRoute(title) only clears metaRoute. Never treat the replacement
    // itself as a title or consult its paragraphs, actions or callbacks.
    private static bool TitleBackground(Route? route, Action<object?>? reference = null)
    {
        static bool Native(Route? r) => r != null && r is not (MainMenu or ProfileSelect or Splash) &&
            r.GetType().Assembly == typeof(Route).Assembly;
        bool combat = route is Combat;
        if (route is Combat c)
        {
            if (!Native(c) || c.peekRouteOverride != null && !Native(c.peekRouteOverride)) return false;
            route = c.routeOverride;
            if (route == null) return true;
        }
        if (Native(route)) return true;
        if (route == null) return false;
        Type type = route.GetType();
        if (!type.IsSealed || type.FullName != "Nickel.InfoScreens.InfoScreenReplacementRoute" ||
            type.Assembly.GetName().Name != "Nickel.InfoScreens" ||
            type.Assembly.GetName().Version != new Version(1, 21, 3, 0)) return false;
        // Inspect only the wrapper. Reading fields on BasicInfoScreenRoute
        // itself can initialize its dynamic input key before the first draw.
        if (PrivateField(type, "<Route>k__BackingField")?.GetValue(route) is not Route screen ||
            screen.GetType() != type.Assembly.GetType("Nickel.InfoScreens.BasicInfoScreenRoute") ||
            PrivateField(type, "<OriginalRoute>k__BackingField") is not { } originalField) return false;
        var original = originalField.GetValue(route) as Route;
        reference?.Invoke(screen); reference?.Invoke(original);
        return original == null ? combat : Native(original) && original is not Combat;
    }

    // Nickel 1.21.3 adds one Mod Settings button after MainMenu.Render.
    // Match its assigned runtime key and actual handler, without invoking it,
    // assuming a numeric mod key or granting any input authority to this box.
    private static bool ModSettingsButton(Box box)
    {
        Type? handler = box.onMouseDown?.GetType();
        return !box.autoFocus && handler?.FullName == "Nickel.ModSettings.MouseDownHandler" &&
            handler.Assembly.GetName().Name == "Nickel.ModSettings" &&
            handler.Assembly.GetType("Nickel.ModSettings.ModEntry")?.GetField("ModSettingsButtonKey",
                BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public)?.GetValue(null) is UK key &&
            !Enum.IsDefined(key) && box.key == new UIKey(key);
    }

    // A RunSummaryRoute opened from History has a Back button. Only the
    // end-of-run route itself owns Continue. Omit off-screen headers.
    private static (string title, string field, object data, UK key)? PostRun(G g, Route route)
    {
        if (g.metaRoute != null || g.state?.routeOverride != null || !ReferenceEquals(g.state?.route, route))
            return null;
        State s = g.state!;
        string[] Names(List<Deck> decks) =>
            decks.Select(d => DialogueProjection.DisplaySpeaker(d.Key(), s)).ToArray();
        switch (route)
        {
            case RunSummaryRoute screen:
            {
                var run = screen.runSummary;
                // Native Render asks Vault.GetSlideIn before incrementing.
                if (!double.IsFinite(screen.introAnimTime) || screen.introAnimTime < 0.1 ||
                    screen.scroll != 0 || screen.scrollTarget != 0 || run == null ||
                    !double.IsFinite(run.duration) || run.duration < 0 || run.duration > 31_536_000 ||
                    run.combatTurns < 0 || run.hullDamageTaken < 0 || run.decks is not { Count: >= 1 and <= 3 } ||
                    string.IsNullOrEmpty(run.ship) || run.ship.Length > 128 ||
                    NewRunOptions.difficulties is not { Count: > 0 }) return null;
                var level = NewRunOptions.difficulties.ElementAtOrDefault(run.difficulty) ?? NewRunOptions.difficulties[0];
                var difficulty = Localized(level.locKey);
                var ship = Localized("ship." + run.ship + ".name");
                var crew = Names(run.decks);
                if (!ScreenLabel(difficulty) || !ScreenLabel(ship) || !crew.All(ScreenLabel)) return null;
                string label = run.won ? (Localized("runSummary.victory") ?? "VICTORY")
                                       : (Localized("runSummary.defeat") ?? "DEFEAT");
                return (label, "run_result", new {
                    won = run.won, time = RunSummaryRoute.SecondsToTime(run.duration),
                    combat_turns = run.combatTurns, hull_damage = run.hullDamageTaken, seed = run.seed,
                    ship, difficulty, crew
                }, UK.runSummary_continue);
            }
            case RunSummaryProgress progress:
            {
                if (!double.IsFinite(progress.introAnimTime) || progress.introAnimTime < 0.1 ||
                    s.persistentStoryVars is not { } owned ||
                    owned.cardsOwned is not { Count: <= 32768 } || owned.artifactsOwned is not { Count: <= 32768 } ||
                    owned.visitedNodesCount == null || DB.story?.all is not { Count: <= 32768 } ||
                    DB.releasedCards is not { Count: > 0 } || DB.releasedArtifacts is not { Count: > 0 } ||
                    Progress.allMapEvents is not { Count: > 0 and <= 32768 }) return null;
                // The same read-only membership counts used by Progress.Render.
                // Elite and boss counts are computed by the game but not drawn.
                var memories = VaultProjection.Memories(s).SelectMany(set => set.memoryKeys).ToList();
                if (memories.Count == 0) return null;
                return (Localized("runSummary.progress") ?? "PROGRESS", "progress", new {
                    cards = new[] { owned.GetCardCountForProgress(), DB.releasedCards.Count },
                    artifacts = new[] { owned.GetArtifactCountForProgress(), DB.releasedArtifacts.Count },
                    events = new[] { Progress.allMapEvents.Count(owned.visitedNodesCount.ContainsKey), Progress.allMapEvents.Count },
                    memories = new[] { memories.Count(m => m.unlocked), memories.Count }
                }, UK.runSummary_continue);
            }
            case UnlockedDeck:
            {
                if (s.storyVars?.unlockedCharsToAnnounce is not { Count: >= 1 and <= 7 } decks) return null;
                var names = Names(decks);
                if (!names.All(ScreenLabel)) return null;
                return (Localized("newCharacterUnlocked.title") ?? "UNLOCKED!", "unlocked", names, UK.unlockedDeck_continue);
            }
            case UnlockedShip:
            {
                // The renderer draws only the first pending ship.
                if (s.storyVars?.unlockedShipsToAnnounce is not { Count: > 0 } ships ||
                    !ScreenLabel(ships[0])) return null;
                var ship = Localized("ship." + ships[0] + ".name");
                if (!ScreenLabel(ship)) return null;
                return (Localized("newShipUnlocked.title") ?? "UNLOCKED!", "unlocked", new[] { ship }, UK.postRunRewards_continue);
            }
            default: return null;
        }
    }

    internal static void StampConfirmation(G g, Route route, Action<object?> reference, Action<object?> value)
    {
        value(Localized("uiShared.btnContinue"));
        if (route is ShowCards shown)
        {
            value(shown.messageKey);
            if (shown.messageKey != "showcards.duped") return;
            value(Localized(shown.messageKey));
            reference(shown.cardIds);
            value(shown.cardIds?.Count);
            if (shown.cardIds is not { Count: >= 1 and <= 8 } || g.state?.deck is not { Count: <= 4096 }) return;
            foreach (int id in shown.cardIds)
            {
                var card = g.state.FindCard(id);
                value(id); reference(card); value(card?.uuid); value(card?.upgrade); value(card?.flipped);
                if (card != null) value(Localized("card." + card.Key() + ".name"));
            }
            return;
        }
        if (route is RunSummaryRoute result) reference(result.runSummary);
        // Bound the stamp to the small, visible payload, including localized
        // labels and count pairs. Never snapshot the rest of a save or run.
        var projection = PostRun(g, route);
        value(projection?.title);
        value(projection is { } p ? System.Text.Json.JsonSerializer.Serialize(p.data) : null);
    }

    private static bool ShipStatusSettled(ShipUpgrades upgrades) =>
        double.IsFinite(upgrades.outroTimer) && upgrades.outroTimer >= 0.75 &&
        upgrades.actionQueue is { Count: 0 } && upgrades.currentAction == null;

    internal static void StampShipStatus(G g, ShipUpgrades upgrades, Action<object?> reference, Action<object?> value)
    {
        // The renderer itself applies heals. A transition during rendering
        // invalidates that frame, then a fresh settled frame can certify it.
        value(ShipStatusSettled(upgrades));
        reference(g.state?.ship);
        value(g.state?.ship?.hull); value(g.state?.ship?.hullMax);
        value(g.state?.ship?.isPlayerShip);
        value(Localized("shipUpgrades.shipStatus")); value(Localized("uiShared.btnContinue"));
    }

    // Native 1.2.9 renders a four-column grid. Require a dense permutation
    // of a subset of the source cache. If that evidence is unavailable, keep
    // the visible-box path but omit the denominator and clipping claims.
    private static Card[]? RenderedBrowseOrder(CardBrowse browse, List<Card> cards)
    {
        if (browse.GetType() != typeof(CardBrowse) || browse.browseSource == CardBrowse.Source.Codex ||
            BrowseGrid?.GetValue(browse) is not Dictionary<int, Vec> positions ||
            positions.Count == 0 || positions.Count > cards.Count) return null;
        var ordered = new Card[positions.Count];
        int count = 0;
        foreach (Card card in cards)
        {
            if (!positions.TryGetValue(card.uuid, out Vec cell)) continue;
            if (!(cell.x >= 0 && cell.x < 4 && cell.x == Math.Truncate(cell.x) &&
                  cell.y >= 0 && cell.y < positions.Count && cell.y == Math.Truncate(cell.y))) return null;
            int index = (int)cell.y * 4 + (int)cell.x;
            if (index >= ordered.Length || ordered[index] != null) return null;
            ordered[index] = card;
            count++;
        }
        return count == ordered.Length ? ordered : null;
    }

    // Native 1.2.9 Selective Memory A creates two different draw-pile
    // pickers with the played card's filterUUID. OnPickCardAction writes
    // selectedCard to the first action before it moves that object to hand.
    // Keep only a comparison witness per combat, never targets or geometry.
    private sealed record DrawPick(WeakReference<CardBrowse> Owner, CardAction Action, Card Source,
        int Turn, int Played, int Total, Card[] Choices, Card? PreviousChoice);
    private static readonly ConditionalWeakTable<Combat, DrawPick> DrawPicks = new();

    private static bool SecondDrawPick(State state, CardBrowse browse, Card[] grid,
        List<Dictionary<string, object?>> items, List<int> positions)
    {
        if (browse.mode != CardBrowse.Mode.Browse || browse.browseSource != CardBrowse.Source.DrawPile ||
            browse.browseAction?.GetType() != typeof(ChooseCardToPutInHand) || browse.browseAction.selectedCard != null ||
            browse.filterUUID is not int id || state.routeOverride != null || state.route is not Combat combat ||
            !ReferenceEquals(combat.routeOverride, browse) || combat.peekRouteOverride != null || combat.eyeballPeek ||
            combat.exhausted is not { Count: <= 2048 } || combat.hand is not { Count: <= 2048 } ||
            combat.exhausted.Find(c => c?.uuid == id) is not SelectiveMemory source ||
            source.GetType() != typeof(SelectiveMemory) || source.upgrade != Upgrade.A) return false;

        Card[] choices = positions.Where((_, i) => items[i]["enabled"] is true).Select(p => grid[p - 1]).ToArray();
        if (choices.Length == 0) return false;
        Card? previous = null;
        if (DrawPicks.TryGetValue(combat, out var prior) && ReferenceEquals(source, prior.Source) &&
            prior.Turn == combat.turn && prior.Played == combat.cardsPlayedThisTurn)
        {
            prior.Owner.TryGetTarget(out var owner);
            if (ReferenceEquals(owner, browse) && ReferenceEquals(prior.Action, browse.browseAction) &&
                prior.Total == grid.Length)
                previous = prior.PreviousChoice; // same settled picker on a subsequent frame
            else if (!ReferenceEquals(owner, browse) && !ReferenceEquals(prior.Action, browse.browseAction) &&
                prior.PreviousChoice == null && prior.Total == grid.Length + 1 &&
                prior.Action.selectedCard is Card selected && prior.Choices.Any(c => ReferenceEquals(c, selected)))
                previous = selected;
        }
        DrawPicks.Remove(combat);
        DrawPicks.Add(combat, new DrawPick(new(browse), browse.browseAction, source, combat.turn,
            combat.cardsPlayedThisTurn, grid.Length, choices, previous));
        return previous != null && combat.hand.Exists(c => ReferenceEquals(c, previous)) &&
            !grid.Any(c => c.uuid == previous.uuid);
    }

    // The only returned box is an owned clipped CardBrowse box. Its geometry
    // is descriptive only and is never added to the selectable item list.
    private static Box? AddCard(G g, Route route, Card card, UIKey key, string id, bool canInput,
        Func<Card, Dictionary<string, object?>?> read, List<Dictionary<string, object?>> items)
    {
        if (card == null) throw new InvalidOperationException("Missing menu card.");
        Box? box = UniqueBox(g, key);
        if (box == null) return null;
        // Upgrade previews deliberately render a visible face without handlers;
        // current-frame card capture plus the route's own root box certifies it.
        if (route is not CardUpgrade && !Owns(box, route)) return null;
        if (!FullyVisible(box.rect)) return route is CardBrowse ? box : null;
        Dictionary<string, object?>? face = read(card);
        if (face == null) return null;
        AddFace(g, route, box, id, card.uuid, canInput, face, items);
        return null;
    }

    private static void AddFace(G g, Route route, Box box, string id, int cardId, bool canInput,
        Dictionary<string, object?> face, List<Dictionary<string, object?>> items)
    {
        if (!face.TryGetValue("card_id", out var identity) || identity is not int observedId || observedId != cardId ||
            !face.TryGetValue("name", out var n) || n is not string name || name.Length == 0) return;
        string label = Visible(name);
        if (face.TryGetValue("up", out var upgrade) && upgrade is string up && up.Length > 0) label += " " + up;
        HandUiRect? body = InvariantCardBody(face, box, route is CardReward && face.TryGetValue("floppable", out var dual) && dual is true);
        if (body == null) return; // Never guess a card's native render position.
        var item = Item(g, route, box, id, label, canInput, body);
        item["card_id"] = cardId;
        foreach (string field in new[] { "card_deck", "cost", "f", "flipped", "flippable", "floppable", "up", "effects", "effects_source", "effects_complete", "effects_error", "desc_truncated", "spawns", "catches", "radio_control" })
            if (face.TryGetValue(field, out var value)) item[field] = value;
        if (face.TryGetValue("desc", out var d) && d is string desc && desc.Length > 0)
        { item["details"] = Visible(desc); item["details_source"] = "rendered"; }
        items.Add(item);
    }

    private static void AddControl(G g, Route route, UIKey key, string id, string locKey, bool canInput,
        List<Dictionary<string, object?>> items)
    {
        Box? box = UniqueBox(g, key);
        if (box == null || !Owns(box, route) || !FullyVisible(box.rect)) return;
        string? label = Localized(locKey);
        if (label != null) items.Add(Item(g, route, box, id, label, canInput));
    }

    private static void AddVaultFinale(G g, Vault vault, List<Vault.MemorySet> memories, bool canInput,
        List<Dictionary<string, object?>> items)
    {
        Box? box = UniqueBox(g, new UIKey(UK.vault_memory, 0, VaultProjection.FinaleKey));
        if (box == null || !FullyVisible(box.rect)) return;
        bool unlocked = VaultProjection.CanFinale(memories);
        if (box.onMouseDown != null && (!unlocked || !ReferenceEquals(box.onMouseDown, vault)))
            throw new InvalidOperationException("Unexpected Vault finale handler.");
        if (!unlocked || !ReferenceEquals(box.onMouseDown, vault)) return;
        string? label = Localized("vault.finaleButton");
        if (label != null)
        {
            var item = Item(g, vault, box, "memory:" + VaultProjection.FinaleKey, label, canInput);
            item["selectable"] = true;
            items.Add(item);
        }
    }

    private static Dictionary<string, object?> Item(G g, Route route, Box box, string id, string label, bool canInput,
        HandUiRect? inputRegion = null)
    {
        Rect region = inputRegion == null ? box.rect : new Rect(inputRegion.x, inputRegion.y, inputRegion.w, inputRegion.h);
        bool enabled = canInput && ReferenceEquals(box.onMouseDown, route) && !box.noInput &&
            g.tutorial != null && g.tutorial.WillAllowInputOn(box);
        if (enabled)
        {
            var safe = SafeRegion(g, box, inputRegion);
            if (safe == null) enabled = false;
            else region = new Rect(safe.x, safe.y, safe.w, safe.h);
        }
        return new Dictionary<string, object?> {
            ["id"] = id, ["label"] = label, ["enabled"] = enabled,
            ["rect"] = new[] { region.x, region.y, region.w, region.h }
        };
    }

    private static HandUiRect? InvariantCardBody(Dictionary<string, object?> face, Box box, bool cycling)
    {
        if (!face.TryGetValue("render_anchor", out var value) || value is not double[] anchor || anchor.Length != 2 ||
            !double.IsFinite(anchor[0]) || !double.IsFinite(anchor[1])) return null;
        // Native1.2.9 Card.GetScreenRect is60x(80+foreground2), and Card.Render
        // shifts its top by rounded -2*hoverAnim before G.Push adds parent.xy.
        // render_anchor captures the actual unhovered render pose, including
        // posOverride and that parent translation. The interior below is common
        // to every native hover transition. It is still checked against THIS
        // frame's actual box, and SafeRegion/Winner still enforce real blockers.
        // Card translation changes the captured anchor and therefore the receipt.
        // A preview back can lift an additional ten units. Use the same
        // center and a smaller shared interior on both sides of that turn.
        var body = cycling ? new HandUiRect(anchor[0] + 1, anchor[1] + 13, 58, 54)
                           : new HandUiRect(anchor[0] + 1, anchor[1] + 4, 58, 72);
        var actual = new HandUiRect(box.rect.x, box.rect.y, box.rect.w, box.rect.h);
        if (!actual.Finite || body.x < actual.x || body.y < actual.y ||
            body.x + body.w > actual.x + actual.w || body.y + body.h > actual.y + actual.h) return null;
        return body;
    }

    private static HandUiRect? SafeRegion(G g, Box target, HandUiRect? inputRegion)
    {
        var pieces = new List<HandUiRect> { inputRegion ?? new(target.rect.x, target.rect.y, target.rect.w, target.rect.h) };
        int targetIndex = g.boxes.IndexOf(target);
        for (int i = 0; i < g.boxes.Count; i++)
        {
            Box blocker = g.boxes[i];
            if (blocker == null || ReferenceEquals(blocker, target) || !Eligible(g, blocker) ||
                blocker.depth < target.depth || (blocker.depth == target.depth && i < targetIndex)) continue;
            var rect = new HandUiRect(blocker.rect.x, blocker.rect.y, blocker.rect.w, blocker.rect.h);
            if (!rect.Finite) throw new InvalidOperationException("Invalid rendered blocker.");
            var next = new List<HandUiRect>();
            foreach (var piece in pieces) next.AddRange(piece.Subtract(rect));
            pieces = next;
            if (pieces.Count > MaxPieces) return null;
        }
        foreach (HandUiRect piece in pieces.OrderByDescending(r => r.w * r.h))
        {
            HandUiRect? inset = piece.Inset(0.5);
            if (inset != null && ReferenceEquals(Winner(g, inset.Center), target)) return inset;
        }
        return null;
    }

    // The current mouse branch of G.BubbleEvents: depth, then later box order.
    // Right-only and hover-listening boxes participate even for left clicks.
    private static Box? Winner(G g, HandUiPoint point)
    {
        int depth = int.MinValue;
        Box? winner = null;
        foreach (Box box in g.boxes)
        {
            if (box == null || !Eligible(g, box) || box.depth < depth ||
                !new HandUiRect(box.rect.x, box.rect.y, box.rect.w, box.rect.h).Contains(point)) continue;
            if (box._isHover_listen) depth = box.depth;
            if (box.onMouseDown != null || box.onMouseDownRight != null)
            { depth = box.depth; winner = box; }
        }
        return winner;
    }

    private static bool Eligible(G g, Box b) => b.key.HasValue && !b.noInput &&
        g.tutorial != null && g.tutorial.WillAllowFocusOn(b) &&
        (b.onMouseDown != null || b.onMouseDownRight != null || b._isHover_listen);
    private static bool Owns(Box b, Route r) => ReferenceEquals(b.onMouseDown, r) ||
        ReferenceEquals(b.onMouseDownRight, r) || ReferenceEquals(b.onInputPhase, r);
    private static Box? UniqueBox(G g, UIKey key)
    {
        Box? found = null;
        foreach (Box box in g.boxes)
            if (box != null && box.key == key)
            {
                if (found != null) throw new InvalidOperationException("Ambiguous rendered menu box.");
                found = box;
            }
        return found;
    }
    // Preview captures are not game actions. Only these native classes have
    // both halves independently proven by RenderedCardEffects.FindFlipDivider.
    internal static bool Cycles(Card? card) => card != null &&
        (card.GetType() == typeof(AdaptabilityCard) || card.GetType() == typeof(MiningDrillCard)
         || card.GetType() == typeof(BoxedShot) || card.GetType() == typeof(OverflowingPowerAlt));

    // Keep ALL raw fields for ordinary receipts and for the final click check.
    // This comparison is solely a continuity witness for waiting out a preview.
    // Missing cards, intro animation, actual blockers and hidden controls break it.
    internal sealed record Preview(List<Dictionary<string, object?>> Rows, bool[] Sides, double[] Turns);
    internal static Dictionary<string, object?>? Offer(G g, CardReward reward,
        Dictionary<string, object?> menu, Preview? prior, out Preview? next)
    {
        next = null;
        if (reward.GetType() != typeof(CardReward) || reward.ugpradePreview != null ||
            reward.takeCardAnimation.HasValue || !(reward.flourishTimer > 0.7) ||
            reward.cards == null || reward.cards.Count == 0 || !menu.TryGetValue("items", out var raw) ||
            raw is not List<Dictionary<string, object?>> visible || Input.gamepadIsActiveInput ||
            g.tutorial == null || !menu.ContainsKey("skip_prevented") || menu.ContainsKey("err_menu")) return null;
        bool pulse = reward.flipFloppableCardsTimer == g.dt;
        var items = new List<Dictionary<string, object?>>(visible);
        for (int i = 0; i < reward.cards.Count; i++)
        {
            var card = reward.cards[i];
            bool turning = Cycles(card) && card.flipAnim > 0;
            if (prior != null && i < prior.Sides.Length && Cycles(card))
            {
                bool changed = prior.Sides[i] != card.flipped;
                if (changed && !(pulse && card.flipAnim == 1 && prior.Turns[i] == 0)) return null;
                if (turning && !changed && (prior.Turns[i] <= 0 || card.flipAnim >= prior.Turns[i])) return null;
            }
            if (!turning) continue;
            // Never infer the back from elapsed time. Require this render's
            // back, its live click handler and an identical unobstructed box.
            if (prior == null || i >= prior.Sides.Length || i > items.Count ||
                !CardSettled(card, true) || card.flipAnim > 1 ||
                !prior.Rows[i].TryGetValue("floppable", out var auto) || auto is not true ||
                RenderedCardEffects.ReadBack(g, card) is not { } back ||
                UniqueBox(g, new UIKey(UK.card, card.uuid)) is not { } box ||
                !FullyVisible(box.rect) || InvariantCardBody(back, box, true) is not { } body)
                return null;
            var region = Item(g, reward, box, "card:" + card.uuid, "", true, body);
            if (region["enabled"] is not true) return null;
            var row = new Dictionary<string, object?>(prior.Rows[i]);
            foreach (string key in new[] { "card_id", "cost", "f", "up", "flippable", "floppable" })
                if (row.ContainsKey(key) != back.ContainsKey(key) ||
                    (row.ContainsKey(key) && !Equals(row[key], back[key]))) return null;
            row["rect"] = region["rect"];
            // Local comparison only. Never include prior.Rows in the scene.
            items.Insert(i, row);
        }
        if (items.Count != reward.cards.Count + (reward.canSkip ? 1 : 0)) return null;
        var proof = new Dictionary<string, object?>(menu);
        proof.Remove("rules");
        var canonical = new List<Dictionary<string, object?>>();
        bool variable = false;
        for (int i = 0; i < items.Count; i++)
        {
            var item = new Dictionary<string, object?>(items[i]);
            canonical.Add(item);
            if (i == reward.cards.Count)
            {
                if (item["id"] as string != "skip" || item["enabled"] is not true) return null;
                continue;
            }
            var card = reward.cards[i];
            if (Cycles(card) && card.flipAnim > 0) { variable = true; continue; }
            if (item["id"] as string != "card:" + card.uuid ||
                !item.TryGetValue("card_id", out var id) || id is not int n || n != card.uuid ||
                !item.TryGetValue("flipped", out var f) || f is not bool flipped || flipped != card.flipped ||
                !item.TryGetValue("cost", out var cost) || cost is not int ||
                !item.TryGetValue("effects_source", out var src) || src as string != "rendered" ||
                item.ContainsKey("desc_truncated")) return null;
            // Avid Reader can pulse U when the periodic real-state check and
            // the fake-state preview share Nickel's trait cache for one frame.
            if (card.GetType() == typeof(AvidReader) && item.TryGetValue("details", out var desc)
                && desc is string details && details.Length > 0)
            {
                variable = true;
                if (item.TryGetValue("f", out var flags) && flags is string fs &&
                    pulse && fs.Contains('U'))
                {
                    string rest = fs.Replace("U", "");
                    if (rest.Length == 0) item.Remove("f"); else item["f"] = rest;
                }
            }
            if (item.TryGetValue("floppable", out var auto) && auto is true)
            {
                if (!Cycles(card) || !DualPreview(item, flipped)) return null;
                variable = true;
            }
            if (item["enabled"] is not true) return null;
        }
        if (!variable) return null;
        proof["items"] = canonical;
        proof["ready"] = true;
        proof.Remove("reason");
        next = new Preview(canonical, reward.cards.Select(c => c.flipped).ToArray(),
            reward.cards.Select(c => c.flipAnim).ToArray());
        return proof;
    }

    private static bool DualPreview(Dictionary<string, object?> item, bool flipped)
    {
        if (!item.TryGetValue("effects_complete", out var complete) || complete is not true ||
            !item.TryGetValue("effects", out var effects) || effects is not string[] rows ||
            rows.Length is not (3 or 4) || rows[^2] != "flip divider (no action)") return false;
        var normalized = (string[])rows.Clone();
        for (int i = 0; i < rows.Length; i++)
        {
            if (i == rows.Length - 2) continue;
            string row = rows[i];
            int start = row.StartsWith("shardCost", StringComparison.Ordinal) ? row.IndexOf(':') + 1 : 0;
            if (start == row.Length || row.Contains("unknown(")) return false;
            bool inactive = i < rows.Length - 2 ? flipped : !flipped;
            if (row.AsSpan(start).StartsWith("disabled(") != inactive) return false;
            if (inactive)
            {
                if (!row.EndsWith(')') || row.Length <= start + 10) return false;
                normalized[i] = row[..start] + row[(start + 9)..^1];
            }
        }
        if (item.TryGetValue("spawns", out var spawns))
        {
            if (spawns is not List<Dictionary<string, object?>> list || list.Count != 1 ||
                list[0]["index"] is not 0 || list[0]["disabled"] is not bool disabled ||
                disabled != flipped || list[0]["kind"] as string != "Asteroid") return false;
            item["spawns"] = new[] { new Dictionary<string, object?>(list[0]) { ["disabled"] = false } };
        }
        item["effects"] = normalized;
        item["flipped"] = false;
        return true;
    }

    private static bool CardSettled(Card card, bool previewFlip = false) => card.drawAnim >= 1 &&
        double.IsFinite(card.flipAnim) && double.IsFinite(card.flopAnim) &&
        (previewFlip || Math.Abs(card.flipAnim) <= 0.0001) && Math.Abs(card.flopAnim) <= 0.0001 && card.waitBeforeMoving <= 0 &&
        double.IsFinite(card.pos.x) && double.IsFinite(card.pos.y) &&
        double.IsFinite(card.targetPos.x) && double.IsFinite(card.targetPos.y) &&
        (card.targetPos - card.pos).len() <= 3;
    private static bool FullyVisible(Rect r) => double.IsFinite(r.x) && double.IsFinite(r.y) &&
        double.IsFinite(r.w) && double.IsFinite(r.h) && r.w > 0 && r.h > 0 && r.x >= 0 && r.y >= 0 &&
        r.x + r.w <= G.screenSize.x && r.y + r.h <= G.screenSize.y;
    private static FieldInfo? PrivateField(Type type, string name) => type.GetField(name,
        BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    private static bool NotReady(Dictionary<string, object?> menu, string reason)
    { menu["ready"] = false; menu["reason"] = reason; return true; }
    private static string? Localized(string key)
    {
        if (FeatureFlags.LocWithJibberish) return Loc.jibberish;
        return DB.currentLocale?.strings?.TryGetValue(key, out var text) == true ? Visible(text) : null;
    }
    private static string? BrowseTitle(CardBrowse b) => b.mode switch {
        CardBrowse.Mode.DeleteCard => Localized("cardBrowse.title.delete"),
        CardBrowse.Mode.UpgradeCard => Localized("cardBrowse.title.upgrade"),
        _ => null
    };

    // Native1.2.9 CardBrowse.Render calls GetCardSelectText before displaying
    // the cached card list. These exact native implementations are pure locale
    // lookups (Duplicate additionally formats its public count). Read that same
    // current locale rule without invoking arbitrary action/mod callbacks.
    // Exact type checks deliberately do not approve subclasses/overrides.
    internal static bool TryPickerPrompt(CardAction? action, out string? prompt, out string? error)
    {
        prompt = null; error = null;
        if (action == null) return true;
        Type type = action.GetType();
        string? key = type == typeof(ChooseCardInYourHandToPlayForFree) ? "action.ChooseCardInYourHandToPlayForFree.GetCardSelectText"
            : type == typeof(ChooseCardToPutInHand) ? "action.ChooseCardToPutInHand.GetCardSelectText"
            : type == typeof(ChooseCardToMakeTempCopyOfAndPutInHand) ? "action.ChooseCardToMakeTempCopyOfAndPutInHand.GetCardSelectText"
            : type == typeof(ChooseACardToMakePermanent) ? "action.ChooseACardToMakePermanent.GetCardSelectText"
            : type == typeof(PutDiscardedCardInYourHand) ? "action.PutDiscardedCardInYourHand.GetCardSelectText"
            : type == typeof(PutDiscardedCardOnTopOfDrawPile) ? "action.PutDiscardedCardOnTopOfDrawPile.GetCardSelectText"
            : type == typeof(CloudSavePickCard) ? "action.CloudSavePickCard.GetCardSelectText"
            : type == typeof(ConvertUpgradeAtoB) ? "action.ConvertUpgradeAtoB.GetCardSelectText"
            : type == typeof(ConvertUpgradeBtoA) ? "action.ConvertUpgradeBtoA.GetCardSelectText"
            : type == typeof(CardSelectRemoveExhaustForever) ? "action.CardSelectRemoveExhaustForever.GetCardSelectText"
            : type == typeof(CardSelectAddRetainForever) ? "action.CardSelectAddRetainForever.GetCardSelectText"
            : type == typeof(CardSelectAddBuoyantForever) ? "action.CardSelectAddBuoyantForever.GetCardSelectText"
            : type == typeof(ASidecycle) ? "action.Sidecycle.GetCardSelectText"
            : type == typeof(AUpcycle) ? "action.Upcycle.GetCardSelectText"
            : type == typeof(CardSelectDuplicate) ? (((CardSelectDuplicate)action).count <= 1
                ? "action.CardSelectDuplicate.GetCardSelectText.single" : "action.CardSelectDuplicate.GetCardSelectText.multiple")
            : null;
        if (key == null)
        {
            // Other native actions can legitimately inherit the known null
            // implementation. Reflection identifies it; it is never invoked.
            if (type.Assembly == typeof(CardAction).Assembly &&
                type.GetMethod(nameof(CardAction.GetCardSelectText), new[] { typeof(State) })?.DeclaringType == typeof(CardAction)) return true;
            error = "unsupported_picker";
            return false;
        }
        string? localized = Localized(key);
        if (localized == null) { error = "picker_localization_unavailable"; return false; }
        if (type == typeof(CardSelectDuplicate) && ((CardSelectDuplicate)action).count > 1)
        {
            try { localized = string.Format(CultureInfo.CurrentCulture, localized, ((CardSelectDuplicate)action).count); }
            catch (FormatException) { error = "picker_localization_format_unavailable"; return false; }
        }
        if (localized.Length == 0 || localized.Length > 4096)
        { error = "picker_prompt_out_of_bounds"; return false; }
        prompt = localized;
        return true;
    }
    private static string Visible(string text)
    {
        var output = new StringBuilder(text.Length);
        bool tag = false;
        foreach (char c in text)
        {
            if (c == '<') { tag = true; continue; }
            if (c == '>' && tag) { tag = false; continue; }
            if (!tag) output.Append(c);
        }
        return output.ToString();
    }
}

/// <summary>Exact native Vault1.2.9 menu policy; no rendering or dialogue loading.</summary>
internal static class VaultProjection
{
    internal const string FinaleKey = "Finale_Begins_1";

    // Render uses the pre-increment value for GetSlideIn(introAnimTime-2).
    // Both sides of the render stamp must be past the last slide threshold.
    internal static bool Settled(Vault vault) => double.IsFinite(vault.introAnimTime) && vault.introAnimTime >= 2.1;

    internal static bool IsCurrent(G g, Vault vault)
    {
        if (g.metaRoute != null || g.state?.routeOverride != null) return false;
        Route? current = g.state?.route;
        for (int i = 0; current != null && i < 16; i++)
        {
            if (ReferenceEquals(current, vault)) return true;
            current = current switch { MainMenu m => m.subRoute, NewRunOptions n => n.subRoute, _ => null };
        }
        return false;
    }

    internal static List<Vault.MemorySet> Memories(State state)
    {
        if (state.persistentStoryVars?.visitedNodes == null || state.persistentStoryVars.memoryUnlockLevel == null ||
            DB.story?.all == null || DB.story.all.Count > 32768 || Vault.charsWithLore == null || Vault.charsWithLore.Count > 96)
            throw new InvalidOperationException("Vault memory data unavailable.");
        // Native GetVaultMemories is a pure projection of lookup membership,
        // current unlock levels, and visited keys. It never reads story lines
        // or tests/executes story actions. Preserve its display enumeration.
        var memories = Vault.GetVaultMemories(state);
        var keys = new HashSet<string>(StringComparer.Ordinal);
        int count = 0;
        foreach (var set in memories)
        {
            if (set?.memoryKeys == null) throw new InvalidOperationException("Missing Vault memory set.");
            foreach (var memory in set.memoryKeys)
                if (++count > 94 || memory == null || string.IsNullOrEmpty(memory.key) || memory.key.Length > 249 ||
                    memory.key.Any(c => c < 32) ||
                    memory.key == FinaleKey || !keys.Add(memory.key))
                    throw new InvalidOperationException("Ambiguous Vault memory identity.");
        }
        return memories;
    }

    internal static bool CanContinue(G g, Vault vault, List<Vault.MemorySet> memories)
    {
        if (!ReferenceEquals(g.state.route, vault)) return true;
        var entries = memories.SelectMany(m => m.memoryKeys);
        return !entries.Any(m => m.unlocked) || entries.Any(m => m.seen);
    }

    internal static bool CanFinale(List<Vault.MemorySet> memories)
        => FeatureFlags.FinaleButtonAccess && memories.SelectMany(m => m.memoryKeys).All(m => m.unlocked && m.seen);

    internal static string? MemoryLabel(int index)
    {
        if (FeatureFlags.LocWithJibberish) return Loc.jibberish;
        if (DB.currentLocale?.strings?.TryGetValue("vault.memoryButton", out string? template) != true || template == null) return null;
        try
        {
            string label = string.Format(CultureInfo.CurrentCulture, template, index + 1);
            return label.Length is > 0 and <= 2048 ? label : null;
        }
        catch (FormatException) { return null; }
    }

    internal static void Stamp(G g, Vault vault, Action<object?> reference, Action<object?> value)
    {
        reference(vault.subRoute);
        value(IsCurrent(g, vault)); value(Settled(vault));
        if (vault.subRoute != null) return;
        reference(g.state?.persistentStoryVars); reference(DB.story); reference(DB.story?.all);
        value(FeatureFlags.LocWithJibberish); value(FeatureFlags.FinaleButtonAccess);
        var memories = Memories(g.state ?? throw new InvalidOperationException("Vault state unavailable."));
        value(memories.Count);
        foreach (var set in memories)
        {
            value(set.deck); value(set.memoryKeys.Count);
            for (int i = 0; i < set.memoryKeys.Count; i++)
            {
                var memory = set.memoryKeys[i];
                value(memory.key); value(memory.unlocked); value(memory.seen);
                if (memory.unlocked)
                {
                    value(MemoryLabel(i));
                    value(DialogueProjection.DisplaySpeaker(set.deck.Key(), g.state));
                }
            }
        }
        value(CanContinue(g, vault, memories)); value(CanFinale(memories));
        foreach (string key in new[] { "uiShared.btnContinue", "uiShared.btnBack", "vault.finaleButton" })
            value(DB.currentLocale?.strings?.TryGetValue(key, out string? label) == true ? label : null);
    }
}
