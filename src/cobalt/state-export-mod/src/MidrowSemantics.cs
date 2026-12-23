using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace HuginStateExport;

/// <summary>
/// Optional descriptions of native public midrow rules and CURRENT ray geometry.
/// No action, tooltip, renderer, virtual drone callback, cache or RNG is invoked.
/// This does not forecast the order or outcome of a future resolution.
/// </summary>
internal static class MidrowSemantics
{
    private const int MaxRows = 64, MaxText = 2048, MaxBytes = 16384;
    private static readonly Dictionary<Type, string> NativeGlossary = new() {
        [typeof(AttackDrone)] = "drone", [typeof(CrystalDrone)] = "crystalDrone",
        [typeof(DualDrone)] = "dualDrone", [typeof(ShieldDrone)] = "shieldDrone",
        [typeof(EnergyDrone)] = "energyDrone", [typeof(JupiterDrone)] = "cannonDrone",
        [typeof(RepairKit)] = "repairKit", [typeof(SpaceMine)] = "spaceMine",
        [typeof(IndestructibleDrone)] = "indestructibleDrone",
        [typeof(SevenDrone)] = "sevenDrone", [typeof(FakeDrone)] = "fakeDrone",
        [typeof(Geode)] = "asteroidShard", [typeof(Football)] = "football",
        [typeof(FootballGoal)] = "footballGoal"
    };

    internal static bool NativeKind(StuffBase? thing)
        => thing != null && NativeGlossary.ContainsKey(thing.GetType());

    // The variant selects both the native icon/tooltip and the base damage.
    // Never infer it from the target, origin flag, or a modded subclass.
    private static bool Variant(StuffBase thing)
        => (thing.GetType() == typeof(AttackDrone) && ((AttackDrone)thing).upgraded)
        || (thing.GetType() == typeof(SpaceMine) && ((SpaceMine)thing).bigMine);

    private static string Key(string kind, bool variant)
        => variant && kind == "AttackDrone" ? "AttackDrone+"
            : variant && kind == "SpaceMine" ? "SpaceMineBig" : kind;

    internal static string Key(StuffBase thing) => Key(thing.GetType().Name, Variant(thing));

    // SpaceMine.GetActionsOnDestroyed and GetTooltips in 1.2.9 agree.
    // ASpaceMineAttack applies artifact modifiers and checks for a hit later.
    private static int MineBase(bool big) => big ? 3 : 2;

    // Ship.RenderPartUI deliberately hides brittle's icon/tooltip while this
    // flag is true. GetDamageModifier alone does not respect that visibility.
    internal static PDamMod VisibleModifier(Part part)
    {
        // The invincible glyph/tooltip replaces all damage-modifier glyphs
        // in Ship.RenderPartUI; the underlying modifier is not public here.
        if (part.invincible) return PDamMod.none;
        PDamMod value = part.GetDamageModifier();
        return part.brittleIsHidden && value == PDamMod.brittle ? PDamMod.none : value;
    }

    internal static Dictionary<string, object?> Build(State state, Combat combat)
    {
        var output = new Dictionary<string, object?> {
            ["source"] = "native_rules_current_geometry",
            ["scope"] = "current geometry only; base effects, not final damage or phase outcomes"
        };
        try
        {
            output["launch_ports"] = new Dictionary<string, object?> {
                ["you"] = Ports(state.ship), ["enemy"] = Ports(combat.otherShip)
            };
            var rows = new List<Dictionary<string, object?>>();
            foreach (var pair in combat.stuff.OrderBy(p => p.Key))
            {
                StuffBase thing = pair.Value;
                Type type = thing.GetType();
                // Missiles and ordinary rocks already have their own inventory
                // semantics. Do not duplicate a large asteroid field here.
                if (type == typeof(Missile) || type == typeof(Asteroid)) continue;
                if (rows.Count >= MaxRows) { output["truncated"] = true; break; }
                rows.Add(Current(thing, pair.Key, state, combat));
            }
            output["drones"] = rows;
            if (JsonSerializer.SerializeToUtf8Bytes(output).Length > MaxBytes)
            { output.Clear(); output["unavailable"] = "midrow_description_budget"; }
        }
        catch (Exception e)
        { output.Clear(); output["unavailable"] = e.GetType().Name; }
        return output;
    }

    internal static int[] Ports(Ship? ship)
    {
        if (ship?.parts == null) return Array.Empty<int>();
        return ship.parts.Select((part, index) => (part, index))
            .Where(p => p.part.type == PType.missiles && p.part.active)
            .Select(p => ship.x + p.index).Take(64).ToArray();
    }

    private static Dictionary<string, object?> Current(StuffBase thing, int column, State state, Combat combat)
    {
        Type type = thing.GetType();
        var targets = new List<Dictionary<string, object?>>();
        var row = new Dictionary<string, object?> {
            ["x"] = column, ["k"] = type.Name, ["key"] = Key(thing),
            ["known"] = NativeKind(thing), ["bubble"] = thing.bubbleShield,
            ["targets"] = targets
        };
        if (!NativeKind(thing))
        { row["reason"] = "unsupported_midrow_type"; return row; }
        row["invincible"] = type == typeof(IndestructibleDrone)
            || type == typeof(Football) || type == typeof(FootballGoal);
        if (thing.x != column)
        { row["known"] = false; row["reason"] = "midrow_position_mismatch"; return row; }
        void Ray(bool player, string effect)
        {
            var target = Target(player ? state.ship : combat.otherShip, player, column);
            target["effect"] = effect; targets.Add(target);
        }
        if (type == typeof(AttackDrone) || type == typeof(CrystalDrone))
        {
            row["behavior"] = "attack_each_turn";
            row["base_damage"] = type == typeof(AttackDrone) && ((AttackDrone)thing).upgraded ? 2 : 1;
            Ray(thing.targetPlayer, "attack");
        }
        else if (type == typeof(DualDrone))
        {
            row["behavior"] = "dual_attack_each_turn"; row["base_damage"] = 1;
            // DualDrone.GetActions mutates targetPlayer, then shoots enemy and
            // player in that order. Reading that one flag would omit one ray.
            Ray(false, "attack"); Ray(true, "attack");
        }
        else if (type == typeof(ShieldDrone) || type == typeof(EnergyDrone))
        {
            bool shield = type == typeof(ShieldDrone);
            row["behavior"] = shield ? "shield_beam_each_turn" : "energy_beam_each_turn";
            row["base_damage"] = 0; row["amount"] = 1;
            // Native AAttack.givesEnergy only queues AEnergy for player hits.
            Ray(thing.targetPlayer, shield ? "shield" : "energy_if_player");
        }
        else if (type == typeof(JupiterDrone))
        {
            row["behavior"] = "copies_player_attack";
            Ray(thing.targetPlayer, "conditional_copy");
        }
        else if (type == typeof(RepairKit))
        { row["behavior"] = "heal_destroyer_on_destroy"; row["amount"] = 2; }
        else if (type == typeof(SpaceMine))
        {
            row["behavior"] = "damage_destroyer_on_destroy";
            row["base_damage"] = MineBase(((SpaceMine)thing).bigMine);
        }
        else if (type == typeof(Geode))
        {
            // Native destruction queues player shard1 regardless of origin or
            // destroyer. This is no autonomous ray or guaranteed net gain.
            row["behavior"] = "shard_player_on_destroy"; row["amount"] = 1;
        }
        else if (type == typeof(Football))
        {
            row["behavior"] = "block_then_kick";
            row["immovable"] = false;
            row["displacement_per_damage"] = 1;
            row["player_hit_dir"] = -1; row["enemy_hit_dir"] = 1;
            row["bubble_prevents_nonpiercing_kick"] = true;
        }
        else if (type == typeof(FootballGoal))
        {
            row["behavior"] = "football_goal"; row["immovable"] = true;
            row["is_player_goal"] = ((FootballGoal)thing).isPlayerGoal;
        }
        else if (type == typeof(IndestructibleDrone) || type == typeof(SevenDrone))
            row["behavior"] = "no_autonomous_action";
        else
        { row["behavior"] = "unknown"; row["known"] = false; row["reason"] = "native_rule_unavailable"; }
        return row;
    }

    private static Dictionary<string, object?> Target(Ship? ship, bool player, int x)
    {
        // CombatUtils.RaycastGlobal(fromDrone:true) does not inspect midrow
        // blockers. Its hit test is exactly a non-empty part at this world x.
        Part? part = ship?.GetPartAtWorldX(x);
        var target = new Dictionary<string, object?> {
            ["side"] = player ? "you" : "enemy", ["x"] = x,
            ["part"] = part == null || part.type == PType.empty ? "miss" : part.type.ToString()
        };
        if (ship == null) { target["part"] = "unknown"; return target; }
        if (part != null && part.type != PType.empty)
        {
            PDamMod trait = VisibleModifier(part);
            if (trait != PDamMod.none) target["trait"] = trait.ToString();
            if (part.invincible) target["invincible"] = true;
            if (part.stunModifier != PStunMod.none) target["stun"] = part.stunModifier.ToString();
        }
        return target;
    }

    internal static Dictionary<string, object?> Definition(StuffBase thing)
        => Definition(thing.GetType().Name, Variant(thing),
                      NativeKind(thing), thing.GetType() == typeof(FootballGoal) ? ((FootballGoal)thing).isPlayerGoal : null);

    internal static Dictionary<string, object?> Definition(string kind, bool upgraded, bool nativeKind, bool? isPlayerGoal = null)
    {
        string key = Key(kind, upgraded);
        if (kind == "FootballGoal" && isPlayerGoal.HasValue)
            key += ":isPlayerGoal=" + (isPlayerGoal.Value ? "true" : "false");
        var row = new Dictionary<string, object?> { ["key"] = key, ["known"] = false };
        Type? type = NativeGlossary.Keys.FirstOrDefault(t => t.Name == kind);
        if (!nativeKind || type == null)
        { row["reason"] = "unsupported_midrow_type"; return row; }
        string glossary = type == typeof(AttackDrone) && upgraded ? "attackDroneMk2" : NativeGlossary[type];
        if (type == typeof(SpaceMine) && upgraded) glossary = "spaceMineBig";
        if (type == typeof(FootballGoal) && isPlayerGoal.HasValue)
            glossary = isPlayerGoal.Value ? "footballGoalGood" : "footballGoalBad";
        string? name = Locale("midrow." + glossary + ".name"), desc = Locale("midrow." + glossary + ".desc");
        if (name != null) row["name"] = Plain(name);
        if (desc == null) { row["reason"] = "localized_rule_unavailable"; return row; }
        try
        {
            string? amount = kind == "AttackDrone" ? (upgraded ? "2" : "1")
                : kind == "SpaceMine" ? MineBase(upgraded).ToString(CultureInfo.InvariantCulture)
                : kind == "CrystalDrone" || kind == "DualDrone" ? "1" : null;
            if (kind == "SpaceMine" && !desc.Contains("{0}", StringComparison.Ordinal))
            { row["reason"] = "unresolved_template"; return row; }
            desc = amount == null ? desc : string.Format(CultureInfo.InvariantCulture, desc, amount);
            if (desc.Contains('{') || desc.Contains('}'))
            { row["reason"] = "unresolved_template"; return row; }
            if (kind == "SpaceMine")
            {
                string localized = Plain(desc);
                const string caveat = " Base damage only. Checks the destroyer's ship at the mine's column on resolution. Artifacts and normal defenses apply.";
                if (localized.Length + caveat.Length > MaxText || !localized.Contains(amount!, StringComparison.Ordinal))
                { row["reason"] = "localized_rule_unavailable"; return row; }
                row["desc"] = localized + caveat;
                row["behavior"] = "damage_destroyer_on_destroy";
                row["base_damage"] = MineBase(upgraded);
                row["known"] = true;
                return row;
            }
            row["desc"] = Plain(desc); row["known"] = true;
            if (kind == "JupiterDrone") row["behavior"] = "copies_player_attack";
            if (kind == "RepairKit") row["behavior"] = "heal_destroyer_on_destroy";
            if (kind == "Geode") { row["behavior"] = "shard_player_on_destroy"; row["amount"] = 1; }
            if (kind == "Football")
            {
                row["behavior"] = "block_then_kick";
                // Native 1.2.9 ASpawn.Begin resolves invincibility before
                // bubbles. Football's bonk uses the launcher, not targetPlayer.
                const string football = " Shot order: blocks, then kicks before later queued shots; player hits move left, enemy hits move right, by damage columns."
                    + " A nonpiercing bubble hit pops the bubble without kicking."
                    + " Launch into the ball clears both bubbles. A non-invincible spawn is destroyed and kicks the ball 2 columns (3 for a heavy missile). Your launches kick left, enemy launches right. An invincible spawn wins instead."
                    + " Kicks use native midrow collision/wall rules; no volley outcome forecast.";
                string localized = Plain(desc);
                if (localized.Length + football.Length <= MaxText)
                    row["desc"] = localized + football;
            }
            if (kind == "FootballGoal")
            {
                row["behavior"] = "football_goal";
                if (isPlayerGoal.HasValue) row["is_player_goal"] = isPlayerGoal.Value;
                row["desc"] = Plain(desc) + " Shot-invincible and immovable. Position and native isPlayerGoal are shown in current midrow context; encounter-specific goal effects apply.";
            }
        }
        catch (FormatException) { row["reason"] = "unresolved_template"; }
        return row;
    }

    private static string? Locale(string key)
        => !FeatureFlags.LocWithJibberish && DB.currentLocale?.strings?.TryGetValue(key, out string? value) == true &&
            !string.IsNullOrWhiteSpace(value) && value.Length <= MaxText ? value : null;
    private static string Plain(string text)
    {
        var output = new StringBuilder(text.Length); bool tag = false;
        foreach (char c in text)
        { if (c == '<') tag = true; else if (c == '>' && tag) tag = false; else if (!tag) output.Append(char.IsWhiteSpace(c) ? ' ' : c); }
        return output.ToString().Trim();
    }
}
