using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text.Json;
using HarmonyLib;

namespace HuginStateExport;

/// <summary>
/// Observes mutations made by native code during an accepted end-turn sequence.
/// No event is a predicted outcome, and no record grants input authority. Damage
/// events describe the outer observed call; an artifact may act inside that call.
/// </summary>
internal static class ResolutionJournal
{
    internal const int MaxEvents = 32;
    private static State? owner;
    private static Combat? combat;
    private static string? combatId;
    private static Record? active;
    private static Dictionary<string, object?>? completed;
    private static long nextId;
    private static long lastPublishTick = long.MinValue;
    private static int damageDepth;
    private static bool hooksApplied, hooksComplete;

    internal static string ResolutionPath => Path.Combine(Path.GetDirectoryName(Exporter.StatePath) ?? ".", "resolution.json");

    private sealed class Record
    {
        internal required long Id;
        internal required int Turn;
        internal required string Enemy;
        internal required Values Before;
        internal required long Started;
        internal readonly List<Dictionary<string, object?>> Events = new();
        internal int Omitted;
        internal bool Coverage;
        internal string? Reason;
    }

    public sealed class EndTurnScope
    {
        internal required State State;
        internal required Combat Combat;
        internal required Values Before;
        internal required long Started;
        internal bool Finished;
    }

    public sealed class ChangeScope
    {
        internal required State State;
        internal required Combat Combat;
        internal required Values Before;
        internal required string Kind;
        internal required string Source;
        internal long RecordId;
        internal int? WorldX;
        internal string? Missile;
        internal bool Damage, Outermost, Finished;
    }

    internal readonly record struct Values(int X, int Hull, int Shield, int TempShield, int Heat)
    {
        internal static Values Read(State s) => new(s.ship.x, s.ship.hull,
            s.ship.Get(Status.shield), s.ship.Get(Status.tempShield), s.ship.Get(Status.heat));
        internal Dictionary<string, object?> Json() => new() {
            ["x"] = X, ["hull"] = Hull, ["shield"] = Shield,
            ["tempShield"] = TempShield, ["heat"] = Heat
        };
    }

    public static void Init()
    {
        owner = null; combat = null; combatId = null;
        active = null; completed = null; damageDepth = 0; nextId = 0;
        lastPublishTick = long.MinValue;
        // Hook installation happens after Exporter.Init. Existing patches may
        // remain installed in a test reinitialisation, so retain their status.
        Publish(null);
    }

    public static void Track(Combat c, State s)
    {
        if (ReferenceEquals(owner, s) && ReferenceEquals(combat, c)) return;
        owner = s; combat = c; combatId = Exporter.CombatId(c);
        active = null; completed = null; damageDepth = 0;
        lastPublishTick = long.MinValue;
        // Replace durable history before any new scene can be published. A
        // RAM-only reset would allow the consumer to join the previous combat's
        // still-fresh record to this combat's first rendered scene.
        Publish(s);
    }

    private static bool Current(Combat c, State s)
        => active != null && ReferenceEquals(owner, s) && ReferenceEquals(combat, c);

    public static EndTurnScope? BeginEndTurn(Combat c, State s)
    {
        try
        {
            Track(c, s);
            if (!c.isPlayerTurn || s.ship == null || s.ship.hull <= 0 || active != null) return null;
            return new EndTurnScope { State = s, Combat = c, Before = Values.Read(s),
                Started = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
        }
        catch (Exception e) { Gap("end_turn_capture", e); return null; }
    }

    public static void EndTurnFinished(EndTurnScope? scope, Exception? error = null)
    {
        if (scope == null) return;
        if (scope.Finished) { if (error != null) Gap("end_turn_threw", error); return; }
        scope.Finished = true;
        try
        {
            // Native AEndTurn returns early when another AEndTurn is queued.
            // It is accepted only after the actual true-to-false transition.
            if (!ReferenceEquals(owner, scope.State) || !ReferenceEquals(combat, scope.Combat)
                || scope.Combat.isPlayerTurn) return;
            // Clear prior history before any optional metadata can fail.
            completed = null;
            lastPublishTick = long.MinValue;
            // The native true-to-false transition is already observed. Expire
            // the preceding result on disk now, not at the next render cadence.
            Publish(scope.State);
            active = new Record { Id = ++nextId, Turn = scope.Combat.turn,
                Enemy = Bounded(scope.Combat.otherShip?.ai?.Key() ?? "unknown", 128),
                Before = scope.Before, Started = scope.Started,
                Coverage = hooksApplied && hooksComplete };
            if (!active.Coverage) active.Reason = "observer_hooks_not_verified";
            if (error != null)
            {
                Gap("end_turn_threw", error);
                Finish(scope.Combat, scope.State, "interrupted", false);
            }
        }
        catch (Exception e) { Gap("end_turn_commit", e); }
    }

    public static ChangeScope? BeginDamage(Ship ship, State s, Combat c, bool normal, int? worldX = null)
    {
        try
        {
            if (!Current(c, s) || !ReferenceEquals(ship, s.ship)) return null;
            // DirectHullDamage is called by NormalDamage. Artifact callbacks
            // can nest further damage calls too. Retain only the outer observed
            // before/after event, never several overlapping damage totals.
            var scope = new ChangeScope { State = s, Combat = c, Before = Values.Read(s),
                Kind = "damage", Source = Source(c, normal ? "NormalDamage" : "DirectHullDamage"),
                RecordId = active!.Id, Damage = true, Outermost = damageDepth == 0,
                WorldX = worldX };
            if (c.currentCardAction is AMissileHit hit && c.stuff.TryGetValue(hit.worldX, out var thing)
                && thing is Missile missile)
                scope.Missile = Bounded(missile.missileType.ToString(), 64);
            damageDepth++;
            return scope;
        }
        catch (Exception e) { Gap("damage_capture", e); return null; }
    }

    public static ChangeScope? BeginMove(AMove move, State s, Combat c)
    {
        try
        {
            if (!Current(c, s) || !move.targetPlayer) return null;
            return new ChangeScope { State = s, Combat = c, Before = Values.Read(s), Kind = "move",
                Source = "AMove", RecordId = active!.Id, Outermost = true };
        }
        catch (Exception e) { Gap("move_capture", e); return null; }
    }

    public static void FinishChange(ChangeScope? scope, Exception? error = null)
    {
        if (scope == null) return;
        if (scope.Finished) { if (error != null) Gap(scope.Kind + "_threw", error); return; }
        scope.Finished = true;
        try
        {
            if (!Current(scope.Combat, scope.State) || active!.Id != scope.RecordId) return;
            if (error != null) Gap(scope.Kind + "_threw", error);
            if (!scope.Outermost) return;
            Values after = Values.Read(scope.State);
            bool changed = scope.Kind == "move" ? scope.Before.X != after.X
                : scope.Before.Hull != after.Hull || scope.Before.Shield != after.Shield
                    || scope.Before.TempShield != after.TempShield;
            if (!changed) return;
            var row = new Dictionary<string, object?> {
                ["kind"] = scope.Kind, ["source"] = scope.Source,
                ["before"] = scope.Before.Json(), ["after"] = after.Json()
            };
            if (scope.WorldX.HasValue) row["world_x"] = scope.WorldX.Value;
            if (scope.Missile != null) row["missile"] = scope.Missile;
            if (active.Events.Count == MaxEvents)
            {
                // Retain the tail: the final impact is precisely the event a
                // terminal observer needs. Aggregate endpoints still cover the
                // entire resolution, including these older evicted events.
                active.Events.RemoveAt(0);
                active.Omitted++; active.Coverage = false; active.Reason ??= "event_limit";
            }
            active.Events.Add(row);
        }
        catch (Exception e) { Gap("change_commit", e); }
        finally
        {
            // Also runs for native exceptions and stale scopes. Never leave
            // future direct damage hidden behind a leaked nesting counter.
            if (scope.Damage && damageDepth > 0) damageDepth--;
        }
    }

    public static void FinishSettled(Combat c, State s)
    {
        try { if (Current(c, s)) Finish(c, s, "next_player_turn", true); }
        catch (Exception e) { Gap("settled_capture", e); }
    }

    public static void FinishTerminal(Combat c, State s)
    {
        try
        {
            if (Current(c, s))
            {
                string completion = s.ship.hull <= 0 ? "loss" : c.otherShip?.hull <= 0 ? "win" : "left";
                Finish(c, s, completion, completion != "left");
            }
        }
        catch (Exception e) { Gap("terminal_capture", e); }
    }

    public static void FinishLeft(Combat c, State s)
    {
        try
        {
            if (Current(c, s)) Finish(c, s, s.ship.hull <= 0 ? "loss"
                : c.otherShip?.hull <= 0 ? "win" : "left", false);
        }
        catch (Exception e) { Gap("leaving_capture", e); }
    }

    private static void Finish(Combat c, State s, string completion, bool complete)
    {
        var record = active;
        if (record == null || !ReferenceEquals(owner, s) || !ReferenceEquals(combat, c)) return;
        Values after = Values.Read(s);
        if (damageDepth > 0) { record.Coverage = false; record.Reason ??= "sealed_inside_damage_callback"; }
        long observedHull = 0, observedX = 0;
        foreach (var row in record.Events)
        {
            var before = (Dictionary<string, object?>)row["before"]!;
            var end = (Dictionary<string, object?>)row["after"]!;
            if ((string)row["kind"]! == "damage") observedHull += (int)end["hull"]! - (int)before["hull"]!;
            else observedX += (int)end["x"]! - (int)before["x"]!;
        }
        if (record.Omitted == 0 && (observedHull != (long)after.Hull - record.Before.Hull
            || observedX != (long)after.X - record.Before.X))
        { record.Coverage = false; record.Reason ??= "endpoint_change_outside_observed_hooks"; }
        if (!complete) { record.Coverage = false; record.Reason ??= "resolution_left_before_settle"; }
        completed = new Dictionary<string, object?> {
            ["id"] = record.Id, ["turn"] = record.Turn, ["enemy"] = record.Enemy,
            ["before"] = record.Before.Json(), ["after"] = after.Json(),
            ["completion"] = completion, ["complete"] = complete,
            ["events"] = record.Events.ToArray(), ["events_omitted"] = record.Omitted,
            ["coverage_complete"] = record.Coverage,
            ["started_ms"] = record.Started, ["completed_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()
        };
        if (record.Reason != null) completed["incomplete_reason"] = record.Reason;
        active = null; damageDepth = 0; lastPublishTick = long.MinValue;
    }

    public static Dictionary<string, object?>? SnapshotFor(State s)
    {
        if (!ReferenceEquals(owner, s) || completed == null) return null;
        // No mutable native references enter the record. Copy every mutable
        // container too, so a consumer cannot alter the retained record.
        return (Dictionary<string, object?>)Clone(completed)!;
    }

    private static object? Clone(object? value)
    {
        if (value is Dictionary<string, object?> source)
        {
            var copy = new Dictionary<string, object?>();
            foreach (var pair in source) copy[pair.Key] = Clone(pair.Value);
            return copy;
        }
        if (value is Array array)
        {
            var copy = new object?[array.Length];
            for (int i = 0; i < array.Length; i++) copy[i] = Clone(array.GetValue(i));
            return copy;
        }
        return value;
    }

    public static void Publish(State? s)
    {
        try
        {
            if (!ReferenceEquals(owner, s))
            { owner = s; combat = null; combatId = null; active = null; completed = null; damageDepth = 0; lastPublishTick = long.MinValue; }
            long tick = Environment.TickCount64;
            if (lastPublishTick != long.MinValue && tick - lastPublishTick < Exporter.HeartbeatIntervalMs) return;
            var envelope = new Dictionary<string, object?> {
                ["v"] = 1, ["producer_pid"] = Exporter.ProducerPid,
                ["session_id"] = Exporter.SessionId, ["ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                ["combat_id"] = combatId, ["resolution"] = s == null ? null : SnapshotFor(s)
            };
            byte[] data = JsonSerializer.SerializeToUtf8Bytes(envelope);
            if (data.Length > 65536) throw new IOException("Resolution sidecar exceeded bound");
            Exporter.AtomicWrite(ResolutionPath, data);
            lastPublishTick = tick;
        }
        catch (Exception e)
        {
            Gap("resolution_publish", e);
            try { File.Delete(ResolutionPath); } catch { }
        }
    }

    private static string Source(Combat c, string method)
        => Bounded(method + " during " + (c.currentCardAction?.GetType().Name ?? "unknown action"), 128);
    private static string Bounded(string value, int maximum) => value.Length <= maximum ? value : value.Substring(0, maximum);
    private static void Gap(string reason, Exception? error = null)
    {
        if (active != null) { active.Coverage = false; active.Reason ??= Bounded(reason, 256); }
        if (error != null) Log.Error("resolution " + reason, error);
    }

    public static void Apply(Harmony harmony)
    {
        hooksApplied = true; hooksComplete = true;
        Patch(harmony, typeof(AEndTurn), nameof(AEndTurn.Begin), new[] { typeof(G), typeof(State), typeof(Combat) },
            nameof(EndTurnPrefix), nameof(EndTurnPostfix), nameof(EndTurnFinalizer));
        Patch(harmony, typeof(Ship), nameof(Ship.NormalDamage), new[] { typeof(State), typeof(Combat), typeof(int), typeof(int?), typeof(bool) },
            nameof(NormalDamagePrefix), nameof(ChangePostfix), nameof(ChangeFinalizer));
        Patch(harmony, typeof(Ship), nameof(Ship.DirectHullDamage), new[] { typeof(State), typeof(Combat), typeof(int) },
            nameof(DirectDamagePrefix), nameof(ChangePostfix), nameof(ChangeFinalizer));
        Patch(harmony, typeof(AMove), nameof(AMove.Begin), new[] { typeof(G), typeof(State), typeof(Combat) },
            nameof(MovePrefix), nameof(ChangePostfix), nameof(ChangeFinalizer));
        Patch(harmony, typeof(State), nameof(State.EndRun), Type.EmptyTypes, nameof(EndRunPrefix), null, null);
    }

    private static void Patch(Harmony harmony, Type type, string method, Type[] args, string prefix, string? postfix, string? finalizer)
    {
        try
        {
            var target = AccessTools.DeclaredMethod(type, method, args);
            if (target == null) throw new MissingMethodException(type.Name, method);
            harmony.Patch(target, new HarmonyMethod(typeof(ResolutionJournal), prefix),
                postfix == null ? null : new HarmonyMethod(typeof(ResolutionJournal), postfix),
                finalizer: finalizer == null ? null : new HarmonyMethod(typeof(ResolutionJournal), finalizer));
            Log.Info("patched resolution " + type.Name + "." + method);
        }
        catch (Exception e) { hooksComplete = false; Gap("hook_missing", e); }
    }

    public static void EndTurnPrefix(State s, Combat c, out EndTurnScope? __state) => __state = BeginEndTurn(c, s);
    public static void EndTurnPostfix(EndTurnScope? __state) => EndTurnFinished(__state);
    public static Exception? EndTurnFinalizer(Exception? __exception, EndTurnScope? __state)
    { EndTurnFinished(__state, __exception); return __exception; }
    public static void NormalDamagePrefix(Ship __instance, State s, Combat c, int? maybeWorldGridX, out ChangeScope? __state)
        => __state = BeginDamage(__instance, s, c, true, maybeWorldGridX);
    public static void DirectDamagePrefix(Ship __instance, State s, Combat c, out ChangeScope? __state)
        => __state = BeginDamage(__instance, s, c, false);
    public static void MovePrefix(AMove __instance, State s, Combat c, out ChangeScope? __state)
        => __state = BeginMove(__instance, s, c);
    public static void ChangePostfix(ChangeScope? __state) => FinishChange(__state);
    public static Exception? ChangeFinalizer(Exception? __exception, ChangeScope? __state)
    { FinishChange(__state, __exception); return __exception; }
    public static void EndRunPrefix(State __instance)
    {
        try { if (__instance.route is Combat c) FinishTerminal(c, __instance); }
        catch (Exception e) { Gap("end_run_capture", e); }
    }
}
