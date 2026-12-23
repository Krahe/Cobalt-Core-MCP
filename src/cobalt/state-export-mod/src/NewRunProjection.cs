using System;
using System.Collections.Generic;
using System.Linq;

namespace HuginStateExport;

internal static partial class MenuProjection
{
    // Native 1.2.9 layout and input semantics. Never call GetSelectionState
    // (it can remove ships), EnsureRunConfigIsGood, StartRun or any input path.
    private static readonly Deck[] CrewSlots = {
        Deck.dizzy, Deck.riggs, Deck.peri, Deck.goat, Deck.eunice, Deck.hacker, Deck.shard, Deck.colorless
    };
    private static readonly string[] ShipSlots = { "artemis", "ares", "jupiter", "gemini", "boat" };
    private static readonly string[] LevelKeys = {
        "newRunOptions.difficultyNormal", "newRunOptions.difficultyHard",
        "newRunOptions.difficultyHarder", "newRunOptions.difficultyHardest"
    };

    private static bool RunOwner(G g, NewRunOptions run) =>
        run.GetType() == typeof(NewRunOptions) && run.subRoute == null &&
        g.state != null && g.state.routeOverride == null &&
        (g.metaRoute == null ? ReferenceEquals(g.state.route, run) :
            g.metaRoute is MainMenu title && title.GetType() == typeof(MainMenu) &&
            title.abandonTimer == null && ReferenceEquals(title.subRoute, run));

    private static bool CrewUnlocked(StoryVars vars, int slot) =>
        slot < 3 || FeatureFlags.BypassUnlocks || vars.unlockedChars.Contains(CrewSlots[slot]);

    private static bool ShipUnlocked(StoryVars vars, string key) =>
        key == "artemis" || FeatureFlags.BypassUnlocks || vars.unlockedShips.Contains(key);

    // Nickel.Essentials 1.21.3 adds two kinds of buttons to this screen.
    // Identify the precise handler by metadata, without running the delegate,
    // initializing the mod's dynamic UK fields, or reading a preview card.
    private static bool EssentialsHandler(object? handler, string owner, string method)
    {
        var type = handler?.GetType();
        if (type?.FullName != "Nickel.Essentials.MouseDownHandler" || !type.IsSealed ||
            type.Assembly.GetName().Name != "Nickel.Essentials" ||
            type.Assembly.GetName().Version != new Version(1, 21, 3, 0) ||
            PrivateField(type, "<Delegate>k__BackingField")?.GetValue(handler) is not Action callback ||
            callback.GetInvocationList().Length != 1) return false;
        return callback.Method.DeclaringType?.DeclaringType == type.Assembly.GetType("Nickel.Essentials." + owner) &&
            callback.Method.Name.StartsWith("<" + method + ">b__", StringComparison.Ordinal);
    }

    // Nickel.Essentials appends the unlocked portrait's two starter cards to
    // the character tooltip. TTCard.Render draws each card using ignoreHover,
    // but the card itself still owns onAfterUI. Require that exact identity
    // in the live tooltip list and starter set. Never export either card.
    private static bool OnlyCrewTooltipCards(G g, NewRunOptions run, StoryVars vars)
    {
        var boxes = g.boxes;
        if (!boxes.Any(b => b.onAfterUI != null)) return true;
        if (g.metaRoute != null || FeatureFlags.DisableTooltips ||
            g.tooltips is not { tooltipTimer: > 0.3, tooltips.Count: > 0 and <= 64 } tips) return false;
        // G.Push records the prior hoverKey while drawing. BubbleEvents then
        // marks the new mouse winner without clearing that first flag. Only
        // the unique portrait at the rendered tooltip anchor owns its cards.
        Box? portrait = null, arriving = null;
        foreach (var b in boxes)
        {
            if (!b._isHover || b.key?.k != UK.char_mini) continue;
            if (!ReferenceEquals(b.onMouseDown, run) || !b._isHover_listen) return false;
            if (tips.pos.x == b.rect.x + 37 && tips.pos.y == b.rect.y + 1)
            {
                if (portrait != null) return false;
                portrait = b;
            }
            else
            {
                if (arriving != null || g.hoverKey != b.key) return false;
                arriving = b;
            }
        }
        if (portrait?.key is not UIKey key) return false;
        int slot = Array.IndexOf(CrewSlots, (Deck)key.v);
        if (slot < 0 || !CrewUnlocked(vars, slot) ||
            !StarterDeck.starterSets.TryGetValue(CrewSlots[slot], out var deck) || deck.cards.Count != 2) return false;
        var cards = tips.tooltips.OfType<TTCard>().ToArray();
        if (cards.Length != 2) return false;
        int seen = 0;
        bool afterCorner = false;
        for (int i = 0; i < boxes.Count; i++)
        {
            var b = boxes[i];
            if (b.key == UK.corner_mainmenu) afterCorner = true;
            if (b.onAfterUI == null) continue;
            if (!afterCorner || seen >= 2 || b.onAfterUI is not Card card ||
                card.GetType().Assembly != typeof(Card).Assembly || cards[seen].GetType() != typeof(TTCard) ||
                !ReferenceEquals(cards[seen].card, card) || !ReferenceEquals(deck.cards[seen], card) ||
                b.key != null || b.onInputPhase != null || b.onMouseDown != null || b.onMouseDownRight != null ||
                b._isHover_listen || b._isHover || b.autoFocus || b.noHoverSound ||
                b.rect.w != 60 || b.rect.h != 80 || !double.IsFinite(b.rect.y)) return false;
            // Tooltip.RenderMultiple places an unkeyed origin before each
            // TTCard. A long tooltip can extend below the screen.
            var origin = boxes[i - 1];
            if (origin.key != null || origin.onAfterUI != null || origin.rect.w != 0 || origin.rect.h != 0 ||
                b.rect.x != tips.pos.x + 4 || b.rect.x != origin.rect.x - 1 || b.rect.y != origin.rect.y + 1)
                return false;
            seen++;
        }
        return seen == 2;
    }

    internal static void StampNewRun(G g, NewRunOptions run, Action<object?> reference, Action<object?> value)
    {
        if (run.subRoute != null) return;
        value(RunOwner(g, run));
        if (!RunOwner(g, run)) return;
        var config = g.state.runConfig;
        var vars = g.state.storyVars;
        reference(config); reference(vars);
        reference(g.settings); value(g.settings?.saveSlot); value(g.state.slot);
        value(Input.ctrl); value(FeatureFlags.Debug); value(FeatureFlags.Demo); value(FeatureFlags.NX);
        value(FeatureFlags.BypassUnlocks); value(FeatureFlags.LocWithJibberish);
        if (vars == null || config == null) return;
        value(vars.winCount > 0);
        value(config.selectedShip);
        value(config.hardmode); value(config.hardmode ? config.difficulty : 0);
        // Render recreates the selection set and clamps the unused normal-mode
        // difficulty every frame. Bind effective choices, never the set identity.
        value(config.selectedChars?.Count);
        if (config.selectedChars is { Count: <= 8 })
            foreach (var deck in config.selectedChars) value(deck);
        for (int i = 0; i < CrewSlots.Length; i++)
        {
            bool unlocked = vars.unlockedChars != null && CrewUnlocked(vars, i);
            value(unlocked);
            if (unlocked) value(Localized("char." + CrewSlots[i]));
        }
        foreach (var key in ShipSlots)
        {
            bool unlocked = vars.unlockedShips != null && ShipUnlocked(vars, key);
            value(unlocked);
            if (key != config.selectedShip) continue;
            if (unlocked) value(Localized("ship." + key + ".name"));
            if (StarterShip.ships?.TryGetValue(key, out var starter) == true)
            {
                reference(starter); reference(starter.ship);
                value(starter.ship?.key); value(starter.ship?.parts?.Count);
            }
        }
        foreach (string key in LevelKeys) value(Localized(key));
        value(Localized("newRunOptions.title")); value(Localized("newRunOptions.btnClear"));
        value(Localized("newRunOptions.btnRandomize")); value(Localized("newRunOptions.btnStartRun"));
    }

    private static bool TryNewRun(G g, NewRunOptions run, Dictionary<string, object?> menu)
    {
        if (!RunOwner(g, run) || Input.gamepadIsActiveInput || Input.ctrl || Input.mouseLeft || Input.mouseRight ||
            FeatureFlags.Demo != null || FeatureFlags.NX || FeatureFlags.Debug || FeatureFlags.LocWithJibberish ||
            g.tutorial is not { item: null } || g.uiStack?.Count != 0 ||
            g.boxes is not { Count: > 20 and <= 256 } boxes ||
            g.state.slot is not int slot || slot < 0 || g.settings?.saveSlot != slot ||
            g.state.storyVars is not { unlockedChars: not null, unlockedShips: not null } vars ||
            g.state.runConfig is not { selectedChars.Count: <= 3 } config ||
            !double.IsFinite(run.shipAnim) || run.shipAnim is < 0 or > 1 ||
            g.state.flash.r > 0.005 || g.state.flash.g > 0.005 || g.state.flash.b > 0.005 ||
            !NewRunOptions.allChars.SequenceEqual(CrewSlots) ||
            !StarterShip.ships.Keys.SequenceEqual(ShipSlots) ||
            !StarterShip.ships.TryGetValue(config.selectedShip, out var starter) ||
            starter.ship.key != config.selectedShip || starter.ship.parts is not { Count: > 0 and <= 12 } parts ||
            NewRunOptions.difficulties.Count != LevelKeys.Length ||
            config.hardmode && config.difficulty is < 1 or > 3) return false;

        // A dead ship can legitimately be under the postgame Begin Timeloop screen.
        // Validate the actual owner chain instead of relying on ship health.
        bool direct = g.metaRoute == null;
        int phase = direct ? 2 : 1;
        if (boxes.Any(b => b == null || b.noInput || b.depth != 0 ||
                b.onMouseDownRight != null && b.key?.k != UK.logbook_card) ||
            !OnlyCrewTooltipCards(g, run, vars) ||
            boxes[0].key != new UIKey(UK.global) || boxes[0].onInputPhase != null || boxes[0].onMouseDown != null ||
            direct && (boxes[1].key != new UIKey(UK.root) || !ReferenceEquals(boxes[1].onInputPhase, g.state) ||
                       boxes[1].onMouseDown != null) ||
            boxes[phase].key != null || boxes[phase].onMouseDown != null ||
            !ReferenceEquals(boxes[phase].onInputPhase, run)) return false;

        var controls = new HashSet<Box>(ReferenceEqualityComparer.Instance);
        var items = new List<Dictionary<string, object?>>();
        bool Label(string? text) => ScreenLabel(text) && text != "???";
        bool At(Box b, double x, double y, double w, double h) =>
            b.rect.x == x && b.rect.y == y && b.rect.w == w && b.rect.h == h && FullyVisible(b.rect);
        // Coordinates here corroborate ownership only. All exported regions
        // are cut from this frame's native boxes and retested by SafeRegion.
        bool Control(UIKey key, double x, double y, double w, double h, string? id = null,
            string? label = null, bool enabled = true, bool selected = false, bool inactive = false)
        {
            var b = UniqueBox(g, key);
            if (b == null || !ReferenceEquals(b.onMouseDown, run) || b.onInputPhase != null ||
                !b._isHover_listen || b.autoFocus != selected || b.noHoverSound != inactive ||
                !At(b, x, y, w, h) || !controls.Add(b)) return false;
            if (id == null) return true;
            if (!Label(label)) return false;
            // Adjacent 35x33 crew portraits share a pixel. Keep even disabled
            // display rows strictly separate from the neighbours' hit regions.
            var region = new HandUiRect(b.rect.x, b.rect.y, b.rect.w, b.rect.h).Inset(1);
            var item = Item(g, run, b, "new_run:" + id, label!, enabled, region);
            if ((bool)item["enabled"]! != enabled) return false;
            items.Add(item);
            return true;
        }

        var selected = new List<int>();
        for (int i = 0; i < CrewSlots.Length; i++)
        {
            var deck = CrewSlots[i];
            bool unlocked = CrewUnlocked(vars, i), chosen = config.selectedChars.Contains(deck);
            if (chosen && !unlocked) return false;
            if (chosen) selected.Add(i);
            if (!Control(new UIKey(UK.char_mini, (int)deck, deck.ToString()), 10 + 34 * (i % 2), 92 + 32 * (i / 2),
                35, 33, unlocked ? "crew:" + i : null, unlocked ? Localized("char." + deck) : null,
                chosen || config.selectedChars.Count < 3, selected: chosen)) return false;
        }
        if (selected.Count != config.selectedChars.Count ||
            !Control(UK.select_ship_left, 121, 160, 18, 21, "ship_left", "Previous ship") ||
            !Control(UK.select_ship_right, 241, 160, 18, 21, "ship_right", "Next ship")) return false;
        for (int i = 0; i < LevelKeys.Length; i++)
        {
            var level = NewRunOptions.difficulties[i];
            if (level.level != i || level.locKey != LevelKeys[i] ||
                !Control(new UIKey(UK.newRun_difficulty, i), 301, 127 + i * 20, 61, 17,
                    "difficulty:" + i, Localized(level.locKey))) return false;
        }

        // RunConfig.IsValid requires exactly three crew and an unlocked ship.
        // ButtonText keeps an inactive button's handler but sets noHoverSound.
        bool shipUnlocked = ShipUnlocked(vars, config.selectedShip);
        bool canStart = shipUnlocked && selected.Count == 3;
        string? ship = shipUnlocked ? Localized("ship." + config.selectedShip + ".name") : null;
        string? title = Localized("newRunOptions.title");
        if (!Label(title) || shipUnlocked && !Label(ship) ||
            !Control(UK.newRun_clear, 404, 88, 61, 25, "clear", Localized("newRunOptions.btnClear")) ||
            !Control(UK.newRun_randomize, 404, 115, 61, 25, "randomize", Localized("newRunOptions.btnRandomize")) ||
            !Control(UK.newRun_continue, 404, 183, 61, 25, "start", Localized("newRunOptions.btnStartRun"),
                canStart, inactive: !canStart) ||
            !Control(UK.newRun_dailyRun, 404, 142, 61, 25) ||
            vars.winCount > 0 && !Control(UK.newRun_showVault, 64, 73, 15, 17)) return false;

        var preview = UniqueBox(g, UK.shipPreview);
        if (preview == null || !preview.autoFocus || preview.onMouseDown != null || preview.onInputPhase != null ||
            !At(preview, 189 - parts.Count * 8, 105 + Math.Round((1 - run.shipAnim) * 4 - 5), parts.Count * 16, 46))
            return false;
        controls.Add(preview);
        if (direct)
        {
            var corner = UniqueBox(g, UK.corner_mainmenu);
            if (g.cornerMenu == null || corner == null || !ReferenceEquals(corner.onMouseDown, g.cornerMenu) ||
                corner.onInputPhase != null || !At(corner, 1, 1, 15, 15)) return false;
            controls.Add(corner);
        }
        bool cornerRoot = false;
        int deckIcons = 0;
        double deckStart = 0;
        for (int i = phase + 1; i < boxes.Count; i++)
        {
            var b = boxes[i];
            if (controls.Contains(b)) continue;
            // The closed ship-name toggle is between the arrows. The expanded
            // picker replaces crew controls and must remain image-only.
            if (i == phase + 1 && b.key is UIKey { v: 0, str: null } toggle && !Enum.IsDefined(toggle.k) &&
                b.onInputPhase == null && !b.autoFocus && !b.noHoverSound && b._isHover_listen &&
                At(b, 140, 159, 100, 25) &&
                EssentialsHandler(b.onMouseDown, "ShipSelection", "NewRunOptions_RenderWarning_Postfix")) continue;
            if (b.onMouseDown != null) return false;
            // Optional right-click-only starter deck strip. Only the currently
            // valid loadout can produce these icons. Never grant them targets.
            if (b.onMouseDownRight != null)
            {
                if (deckIcons == 0) deckStart = b.rect.x;
                if (!canStart || cornerRoot || b.onInputPhase != null || !b._isHover_listen ||
                    b.autoFocus || b.noHoverSound || b.key != new UIKey(UK.logbook_card, deckIcons) ||
                    deckStart < 100 || !At(b, deckStart + 7 * deckIcons, 256, 6, 8) ||
                    !EssentialsHandler(b.onMouseDownRight, "StarterDeckPreview", "NewRunOptions_Render_Postfix"))
                    return false;
                deckIcons++;
                continue;
            }
            if (b.onInputPhase != null)
            {
                if (!direct || cornerRoot || !ReferenceEquals(b.onInputPhase, g.cornerMenu) || b.key != null) return false;
                cornerRoot = true;
            }
            if (b.key is not UIKey k) continue; // layout and native tooltip containers
            if (k.k is UK.part or UK.healthBar or UK.status && k.str == "newRunPreview") continue;
            if (k.k == UK.artifact && k.v == 0 && k.str != null && b.rect.w == 11 && b.rect.h == 11) continue;
            return false;
        }
        if (direct != cornerRoot) return false;
        menu["kind"] = "menu"; menu["route"] = nameof(NewRunOptions); menu["mode"] = "new_run";
        menu["title"] = title; menu["ready"] = true;
        menu["screen_width"] = G.screenSize.x; menu["screen_height"] = G.screenSize.y;
        menu["new_run"] = new {
            ship, ship_index = Array.IndexOf(ShipSlots, config.selectedShip) + 1, ship_count = ShipSlots.Length,
            difficulty = config.hardmode ? config.difficulty : 0, crew = selected
        };
        menu["items"] = items;
        return true;
    }
}
