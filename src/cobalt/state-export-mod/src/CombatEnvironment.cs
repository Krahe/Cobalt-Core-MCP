using System;
using System.Collections.Generic;
using System.Globalization;

namespace HuginStateExport;

/// <summary>
/// Optional public combat displays for hazards, walls, forcefields and artifact counters in 1.2.9.
/// The locale table and already-selected modifier supply the same rule as the
/// tooltip. Never execute a modifier, pick it anew, or request its tooltips.
/// </summary>
internal static class CombatEnvironment
{
    internal sealed record Rule(string? name, string? description);
    internal sealed record Walls(int? first, int? last, int damage);
    internal sealed record Forcefields(int? first, int? last);
    private readonly record struct Counter(Artifact item, int count);

    [ThreadStatic] private static Combat? beforeCombat;
    [ThreadStatic] private static Walls? beforeWalls;
    [ThreadStatic] private static Forcefields? beforeFields;
    [ThreadStatic] private static (Counter? wheel, Counter? regenerator, Counter? generator, Counter? crosslink,
        Counter? distiller, Counter? overcharger, Counter? drum, Counter? engines) beforeCounters;
    [ThreadStatic] private static FightModifier? before;
    [ThreadStatic] private static Rule? beforeRule;

    // A color identifies a pair, even if a shuffle changed the order of the parts.
    // These are current world coordinates, not a simulation of a card's actions.
    internal sealed record Gemini(int red_cannon, int red_bay, int blue_cannon, int blue_bay,
        bool red_active, bool booster);
    [ThreadStatic] private static Gemini? beforeGemini;

    private static Gemini? GeminiView(State state)
    {
        try
        {
            var ship = state.ship;
            if (ship is not { key: "gemini", isPlayerShip: true } ||
                ship.chassisUnder is not ("chassis_gemini" or "chassis_geminiB") ||
                ship.parts is not { Count: >= 4 and <= 256 }) return null;

            // Read ordinary inventory lists directly. EnumerateAllArtifacts would
            // mutate the game's caches. Reject duplicates and lookalike mod types.
            int cores = 0, boosters = 0;
            bool Inspect(List<Artifact>? items)
            {
                if (items == null || items.Count > 96) return false;
                foreach (var item in items)
                {
                    if (item == null) return false;
                    var type = item.GetType();
                    if (type.Name == nameof(GeminiCore) || item is GeminiCore)
                    {
                        if (type != typeof(GeminiCore) || ++cores != 1) return false;
                    }
                    if (type.Name == nameof(GeminiCoreBooster) || item is GeminiCoreBooster)
                    {
                        if (type != typeof(GeminiCoreBooster) || ++boosters != 1) return false;
                    }
                }
                return true;
            }
            if (!Inspect(state.artifacts) || state.characters is not { Count: <= 16 }) return null;
            foreach (var crew in state.characters)
                if (!Inspect(crew?.artifacts)) return null;
            if (cores != 1) return null;

            // AGeminiChassisSwap toggles by skin. The Booster reads the chassis.
            // Withhold this optional cue unless all four public parts agree.
            bool red = ship.chassisUnder == "chassis_gemini";
            int? rc = null, rb = null, bc = null, bb = null;
            for (int i = 0; i < ship.parts.Count; i++)
            {
                var p = ship.parts[i];
                if (p == null) return null;
                int x = checked(ship.x + i);
                switch (p.skin)
                {
                    case "cannon_gemini" when p.type == PType.cannon && p.active == red && rc == null:
                        rc = x; break;
                    case "missiles_gemini" when p.type == PType.missiles && p.active == red && rb == null:
                        rb = x; break;
                    case "cannon_geminiB" when p.type == PType.cannon && p.active != red && bc == null:
                        bc = x; break;
                    case "missiles_geminiB" when p.type == PType.missiles && p.active != red && bb == null:
                        bb = x; break;
                    default:
                        if (p.type is PType.cannon or PType.missiles ||
                            p.skin?.Contains("cannon_gemini") == true ||
                            p.skin?.Contains("missiles_gemini") == true) return null;
                        break;
                }
            }
            if (rc == null || rb == null || bc == null || bb == null) return null;
            return new Gemini(rc.Value, rb.Value, bc.Value, bb.Value, red, boosters == 1);
        }
        catch { return null; }
    }

    internal static Gemini? CaptureGemini(G g, Combat c)
    {
        if (beforeGemini is not { } start || !Current(g, c)) return null;
        return start == GeminiView(g.state) ? start : null;
    }

    // A rule for the current boss only. Never inspect future nodes, roll a
    // reward, invoke an artifact callback or mutate the State artifact cache.
    internal sealed record BossRepair(int hull, int hull_max, int max_gain,
        int plating, int booster, int nanofiber);
    private sealed record BossFrame(MapBase Map, Vec Location, Marker Marker, MapBattle Battle,
        Ship Player, BossRepair Repair);
    [ThreadStatic] private static BossFrame? beforeBoss;

    private static BossFrame? BossView(State s, Combat c)
    {
        try
        {
            if (c.noReward || !c.isPlayerTurn || c.otherShip is not { hull: > 0 } ||
                c.otherShip.ai == null || c.otherShip.ai is FinaleFrienemy ||
                s.ship is not { isPlayerShip: true, hull: > 0, hpGainFromBossKills: > 0 } ship ||
                ship.hull > ship.hullMax || s.map == null) return null;

            // In 1.2.9 these native maps use the normal boss reward route.
            // MapThree and MapFinale end the run. IsFinalZone is virtual.
            var map = s.map;
            var type = map.GetType();
            if (type != typeof(MapFirst) && type != typeof(MapLawless) && type != typeof(MapMagic)
                && type != typeof(MapTunnels) && type != typeof(MapDemo)) return null;
            if (!map.markers.TryGetValue(map.currentLocation, out var marker) ||
                marker is not { wasVisited: true, wasCleared: false, isMystery: false } ||
                marker.contents is not MapBattle battle || battle.GetType() != typeof(MapBattle) ||
                battle.battleType != BattleType.Boss) return null;

            int plating = 0, booster = 0, nanofiber = 0;
            bool Count(List<Artifact>? inventory)
            {
                if (inventory == null || inventory.Count > 96) return false;
                foreach (var artifact in inventory)
                {
                    // Unknown on-combat-end and healing callbacks cannot safely
                    // be predicted. DailyPoisoned has a separate full heal.
                    if (artifact == null || artifact.GetType().Assembly != typeof(Artifact).Assembly ||
                        artifact is DailyPoisoned) return false;
                    if (artifact is AdaptivePlating) plating++;
                    if (artifact is HealBooster) booster++;
                    if (artifact is NanofiberHull) nanofiber++;
                }
                return true;
            }
            if (!Count(s.artifacts) || s.characters is not { Count: <= 16 }) return null;
            foreach (var crew in s.characters)
                if (!Count(crew?.artifacts)) return null;

            // The ship field already includes HARDMODE and Adaptive Plating.
            var repair = new BossRepair(ship.hull, ship.hullMax, ship.hpGainFromBossKills,
                                        plating, booster, nanofiber);
            return new BossFrame(map, map.currentLocation, marker, battle, ship, repair);
        }
        catch { return null; }
    }

    internal static BossRepair? CaptureBossRepair(G g, Combat c)
    {
        if (beforeBoss is not { } start || !Current(g, c) ||
            BossView(g.state, c) is not { } end) return null;
        if (!ReferenceEquals(start.Map, end.Map) || start.Location != end.Location ||
            !ReferenceEquals(start.Marker, end.Marker) || !ReferenceEquals(start.Battle, end.Battle) ||
            !ReferenceEquals(start.Player, end.Player) || start.Repair != end.Repair) return null;
        return end.Repair;
    }

    internal static void Begin(G? g)
    {
        beforeComputer = null;
        beforeCombat = null;
        beforeGemini = null;
        beforeBoss = null;
        beforeWalls = null;
        beforeFields = null;
        beforeCounters = default;
        before = null;
        beforeRule = null;
        try
        {
            if (g?.state?.route is not Combat c) return;
            beforeCombat = c;
            beforeGemini = GeminiView(g.state);
            beforeBoss = BossView(g.state, c);
            beforeComputer = ComputerSource(g, c);
            beforeWalls = Limits(c);
            beforeFields = Fields(c);
            beforeCounters = OwnedCounters(g.state);
            if (c.modifier == null) return;
            before = c.modifier;
            beforeRule = Read(c, c.modifier);
        }
        catch { /* Optional observation cannot veto the combat stamp. */ }
    }

    // Combat.Render -> Character.RenderComputer -> Character.Render (1.2.9).
    // The rendered key selects both the dark panel and this hover glossary.
    // It does not establish why the panel changed. Never derive it from crew or AI.
    [ThreadStatic] private static string? beforeComputer;

    private static string? ComputerSource(G g, Combat c)
    {
        try
        {
            // G.Render can suppress Tooltips.Render even for a listening box.
            if (FeatureFlags.DisableTooltips || FeatureFlags.LocWithJibberish ||
                g.tutorial == null || g.tutorial.item != null || g.state.ship.hull <= 0 ||
                c.otherShip.hull <= 0 || c.otherShip.ai is TheCobaltV2 { specialExplosion: not null } ||
                DB.currentLocale?.strings?.TryGetValue("char.compOffline.desc", out var raw) != true ||
                raw is not { Length: > 0 and <= 512 }) return null;
            return raw;
        }
        catch { return null; }
    }

    internal static string? CaptureComputerTooltip(G g, Combat c)
    {
        try
        {
            if (beforeComputer is not string raw || !Current(g, c) || c.GetType() != typeof(Combat) ||
                raw != ComputerSource(g, c)) return null;
            // Combat.marginRect starts at (5,26). Vanilla deliberately places
            // the 35x33 panel two rows above the screen, leaving 35x31 visible.
            double x = 57 + (Input.gamepadIsActiveInput ? 10 : 0);
            if (!DialogueProjection.FullyVisible(new Rect(x, 0, 35, 31))) return null;
            bool root = false, seen = false;
            foreach (var b in g.boxes)
            {
                if (b == null) return null;
                if (b.key is not UIKey k) continue;
                var r = b.rect;
                if (k.k == UK.combat_root)
                {
                    if (root || b.noInput || !ReferenceEquals(b.onInputPhase, c)) return null;
                    root = true;
                }
                else if (k.k == UK.char_mini && k.v == 0)
                {
                    // UIKey.Equals ignores str. An ordinary 'comp' is different.
                    if (!root || seen || k.str != "compOffline" || b.noInput || !b._isHover_listen ||
                        b.depth != 0 || r.x != x || r.y != -2 || r.w != 35 || r.h != 33) return null;
                    seen = true;
                }
                else if (!b.noInput && b.depth >= 0 && (b._isHover_listen || b.onMouseDown != null ||
                    b.onMouseDownRight != null) && r.x <= x + 17 && r.x + r.w > x + 17 &&
                    r.y <= 14 && r.y + r.h > 14) return null; // blocked portrait centre
            }
            if (!seen || !raw.StartsWith("<c=comp>", StringComparison.Ordinal)) return null;
            // All shipped locales include the localized speaker in this exact
            // two-line template. char.compOffline is a different, unseen label.
            string[] parts = raw[8..].Split("</c>\n", StringSplitOptions.None);
            if (parts.Length != 2 || string.IsNullOrWhiteSpace(parts[0]) ||
                string.IsNullOrWhiteSpace(parts[1])) return null;
            string text = parts[0] + " " + parts[1];
            foreach (char ch in text)
                if (char.IsControl(ch) || ch is '<' or '>' or '{' or '}' or '\u2028' or '\u2029') return null;
            return text;
        }
        catch { return null; }
    }

    private static bool Current(G g, Combat c) =>
        ReferenceEquals(beforeCombat, c) && ReferenceEquals(g.state?.route, c) &&
        g.metaRoute == null && g.state.routeOverride == null && c.routeOverride == null &&
        c.peekRouteOverride == null && !c.eyeballPeek && g.boxes is { Count: <= 4096 };

    // These native GetDisplayNumber methods return their fields directly.
    // Count same-key lookalikes toward ambiguity, but never call display
    // callbacks or State.EnumerateAllArtifacts (which mutates caches).
    private static (Counter? wheel, Counter? regenerator, Counter? generator, Counter? crosslink,
        Counter? distiller, Counter? overcharger, Counter? drum, Counter? engines) OwnedCounters(State s)
    {
        try
        {
            int wheels = 0, regenerators = 0, generators = 0, crosslinks = 0, distillers = 0, overchargers = 0,
                drums = 0, enginesSeen = 0;
            Flywheel? wheel = null;
            Regenerator? regenerator = null;
            OverclockedGenerator? generator = null;
            Crosslink? crosslink = null;
            HeatDistiller? distiller = null;
            Overcharger? overcharger = null;
            DakkaDrum? drum = null;
            DirtyEngines? engines = null;
            bool Inspect(List<Artifact>? items)
            {
                if (items == null || items.Count > 96) return false;
                foreach (var item in items)
                {
                    var type = item?.GetType();
                    if (type?.Name == nameof(Flywheel))
                    {
                        wheels++;
                        if (type == typeof(Flywheel)) wheel = (Flywheel)item!;
                    }
                    else if (type?.Name == nameof(Regenerator))
                    {
                        regenerators++;
                        if (type == typeof(Regenerator)) regenerator = (Regenerator)item!;
                    }
                    else if (type?.Name == nameof(OverclockedGenerator))
                    {
                        generators++;
                        if (type == typeof(OverclockedGenerator)) generator = (OverclockedGenerator)item!;
                    }
                    else if (type?.Name == nameof(Crosslink))
                    {
                        crosslinks++;
                        if (type == typeof(Crosslink)) crosslink = (Crosslink)item!;
                    }
                    else if (type?.Name == nameof(HeatDistiller))
                    {
                        distillers++;
                        if (type == typeof(HeatDistiller)) distiller = (HeatDistiller)item!;
                    }
                    else if (type?.Name == nameof(Overcharger))
                    {
                        overchargers++;
                        if (type == typeof(Overcharger)) overcharger = (Overcharger)item!;
                    }
                    else if (type?.Name == nameof(DakkaDrum))
                    {
                        drums++;
                        if (type == typeof(DakkaDrum)) drum = (DakkaDrum)item!;
                    }
                    else if (type?.Name == nameof(DirtyEngines))
                    {
                        enginesSeen++;
                        if (type == typeof(DirtyEngines)) engines = (DirtyEngines)item!;
                    }
                }
                return true;
            }
            if (!Inspect(s.artifacts) || s.characters is not { Count: <= 16 }) return default;
            foreach (var crew in s.characters)
                if (!Inspect(crew?.artifacts)) return default;
            return (
                wheels == 1 && wheel is { counter: >= 0 and < 10 } ? new Counter(wheel, wheel.counter) : null,
                regenerators == 1 && regenerator is { count: >= 0 and < 3 } ? new Counter(regenerator, regenerator.count) : null,
                // Turn-start progress carries across fights. Never derive it from the combat turn.
                generators == 1 && generator is { count: >= 0 and < 3 } ? new Counter(generator, generator.count) : null,
                // Crosslink.GetDisplayNumber returns count. OnPlayerAttack resets it at five.
                crosslinks == 1 && crosslink is { count: >= 0 and < 5 } ? new Counter(crosslink, crosslink.count) : null,
                // HeatDistiller displays turnCount, which persists across combat boundaries.
                distillers == 1 && distiller is { turnCount: >= 0 and < 3 } ? new Counter(distiller, distiller.turnCount) : null,
                // Overcharger carries progress across fights and resets when turn start grants Overdrive.
                overchargers == 1 && overcharger is { count: >= 0 and < 4 } ? new Counter(overcharger, overcharger.count) : null,
                // Both badges carry across fights. Drum counts Peri plays, Engines counts turn starts.
                drums == 1 && drum is { count: >= 0 and < 5 } ? new Counter(drum, drum.count) : null,
                enginesSeen == 1 && engines is { count: >= 0 and < 2 } ? new Counter(engines, engines.count) : null
            );
        }
        catch { return default; }
    }

    internal static (int? wheel, int? regenerator, int? generator, int? crosslink,
        int? distiller, int? overcharger, int? drum, int? engines) CaptureCounters(G g, Combat c)
    {
        try
        {
            if (beforeCounters is (null, null, null, null, null, null, null, null) || !Current(g, c))
                return default;
            var live = OwnedCounters(g.state);
            return (VisibleCounter(g, beforeCounters.wheel, live.wheel),
                    VisibleCounter(g, beforeCounters.regenerator, live.regenerator),
                    VisibleCounter(g, beforeCounters.generator, live.generator),
                    VisibleCounter(g, beforeCounters.crosslink, live.crosslink),
                    VisibleCounter(g, beforeCounters.distiller, live.distiller),
                    VisibleCounter(g, beforeCounters.overcharger, live.overcharger),
                    VisibleCounter(g, beforeCounters.drum, live.drum),
                    VisibleCounter(g, beforeCounters.engines, live.engines));
        }
        catch { return default; }
    }

    private static int? VisibleCounter(G g, Counter? before, Counter? after)
    {
        if (before is not { } prior || after is not { } live || !ReferenceEquals(prior.item, live.item) ||
            prior.count != live.count || live.item.animation != null) return null;
        // Character.Render uses RenderArtifactList with showCount enabled.
        // Require one matching visible icon at the position Artifact.Render used.
        var key = new UIKey(UK.artifact, 0, live.item.GetType().Name);
        bool seen = false;
        foreach (var box in g.boxes)
        {
            if (box?.key != key) continue;
            var r = box.rect;
            if (seen || r.w != 11 || r.h != 11 || !DialogueProjection.FullyVisible(r) ||
                r.x != live.item.lastScreenPos.x || r.y != live.item.lastScreenPos.y) return null;
            seen = true;
        }
        return seen ? live.count : null;
    }

    private static bool ValidBounds(Combat c, int? left, int? right) =>
        c.introTimer > 1 && double.IsFinite(c.introTimer) &&
        (left != null || right != null) && !(left >= right) &&
        left is not (< -2048 or > 2048) && right is not (< -2047 or > 2049);

    private static Walls? Limits(Combat c)
    {
        // AMove clamps the ship's origin to [leftWall, rightWall - parts.Count].
        // Report inclusive occupied columns, including empty ship slots.
        if (!ValidBounds(c, c.leftWall, c.rightWall) || c.wallDamage is < 0 or > 2048) return null;
        return new(c.leftWall, c.rightWall - 1, c.wallDamage ?? 0);
    }

    // AEnvironmentTurn compares ship.x < left or ship.x + parts.Count > right.
    // Export the first/last clear columns, independent of the TRAPPED badge.
    private static Forcefields? Fields(Combat c) =>
        c.GetType() == typeof(Combat) && ValidBounds(c, c.leftForcefield, c.rightForcefield)
            ? new(c.leftForcefield, c.rightForcefield - 1) : null;

    internal static Walls? CaptureWalls(G g, Combat c)
    {
        try
        {
            if (beforeWalls is not { } limits || !Current(g, c) || limits != Limits(c)) return null;
            var (left, right) = Markers(g, c, UK.wall_left, UK.wall_right, limits.first - 1, limits.last + 1);
            return left || right ? new(left ? limits.first : null, right ? limits.last : null, limits.damage) : null;
        }
        catch { return null; }
    }

    internal static Forcefields? CaptureForcefields(G g, Combat c)
    {
        try
        {
            if (beforeFields is not { } fields || !Current(g, c) || fields != Fields(c)) return null;
            // Both tractor markers sit one column left of the native value.
            // In particular, the RIGHT marker is on the last clear column.
            var (left, right) = Markers(g, c, UK.tractor_left, UK.tractor_right, fields.first - 1, fields.last);
            return left || right ? new(left ? fields.first : null, right ? fields.last : null) : null;
        }
        catch { return null; }
    }

    // Match Combat.RenderWalls and GetCamOffset without invoking game callbacks.
    private static (bool, bool) Markers(G g, Combat c, UK leftKey, UK rightKey, int? leftColumn, int? rightColumn)
    {
        double x = Combat.marginRect.x + Combat.arenaPos.x + Math.Round(162 - c.camX * 16);
        double y = Combat.marginRect.y + Combat.arenaPos.y + 62;
        bool root = false;
        Box? left = null, right = null;
        foreach (var b in g.boxes)
        {
            if (b?.key is not UIKey key) continue;
            if (key.k == UK.combat_root)
            {
                if (root || b.noInput || !ReferenceEquals(b.onInputPhase, c)) return default;
                root = true;
            }
            else if (key.k == leftKey)
            {
                if (left != null || leftColumn == null) return default;
                left = b;
            }
            else if (key.k == rightKey)
            {
                if (right != null || rightColumn == null) return default;
                right = b;
            }
        }
        bool Visible(Box? box, int? column) =>
            box?.key is { v: 0, str: null } && !box.noInput && column is int n &&
            (leftKey != UK.tractor_left || (box.depth == 1 && box._isHover_listen)) &&
            box.rect.w == 16 && box.rect.h == 50 && box.rect.x == x + 16 * n && box.rect.y == y &&
            DialogueProjection.FullyVisible(box.rect);
        return root ? (Visible(left, leftColumn), Visible(right, rightColumn)) : default;
    }

    internal static Rule? Capture(G g, Combat c)
    {
        try
        {
            if (beforeRule == null || c.modifier == null || !ReferenceEquals(before, c.modifier) ||
                !Current(g, c)) return null;
            bool warning = false, root = false;
            foreach (var b in g.boxes)
            {
                if (b?.key?.IsKey(UK.combat_root) == true)
                {
                    if (root || !ReferenceEquals(b.onInputPhase, c)) return null;
                    root = true;
                }
                if (b?.key?.IsKey(UK.env_modifier_warning) != true) continue;
                if (warning || !DialogueProjection.FullyVisible(b.rect)) return null;
                warning = true;
            }
            // Descriptive drift suppresses this line, never an action.
            return root && warning && beforeRule == Read(c, c.modifier) ? beforeRule : null;
        }
        catch { return null; }
    }

    private static Rule Read(Combat c, FightModifier modifier)
    {
        Type t = modifier.GetType();
        if (FeatureFlags.LocWithJibberish ||
            !(t == typeof(MAsteroidField) || t == typeof(MBinaryStar) || t == typeof(MConveyor) ||
              t == typeof(MIonStorm) || t == typeof(MMinefield) || t == typeof(MOneWall) ||
              t == typeof(MSolarFlare) || t == typeof(MSolarWind) || t == typeof(MSports) ||
              t == typeof(MStoneGuyWalls) || t == typeof(MTrapped) || t == typeof(MWalls)))
            return new(null, null);
        string key = "env." + t.Name;
        string? name = Localized(key + ".name");
        if (name == null || name.Length > 128 || name.Contains('{') || name.Contains('}'))
            return new(null, null);
        // Native GetTooltips selects by the live phase, not inferred parity.
        if (modifier is MBinaryStar binary)
        {
            if (binary.isGood != (c.turn % 2 == 1)) return new(name, null);
            if (!binary.isGood) key = "env.MBinaryStarBad";
        }
        string? template = Localized(key + ".desc");
        if (template == null) return new(name, null);
        string? desc = modifier switch
        {
            MSports => Fill(template, Localized("mSports.left"), "1"),
            MSolarWind wind => wind.dir is < -2048 or > 2048 or 0 ? null : Fill(template,
                Localized("env.MSolarWind.desc." + (wind.dir > 0 ? "right" : "left")),
                Math.Abs(wind.dir).ToString(CultureInfo.InvariantCulture)),
            // The native template always says right and sharp.
            MConveyor belt => belt.dir is > 0 and <= 2048 && c.wallDamage > 0
                ? Fill(template, belt.dir.ToString(CultureInfo.InvariantCulture)) : null,
            MIonStorm => MIonStorm.shieldSapAmount is > 0 and <= 2048
                ? Fill(template, MIonStorm.shieldSapAmount.ToString(CultureInfo.InvariantCulture)) : null,
            _ => Fill(template)
        };
        // MIonStorm.GetEnvironmentTurnActions skips c.turn == 0, before
        // AStartPlayerTurn increments the counter. The tooltip omits this.
        if (desc != null && modifier is MIonStorm) desc += " (Skips the opening turn.)";
        return new(name, desc is { Length: > 0 and <= 1024 } ? desc : null);
    }

    private static string? Localized(string key)
    {
        if (DB.currentLocale?.strings?.TryGetValue(key, out var raw) != true ||
            string.IsNullOrWhiteSpace(raw) || raw.Length > 2048) return null;
        var text = DialogueProjection.VisibleText(raw).ReplaceLineEndings(" ").Trim();
        foreach (char ch in text) if (char.IsControl(ch) || ch == '<' || ch == '>') return null;
        return text.Length > 0 ? text : null;
    }

    private static string? Fill(string template, params string?[] args)
    {
        for (int i = 0; i < args.Length; ++i)
        {
            var arg = args[i];
            string token = "{" + i + "}";
            if (arg == null || arg.Length > 128 || arg.Contains('{') || arg.Contains('}') ||
                !template.Contains(token, StringComparison.Ordinal)) return null;
            template = template.Replace(token, arg, StringComparison.Ordinal);
        }
        return template.Contains('{') || template.Contains('}') ? null : template;
    }
}
