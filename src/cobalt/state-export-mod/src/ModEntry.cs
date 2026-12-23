using System;
using HarmonyLib;

namespace HuginStateExport;

/// <summary>
/// Nickel entry point. Nickel constructs Mod subclasses through DI and accepts a
/// parameterless constructor (PluginManager AssemblyPluginLoader picks the constructor
/// whose parameters it can all inject; zero parameters qualifies).
///
/// LoadPhase is AfterGameAssembly (nickel.json), so CobaltCore types are loadable here.
/// We deliberately use no Nickel API beyond the base class: fewer seams to drift.
/// </summary>
public sealed class ModEntry : Nickel.Mod
{
    public const string HarmonyId = "hugin.stateexport";

    public ModEntry()
    {
        try
        {
            Exporter.Init();
            SceneExporter.Init();
            var harmony = new Harmony(HarmonyId);
            Hooks.Apply(harmony);
            RenderedCardEffects.Apply(harmony);
            ResolutionJournal.Apply(harmony);
            Log.Info("HuginStateExport loaded; writing to " + Exporter.StatePath);
        }
        catch (Exception e)
        {
            // Never throw into Nickel/the game: a failed patch means no export, nothing else.
            Log.Error("init", e);
        }
    }
}

internal static class Hooks
{
    public static void Apply(Harmony harmony)
    {
        TryPatch(harmony, "Combat.Update",
            () => AccessTools.DeclaredMethod(typeof(Combat), nameof(Combat.Update), new[] { typeof(G) }),
            prefix: null,
            postfix: nameof(CombatUpdatePostfix));

        TryPatch(harmony, "G.Render",
            () => AccessTools.DeclaredMethod(typeof(G), nameof(G.Render), new[] { typeof(double) }),
            prefix: nameof(RenderPrefix),
            postfix: nameof(RenderPostfix),
            finalizer: nameof(RenderFinalizer));

        TryPatch(harmony, "State.ChangeRoute",
            () => AccessTools.DeclaredMethod(typeof(State), nameof(State.ChangeRoute), new[] { typeof(Func<Route>) }),
            prefix: nameof(ChangeRoutePrefix),
            postfix: nameof(ChangeRoutePostfix));

        // Optional, read-only. A missing or changed bubble renderer leaves
        // combat, action proof and ordinary dialogue projection intact.
        TryPatch(harmony, "AAddCard.Begin",
            () => AccessTools.DeclaredMethod(typeof(AAddCard), nameof(AAddCard.Begin),
                new[] { typeof(G), typeof(State), typeof(Combat) }),
            prefix: nameof(GiftPrefix), postfix: nameof(GiftPostfix));

        TryPatch(harmony, "TutorialItem.Render",
            () => AccessTools.DeclaredMethod(typeof(TutorialItem), nameof(TutorialItem.Render),
                new[] { typeof(G), typeof(double) }),
            prefix: nameof(TutorialPrefix), postfix: nameof(TutorialPostfix));

        TryPatch(harmony, "Blurbs.Render",
            () => AccessTools.DeclaredMethod(typeof(Blurbs), nameof(Blurbs.Render), new[] {
                typeof(G), typeof(string), typeof(double), typeof(double), typeof(BlurbDir),
                typeof(double), typeof(double?), typeof(Color?), typeof(Color?), typeof(double?), typeof(bool)
            }), prefix: null, postfix: nameof(BlurbPostfix));
    }

    public static void TutorialPrefix(TutorialItem __instance, G __0)
    {
        try { TutorialProjection.Enter(__instance, __0); }
        catch { TutorialProjection.Begin(null); }
    }

    public static void TutorialPostfix(TutorialItem __instance, G __0, bool __runOriginal)
    {
        try { TutorialProjection.Leave(__instance, __0, __runOriginal); }
        catch { TutorialProjection.Begin(null); }
    }

    public static void GiftPrefix(AAddCard __instance, G __0, State __1, out Card? __state)
    {
        __state = null;
        try { __state = DialogueGifts.Before(__instance, __0, __1); }
        catch { /* Optional notices cannot block the native action. */ }
    }

    public static void GiftPostfix(AAddCard __instance, G __0, State __1, Card? __state, bool __runOriginal)
    {
        if (!__runOriginal || __state == null) return;
        try { DialogueGifts.After(__instance, __0, __1, __state); }
        catch { /* No notice if we cannot verify the deck change. */ }
    }

    public static void BlurbPostfix(G __0, string __1, double? __6, Rect __result, bool __runOriginal)
    {
        if (!__runOriginal) return;
        try { TutorialProjection.Record(__0, __1, __6, __result); }
        catch { TutorialProjection.Begin(null); }
        try { CombatSpeech.Record(__0, __1, __6, __result); }
        catch { /* Optional presentation data must never interfere with rendering. */ }
    }

    private static void TryPatch(Harmony harmony, string label, Func<System.Reflection.MethodBase?> find,
        string? prefix, string? postfix, string? finalizer = null)
    {
        try
        {
            var target = find();
            if (target == null)
            {
                Log.Warn("patch target not found (game drift?): " + label);
                return;
            }
            harmony.Patch(target,
                prefix: prefix == null ? null : new HarmonyMethod(typeof(Hooks), prefix),
                postfix: postfix == null ? null : new HarmonyMethod(typeof(Hooks), postfix),
                finalizer: finalizer == null ? null : new HarmonyMethod(typeof(Hooks), finalizer));
            Log.Info("patched " + label);
        }
        catch (Exception e)
        {
            Log.Error("patch " + label, e);
        }
    }

    // Runs every frame while a Combat route is current. Must be cheap and must never throw.
    public static void CombatUpdatePostfix(Combat __instance, G g)
    {
        try { Exporter.OnCombatFrame(__instance, g.state); }
        catch (Exception e) { Log.Error("Combat.Update postfix", e); }
    }

    public static void RenderPostfix(G __instance)
    {
        // Invalidate changed profile/combat history before publishing a fresh
        // rendered-scene heartbeat. Both files are descriptive observations,
        // but their PID/session must never join old history to a new State.
        try
        {
            if (__instance.state?.route is Combat c) ResolutionJournal.Track(c, __instance.state);
            ResolutionJournal.Publish(__instance.state);
        }
        catch (Exception e) { Log.Error("resolution heartbeat", e); }
        try { SceneExporter.OnRenderedFrame(__instance); }
        catch (Exception e) { Log.Error("G.Render postfix", e); }
        finally
        {
            try { RenderedCardEffects.EndFrame(__instance); }
            catch (Exception e) { Log.Error("rendered card cleanup", e); }
        }
    }

    public static void RenderPrefix(G __instance)
    {
        try
        {
            RenderedCardEffects.BeginFrame(__instance);
            SceneExporter.OnRenderStarted(__instance);
        }
        catch (Exception e) { Log.Error("G.Render prefix", e); }
    }

    // Harmony skips postfixes when the original renderer throws. Expire the
    // captured epoch and scene proof without swallowing the game's exception.
    public static Exception? RenderFinalizer(Exception? __exception, G __instance)
    {
        if (__exception == null) return null;
        try { RenderedCardEffects.EndFrame(__instance); }
        catch (Exception e) { Log.Error("failed render card cleanup", e); }
        try { SceneExporter.OnRenderFailed(); }
        catch (Exception e) { Log.Error("failed render scene invalidation", e); }
        return __exception;
    }

    // Before the route changes: if we are leaving a Combat, emit combat_end (covers win,
    // loss, enemy escape, and any other exit path).
    public static void ChangeRoutePrefix(State __instance)
    {
        try
        {
            if (__instance.route is Combat c)
                Exporter.OnCombatLeaving(c, __instance);
        }
        catch (Exception e) { Log.Error("ChangeRoute prefix", e); }
    }

    // After the route changes: if we entered a Combat, emit combat_start.
    public static void ChangeRoutePostfix(State __instance)
    {
        try
        {
            if (__instance.route is Combat c)
                Exporter.OnCombatEntered(c, __instance);
        }
        catch (Exception e) { Log.Error("ChangeRoute postfix", e); }
    }
}
