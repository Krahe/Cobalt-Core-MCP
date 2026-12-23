using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Text.Json;

namespace HuginStateExport;

/// <summary>
/// Optional public rule text. Reads owned lists, current enemy part intents,
/// native metadata and the locale. Never calls GetActions/GetTooltips/Render, artifact
/// callbacks, State.EnumerateAllArtifacts (which refreshes caches), or RNG.
/// Captured faces must already have passed their caller's visibility checks.
/// No field here certifies a target, geometry, readiness or input authority.
/// </summary>
internal static class RuleDefinitions
{
    private const int MaxArtifacts = 96, MaxStatuses = 128, MaxText = 2048;
    private const string AutododgeSupplement = "Triggers on non-beam shots that would hit this ship, including drone shots. Falling missiles and beams do not trigger it. Movement restrictions still apply.";
    private static readonly string[] StatusKeys = Enum.GetNames(typeof(Status));
    private static readonly Dictionary<string, Regex> EffectNames = StatusKeys.ToDictionary(
        key => key, key => new Regex(@"(?<![A-Za-z0-9_])" + Regex.Escape(key) + @"(?![A-Za-z_])", RegexOptions.CultureInvariant));
    private static readonly Dictionary<string, Regex> LocalizedNames = new(StringComparer.Ordinal);

    internal static Dictionary<string, object?> Build(State state, Combat? combat = null,
        IEnumerable<Dictionary<string, object?>>? renderedFaces = null)
    {
        var result = new Dictionary<string, object?> { ["source"] = "native_locale", ["status_amount"] = "N = status amount; heatTrigger/shardMax are ship-specific" };
        try
        {
            var statuses = new SortedSet<string>(StringComparer.Ordinal);
            var alternateGlossaries = new HashSet<string>(StringComparer.Ordinal);
            var artifacts = new List<Dictionary<string, object?>>();
            bool truncated = false;
            var midrow = new List<Dictionary<string, object?>>();
            var midrowKeys = new HashSet<string>(StringComparer.Ordinal);
            void MidrowRule(Dictionary<string, object?> row)
            {
                string key = (string)row["key"]!;
                if (!midrowKeys.Add(key)) return;
                if (midrow.Count >= 64) { truncated = true; return; }
                midrow.Add(row);
            }
            var keys = new HashSet<string>(StringComparer.Ordinal);
            void Owned(Artifact? artifact)
            {
                if (artifact == null) return;
                string key = artifact.GetType().Name; // Artifact.Key is this exact native implementation.
                if (artifacts.Count >= MaxArtifacts) { if (!keys.Contains(key)) truncated = true; return; }
                if (!keys.Add(key)) return;
                // The native HARDMODE tooltip uses a tier-specific locale key.
                // Read the owned artifact's level without invoking GetExtraTooltips.
                var row = artifact.GetType() == typeof(HARDMODE) && artifact is HARDMODE tier
                    ? tier.difficulty is >= 1 and <= 3
                        ? LocalizedRule("artifact", key, "_" + tier.difficulty.ToString(CultureInfo.InvariantCulture) + ".desc")
                        : new Dictionary<string, object?> { ["key"] = key, ["known"] = false, ["reason"] = "localized_rule_unavailable" }
                    : LocalizedRule("artifact", key);
                // A modded type reusing a native key must not inherit a native claim.
                if (artifact.GetType().Assembly != typeof(Artifact).Assembly)
                { row.Remove("name"); row.Remove("desc"); row["known"] = false; row["reason"] = "unsupported_artifact_type"; }
                artifacts.Add(row);
                if (row.TryGetValue("desc", out var desc) && desc is string text) ReferencedText(text, statuses);
                // Artifact.GetTooltips reads this same public static metadata.
                // Do not call virtual GetExtraTooltips (may reveal hidden state).
                if (artifact.GetType().Assembly == typeof(Artifact).Assembly && DB.artifactMetas != null &&
                    DB.artifactMetas.TryGetValue(key, out var meta) && meta.extraGlossary != null)
                    foreach (string glossary in meta.extraGlossary.Take(MaxStatuses))
                    {
                        if (glossary == null || !glossary.StartsWith("status.", StringComparison.Ordinal)) continue;
                        string id = glossary.Substring(7).Split('.')[0];
                        // TTGlossary.BuildIconAndText: e.g. BerserkerDrive's
                        // status.powerdriveAlt is an alternate tooltip for
                        // powerdrive, not a second status. Only interpret this
                        // suffix in glossary metadata for a real native key.
                        if (id.EndsWith("Alt", StringComparison.Ordinal) && EffectNames.ContainsKey(id[..^3]))
                            alternateGlossaries.Add(id[..^3]);
                        else statuses.Add(id);
                    }
            }
            if (state.artifacts != null)
            {
                if (state.artifacts.Count > MaxArtifacts) truncated = true;
                foreach (var a in state.artifacts.Take(MaxArtifacts)) Owned(a);
            }
            if (state.characters != null)
            {
                if (state.characters.Count > 16) truncated = true;
                foreach (var character in state.characters.Take(16))
                    if (character?.artifacts != null)
                    {
                        if (character.artifacts.Count > MaxArtifacts) truncated = true;
                        foreach (var a in character.artifacts.Take(MaxArtifacts)) Owned(a);
                    }
            }
            artifacts.Sort((a, b) => StringComparer.Ordinal.Compare((string)a["key"]!, (string)b["key"]!));
            result["ship"] = LocalizedRule("ship", state.ship?.key ?? "?");
            result["artifacts"] = artifacts;
            void Active(Ship? ship)
            {
                if (ship?.statusEffects == null) return;
                if (ship.statusEffects.Count > MaxStatuses) truncated = true;
                foreach (var pair in ship.statusEffects.Take(MaxStatuses))
                    if (pair.Value != 0) statuses.Add(pair.Key.ToString());
            }
            Active(state.ship); Active(combat?.otherShip);
            // Mirror the public fields in Projection.WriteIntent. Do not
            // inspect the AI, queued actions, player parts or mod callbacks.
            // A glossary entry is a definition, not an active status or a
            // prediction that an on-hit effect will land.
            if (combat?.otherShip?.parts is { } parts)
            {
                if (parts.Count > 1024) truncated = true;
                foreach (var part in parts.Take(1024))
                {
                    switch (part?.intent)
                    {
                        case IntentStatus buff when buff.GetType() == typeof(IntentStatus):
                            statuses.Add(buff.status.ToString());
                            break;
                        case IntentAttack shot when shot.GetType() == typeof(IntentAttack) && shot.status.HasValue:
                            statuses.Add(shot.status.Value.ToString());
                            break;
                    }
                }
            }
            // A launch hint does not reveal a payload. Only deployed objects
            // and visible card faces supply midrow glossary entries.
            if (combat?.stuff != null)
                foreach (var thing in combat.stuff.Values.Take(1024))
                    if (MidrowSemantics.NativeKind(thing) ||
                        (thing?.GetType().Name.Contains("Drone", StringComparison.Ordinal) == true))
                        MidrowRule(MidrowSemantics.Definition(thing!));
            if (renderedFaces != null)
                foreach (var face in renderedFaces.Take(96))
                {
                    if (face == null) continue;
                    if (face.TryGetValue("spawns", out var spawns) && spawns is IEnumerable<Dictionary<string, object?>> spawnRows)
                        foreach (var spawn in spawnRows.Take(64))
                            if (spawn.TryGetValue("kind", out var kind) && kind is string nativeType &&
                                (nativeType.Contains("Drone", StringComparison.Ordinal) || nativeType == "RepairKit" || nativeType == "Geode"
                                    || nativeType == "Football" || nativeType == "FootballGoal" || nativeType == "SpaceMine"))
                            {
                                bool native = spawn.TryGetValue("native_kind", out var exact) && exact is true;
                                spawn.TryGetValue("upgraded", out var variant);
                                if (nativeType == "SpaceMine" && native && variant is not bool)
                                {
                                    // A missing size cannot establish base damage.
                                    MidrowRule(new() { ["key"] = "SpaceMine?", ["known"] = false,
                                        ["reason"] = "mine_variant_unavailable" });
                                    continue;
                                }
                                MidrowRule(MidrowSemantics.Definition(nativeType, variant is true, native));
                            }
                    if (face.TryGetValue("effects", out var effects) && effects is IEnumerable<string> list)
                        foreach (string text in list.Take(64))
                            if (text != null && text.Length <= MaxText)
                            {
                                foreach (string key in StatusKeys) if (EffectNames[key].IsMatch(text)) statuses.Add(key);
                                if (text.Contains("shardCost", StringComparison.Ordinal)) statuses.Add("shard");
                                if (text.Contains("allMidrow->Geodes", StringComparison.Ordinal))
                                    MidrowRule(MidrowSemantics.Definition("Geode", false, true));
                            }
                    foreach (string field in new[] { "desc", "details" })
                        if (face.TryGetValue(field, out var desc) && desc is string text && text.Length <= MaxText)
                            ReferencedText(text, statuses);
                }
            // Prefer the amount-aware rule when also mentioned directly.
            // Keep one entry per canonical key for the reader's rule cache.
            alternateGlossaries.ExceptWith(statuses);
            statuses.UnionWith(alternateGlossaries);
            result["statuses"] = statuses.Take(MaxStatuses)
                .Select(key => alternateGlossaries.Contains(key)
                    ? LocalizedRule("status", key, ".desc.alt") : StatusRule(key)).ToList();
            midrow.Sort((a, b) => StringComparer.Ordinal.Compare((string)a["key"]!, (string)b["key"]!));
            result["midrow"] = midrow;
            if (truncated || statuses.Count > MaxStatuses) result["truncated"] = true;
        }
        catch (Exception e)
        {
            // Optional descriptions never make a primary combat export fail.
            result["unavailable"] = e.GetType().Name;
        }
        Bound(result);
        return result;
    }

    private static void Bound(Dictionary<string, object?> result)
    {
        // The surrounding primary export has a strict 64KB reader bound.
        // Pathological/modded locale text must not consume that entire budget.
        const int maxBytes = 16384;
        try
        {
            int Size() => JsonSerializer.SerializeToUtf8Bytes(result).Length;
            if (Size() <= maxBytes) return;
            result["truncated"] = true;
            foreach (string section in new[] { "statuses", "artifacts", "midrow" })
            {
                if (!result.TryGetValue(section, out var value) || value is not List<Dictionary<string, object?>> rows) continue;
                foreach (var row in rows.AsEnumerable().Reverse())
                {
                    if (Size() <= maxBytes) return;
                    row.Remove("desc"); row["known"] = false; row["reason"] = "description_budget";
                }
                while (rows.Count > 0 && Size() > maxBytes) rows.RemoveAt(rows.Count - 1);
            }
            if (Size() <= maxBytes) return;
        }
        catch { }
        result.Clear(); result["unavailable"] = "description_budget";
    }

    private static Dictionary<string, object?> LocalizedRule(string kind, string key, string description = ".desc")
    {
        var row = new Dictionary<string, object?> { ["key"] = key, ["known"] = false };
        string? name = Locale(kind + "." + key + ".name");
        string? desc = Locale(kind + "." + key + description);
        if (name != null) row["name"] = Plain(name);
        string? plain = desc == null ? null : Plain(desc);
        if (desc == null || string.IsNullOrEmpty(plain)) row["reason"] = "localized_rule_unavailable";
        else if (desc.Contains('{') || desc.Contains('}')) row["reason"] = "unresolved_template";
        else { row["desc"] = plain; row["known"] = true; }
        return row;
    }

    internal static Dictionary<string, object?> StatusRule(string key)
    {
        var row = new Dictionary<string, object?> { ["key"] = key, ["known"] = false };
        string? name = Locale("status." + key + ".name");
        if (name != null) row["name"] = Plain(name);
        string? desc = Locale("status." + key + (key == "heat" ? ".simple" : ".desc"));
        if (desc == null) { row["reason"] = "localized_rule_unavailable"; return row; }
        try
        {
            object[] args = key == "evade" ? new object[] { Keyboard("A"), Keyboard("D") }
                : key == "droneShift" ? new object[] { Keyboard("Q"), Keyboard("E") }
                : new object[] { key == "heat" ? "heatTrigger" : key == "shard" ? "shardMax" : "N" };
            string rendered = Plain(string.Format(CultureInfo.InvariantCulture, desc, args));
            if (key == "autododgeLeft" || key == "autododgeRight")
            {
                // Native AAttack applies this to non-beam ship hits even when
                // fired by a drone. AMissileHit follows a separate hit path.
                // Keep the native locale text and append only after it has
                // resolved; an absent/malformed rule cannot become known from
                // this supplement alone. The existing display bound still holds.
                if (rendered.Length == 0)
                { row["reason"] = "localized_rule_unavailable"; return row; }
                rendered += " " + AutododgeSupplement;
                if (rendered.Length > MaxText)
                { row["reason"] = "description_budget"; return row; }
            }
            row["desc"] = rendered;
            row["known"] = true;
        }
        catch (FormatException) { row["reason"] = "unresolved_template"; }
        return row;
    }

    private static string Keyboard(string key) => Plain(Locale("keyboardKey." + key) ?? key);
    private static string? Locale(string key)
    {
        // Loc.T/GetLocString record missing strings; a dictionary read does not.
        if (FeatureFlags.LocWithJibberish) return null;
        return DB.currentLocale?.strings?.TryGetValue(key, out var text) == true &&
            !string.IsNullOrWhiteSpace(text) && text.Length <= MaxText ? text : null;
    }
    private static void ReferencedText(string text, SortedSet<string> statuses)
    {
        string plain = Plain(text);
        foreach (string key in StatusKeys)
        {
            string? label = Locale("status." + key + ".name");
            if (label == null) continue;
            string name = Plain(label);
            if (name.Length == 0) continue;
            if (!LocalizedNames.TryGetValue(name, out var pattern))
            {
                if (LocalizedNames.Count >= 256) LocalizedNames.Clear();
                LocalizedNames[name] = pattern = new Regex(@"(?<![\p{L}\p{N}_])" + Regex.Escape(name) + @"(?![\p{L}_])", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
            }
            if (pattern.IsMatch(plain))
                statuses.Add(key);
        }
    }
    private static string Plain(string text)
    {
        var output = new StringBuilder(text.Length); bool tag = false;
        foreach (char c in text)
        { if (c == '<') tag = true; else if (c == '>' && tag) tag = false; else if (!tag) output.Append(char.IsWhiteSpace(c) ? ' ' : c); }
        return output.ToString().Trim();
    }
}
