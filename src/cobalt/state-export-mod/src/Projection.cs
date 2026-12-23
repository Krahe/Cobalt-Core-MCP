using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.CompilerServices;
using System.Text.Json;

namespace HuginStateExport;

/// <summary>
/// Builds the JSON document. Each section is rendered into its own buffer by a
/// NoInlining method; if a section throws (including game-patch drift surfacing as
/// MissingFieldException at JIT time), the document gets "err_&lt;section&gt;" instead and
/// the rest still ships. Pure reads: nothing here mutates game state.
///
/// Shape (keys short on purpose; see README for the legend):
/// { v, seq, ts, ms, phase, result?, turn, energy, isPlayerTurn,
///   player:{x,hull,hullMax,shield,shieldMax,tempShield,evade,status{},parts[{x,t,m?,invincible?,stun?,off?}]},
///   enemy: {...same, name, parts[{..., i:{k,dmg?,hits?,st?,n?,cardOnHit?,tx?,hit?,blk?}}]},
///   midrow:[{x,k,mt?,dmg?,toPlayer?,hostile?,bubble?,up?,hit?}],
///   hand:[{key,name,cost,up?,f?,desc?}], piles:{draw,discard,exhaust} }
/// </summary>
internal static class Projection
{
    private static readonly JsonWriterOptions Opts = new() { Indented = false, SkipValidation = false };

    public static byte[] Build(string phase, long seq, Combat c, State s, string? result, bool full, DateTimeOffset? asOf = null)
    {
        using var ms = new MemoryStream(4096);
        using (var w = new Utf8JsonWriter(ms, Opts))
        {
            w.WriteStartObject();
            w.WriteNumber("v", Exporter.SchemaVersion);
            w.WriteNumber("producer_pid", Exporter.ProducerPid);
            w.WriteString("session_id", Exporter.SessionId);
            w.WriteString("combat_id", Exporter.CombatId(c));
            w.WriteNumber("seq", seq);
            var now = asOf ?? DateTimeOffset.Now;
            w.WriteString("ts", now.ToString("yyyy-MM-ddTHH:mm:ss.fffzzz"));
            w.WriteNumber("ms", now.ToUnixTimeMilliseconds());
            w.WriteString("phase", phase);
            if (result != null) w.WriteString("result", result);
            if (!full) w.WriteBoolean("compact", true);

            Section(w, "core", () => Core(c));
            Section(w, "player", () => ShipBlock(s.ship, c, s, isEnemy: false, full));
            Section(w, "enemy", () => c.otherShip == null ? Null() : ShipBlock(c.otherShip, c, s, isEnemy: true, full));
            Section(w, "midrow", () => Midrow(c, s));
            Section(w, "hand", () => Hand(c, s, full));
            Section(w, "piles", () => Piles(c, s));
            // Descriptions are optional and cannot reduce primary readiness.
            // Serialize off-stream before writing a property, just as sections do.
            byte[] rules;
            try { rules = JsonSerializer.SerializeToUtf8Bytes(RuleDefinitions.Build(s, c)); }
            catch { rules = System.Text.Encoding.UTF8.GetBytes("{\"unavailable\":\"optional_rule_projection\"}"); }
            w.WritePropertyName("rules"); w.WriteRawValue(rules, skipInputValidation: true);
            // Optional current-board descriptions never reduce primary
            // readiness or turn a formatting failure into an err_ section.
            byte[] midrowInfo;
            try { midrowInfo = JsonSerializer.SerializeToUtf8Bytes(MidrowSemantics.Build(s, c)); }
            catch { midrowInfo = System.Text.Encoding.UTF8.GetBytes("{\"unavailable\":\"optional_midrow_projection\"}"); }
            w.WritePropertyName("midrow_info"); w.WriteRawValue(midrowInfo, skipInputValidation: true);
            w.WriteEndObject();
        }
        return ms.ToArray();
    }

    // A section returns a complete JSON fragment: for "core" an object whose properties are
    // spliced into the root; for the rest, the property's value.
    private static void Section(Utf8JsonWriter w, string name, Func<byte[]> render)
    {
        byte[] frag;
        try { frag = render(); }
        catch (Exception e)
        {
            Log.Error("section " + name, e);
            w.WriteString("err_" + name, e.GetType().Name + ": " + Trunc(e.Message, 80));
            return;
        }
        if (name == "core")
        {
            using var doc = JsonDocument.Parse(frag);
            foreach (var p in doc.RootElement.EnumerateObject()) p.WriteTo(w);
        }
        else
        {
            w.WritePropertyName(name);
            w.WriteRawValue(frag, skipInputValidation: true);
        }
    }

    private static byte[] Render(Action<Utf8JsonWriter> body)
    {
        using var ms = new MemoryStream(512);
        using (var w = new Utf8JsonWriter(ms, Opts)) body(w);
        return ms.ToArray();
    }

    private static byte[] Null() => Render(w => w.WriteNullValue());

    // ---------------------------------------------------------------- sections

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static byte[] Core(Combat c) => Render(w =>
    {
        w.WriteStartObject();
        w.WriteNumber("turn", c.turn);
        w.WriteNumber("energy", c.energy);
        w.WriteBoolean("isPlayerTurn", c.isPlayerTurn);
        w.WriteEndObject();
    });

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static byte[] ShipBlock(Ship sh, Combat c, State s, bool isEnemy, bool full) => Render(w =>
    {
        w.WriteStartObject();
        if (isEnemy)
        {
            string name = "?";
            try { name = sh.ai?.Key() ?? sh.key; } catch { }
            w.WriteString("name", name);
        }
        w.WriteNumber("x", sh.x);
        w.WriteNumber("hull", sh.hull);
        w.WriteNumber("hullMax", sh.hullMax);
        w.WriteNumber("shield", sh.Get(Status.shield));
        w.WriteNumber("shieldMax", sh.GetMaxShield());
        w.WriteNumber("tempShield", sh.Get(Status.tempShield));
        w.WriteNumber("evade", sh.Get(Status.evade));
        if (!isEnemy) w.WriteNumber("droneShift", sh.Get(Status.droneShift));
        // Actual ship resources/limits, including zero balances. GetMaxShard is
        // the native pure base+status calculation; do not infer caps from crew.
        w.WriteNumber("shard", sh.Get(Status.shard));
        w.WriteNumber("shardMax", sh.GetMaxShard());
        w.WriteNumber("heat", sh.Get(Status.heat));
        w.WriteNumber("heatMin", sh.heatMin);
        w.WriteNumber("heatTrigger", sh.heatTrigger);
        w.WriteNumber("overheatDamage", sh.overheatDamage);

        w.WriteStartObject("status");
        foreach (var kv in sh.statusEffects)
        {
            if (kv.Value == 0) continue;
            if (kv.Key == Status.shield || kv.Key == Status.tempShield || kv.Key == Status.evade ||
                (!isEnemy && kv.Key == Status.droneShift)) continue;
            w.WriteNumber(kv.Key.ToString(), kv.Value);
        }
        w.WriteEndObject();

        w.WriteStartArray("parts");
        for (int i = 0; i < sh.parts.Count; i++)
        {
            var p = sh.parts[i];
            w.WriteStartObject();
            w.WriteNumber("x", sh.x + i);          // world column; a part's position IS its list index
            w.WriteString("t", p.type.ToString());
            var mod = MidrowSemantics.VisibleModifier(p);
            if (mod != PDamMod.none) w.WriteString("m", mod.ToString());
            if (p.type != PType.empty)
            {
                if (p.invincible) w.WriteBoolean("invincible", true);
                if (p.stunModifier != PStunMod.none) w.WriteString("stun", p.stunModifier.ToString());
            }
            if (!p.active) w.WriteBoolean("off", true);
            if (isEnemy && p.intent != null)
            {
                w.WritePropertyName("i");
                WriteIntent(w, p.intent, sh.x + i, c, s);
            }
            w.WriteEndObject();
        }
        w.WriteEndArray();
        w.WriteEndObject();
    });

    // Enemy intents fire from their part's column (ANextEnemyIntent passes the part's list
    // index as actualX; CombatUtils.RaycastFromShipLocal adds otherShip.x). A midrow object at
    // that column blocks a ship attack (RaycastGlobal: !fromDrone && stuff.ContainsKey(x)).
    private static void WriteIntent(Utf8JsonWriter w, Intent intent, int tx, Combat c, State s)
    {
        w.WriteStartObject();
        switch (intent)
        {
            case IntentAttack a:
                w.WriteString("k", "attack");
                // Displayed damage = base + artifacts + enemy overdrive/powerdrive (same call the
                // game's intent renderer uses). Fall back to the raw number, flagged, if it throws.
                int dmg; bool raw = false;
                try { dmg = Card.GetActualDamage(s, a.damage, targetPlayer: true); }
                catch (Exception e) { Log.Error("GetActualDamage", e); dmg = a.damage; raw = true; }
                w.WriteNumber("dmg", dmg);
                if (raw) w.WriteBoolean("dmgRaw", true);
                if (a.multiHit > 1) w.WriteNumber("hits", a.multiHit);
                if (a.status.HasValue) { w.WriteString("st", a.status.Value.ToString()); w.WriteNumber("n", a.statusAmount); }
                // Native GetSprite and GetSingleTooltip show the status instead
                // of the card icon when both exist. Neither reveals a card key.
                else if (a.GetType() == typeof(IntentAttack) && a.cardOnHit != null)
                    w.WriteBoolean("cardOnHit", true);
                WriteAttackTarget(w, tx, c, s);
                break;
            // Native 1.2.9 gives both launches the same sprite and intent.spawn
            // tooltip. The source column is already on the enclosing part.
            case IntentMissile:
            case IntentSpawn:
                w.WriteString("k", "launch");
                break;
            case IntentStatus st:
                w.WriteString("k", "status");
                w.WriteString("st", st.status.ToString());
                w.WriteNumber("n", st.amount);
                if (st.targetSelf) w.WriteBoolean("self", true);
                break;
            // Native 1.2.9 uses the same completeMystery tooltip and
            // icon for these intents. Preserve only what a pilot can see.
            case IntentHurtSelf:
            case IntentClonerAddCannon:
            case IntentCrystalInsertRight:
            case IntentAncientShiftSize:
                w.WriteString("k", "completeMystery");
                break;
            case IntentEscape:
                w.WriteString("k", "Escape");
                break;
            case IntentChuggaChugga:
                w.WriteString("k", "ChuggaChugga");
                break;
            case IntentGiveCard:
                // 1.2.9 shows only the generic cardGlobal hint. The amount,
                // destination and identity belong to the later action.
                w.WriteString("k", "giveCard");
                break;
            default:
                // Unrecognized runtime types may encode unrevealed actions.
                w.WriteString("k", intent.GetType() == typeof(Intent) ? "completeMystery" : "unavailable");
                break;
        }
        w.WriteEndObject();
    }

    private static void WriteAttackTarget(Utf8JsonWriter w, int tx, Combat c, State s)
    {
        w.WriteNumber("tx", tx);
        if (c.stuff.TryGetValue(tx, out var blocker))
            w.WriteString("blk", blocker.GetType().Name);
        var hit = s.ship?.GetPartAtWorldX(tx);
        w.WriteString("hit", hit == null || hit.type == PType.empty ? "miss" : hit.type.ToString());
    }

    private static int MissileDamage(MissileType t)
    {
        try { return Missile.missileData.TryGetValue(t, out var md) ? md.baseDamage : -1; }
        catch { return -1; }
    }

    private static bool? MissileSeeking(MissileType t)
    {
        try { return Missile.missileData.TryGetValue(t, out var md) ? md.seeking : null; }
        catch { return null; }
    }

    // Native Missile.GetSeekerImpact also refreshes State's artifact caches.
    // Repeat its small current-board lookup against the underlying lists so
    // exporting an aim does not mutate even those caches or execute an action.
    private static int CurrentSeekerImpact(Missile missile, Combat c, State s)
    {
        Ship ship = missile.targetPlayer ? s.ship : c.otherShip;
        int? nearest = null;
        int distance = int.MaxValue;
        for (int i = 0; i < ship.parts.Count; i++)
        {
            if (ship.parts[i].type == PType.empty) continue;
            int delta = ship.x + i - missile.x;
            int amount = Math.Abs(delta);
            if ((missile.xDir == 0 || delta == 0 || Math.Sign(delta) == Math.Sign(missile.xDir)) && amount < distance)
            { distance = amount; nearest = i; }
        }
        if (missile.targetPlayer && distance >= 2)
        {
            foreach (var artifact in s.artifacts)
                if (artifact is ChaffEmitters) return missile.x;
            foreach (var character in s.characters)
                foreach (var artifact in character.artifacts)
                    if (artifact is ChaffEmitters) return missile.x;
        }
        return nearest.HasValue ? ship.x + nearest.Value : missile.x;
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static byte[] Midrow(Combat c, State s) => Render(w =>
    {
        var xs = new List<int>(c.stuff.Keys);
        xs.Sort();
        w.WriteStartArray();
        foreach (int x in xs)
        {
            var thing = c.stuff[x];
            w.WriteStartObject();
            w.WriteNumber("x", x);
            w.WriteString("k", thing.GetType().Name);
            if (thing is Missile m)
            {
                w.WriteString("mt", m.missileType.ToString());
                w.WriteNumber("dmg", MissileDamage(m.missileType));
                bool? seeking = MissileSeeking(m.missileType);
                if (seeking.HasValue) w.WriteBoolean("seeking", seeking.Value);
                w.WriteNumber("xDir", m.xDir);
                if (m.missileType == MissileType.punch) w.WriteNumber("pushOnHit", Math.Sign(m.xDir) * 3);
                if (seeking == true)
                {
                    try
                    {
                        int impact = CurrentSeekerImpact(m, c, s);
                        var aimedShip = m.targetPlayer ? s.ship : c.otherShip;
                        var aimedPart = aimedShip?.GetPartAtWorldX(impact);
                        w.WriteNumber("impactX", impact);
                        w.WriteString("impactHit", aimedPart == null || aimedPart.type == PType.empty ? "miss" : aimedPart.type.ToString());
                    }
                    catch (Exception e)
                    {
                        Log.Error("current seeker aim", e);
                        w.WriteBoolean("impactUnknown", true);
                    }
                }
            }
            if (thing is AttackDrone ad && ad.upgraded) w.WriteBoolean("up", true);
            if (thing.GetType() == typeof(SpaceMine))
                w.WriteBoolean("bigMine", ((SpaceMine)thing).bigMine);
            if (thing.GetType() == typeof(FootballGoal))
                w.WriteBoolean("isPlayerGoal", ((FootballGoal)thing).isPlayerGoal);
            w.WriteBoolean("toPlayer", thing.targetPlayer);
            w.WriteBoolean("fromPlayer", thing.fromPlayer);
            // Native affinity predicates are known read-only; never invoke a
            // modded override merely to describe an unknown object.
            if (thing.GetType().Assembly == typeof(StuffBase).Assembly)
            {
                w.WriteBoolean("friendly", thing.IsFriendly());
                if (thing.IsHostile()) w.WriteBoolean("hostile", true);
            }
            if (thing.bubbleShield) w.WriteBoolean("bubble", true);
            var target = thing.targetPlayer ? s.ship : c.otherShip;
            if (target != null)
            {
                var p = target.GetPartAtWorldX(x);
                w.WriteString("hit", p == null || p.type == PType.empty ? "miss" : p.type.ToString());
            }
            w.WriteEndObject();
        }
        w.WriteEndArray();
    });

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static byte[] Hand(Combat c, State s, bool full) => Render(w =>
    {
        w.WriteStartArray();
        foreach (var card in c.hand)
        {
            // Gather everything first, each read guarded, so one odd card (modded, or a
            // game-side lookup failing) degrades to fewer fields instead of killing the hand.
            string key = card.Key();
            string name;
            try { name = card.GetLocName(); } catch { name = key; }
            int? cost = null;
            try { cost = card.GetCurrentCost(s); } catch (Exception e) { Log.Error("card cost " + key, e); }
            string f = "";
            string? desc = null;
            bool descTruncated = false;
            bool? flippable = null, floppable = null;
            // The missing-owner gate precedes the normal card action queue
            // in Combat.TryPlayCard. It leaves cost and disposition intact.
            // Use native metadata even for EXEs borrowing another deck's name.
            string? missingOwner = null;
            try
            {
                var deck = card.GetMeta().deck;
                if (s.CharacterIsMissing(deck))
                    missingOwner = deck == Deck.colorless ? "CAT" : "owner";
            }
            catch (Exception e) { missingOwner = "unknown"; Log.Error("card owner " + key, e); }
            try
            {
                var d = card.GetDataWithOverrides(s);
                flippable = d.flippable;
                floppable = d.floppable;
                f = (d.exhaust ? "E" : "") + (d.retain ? "R" : "") + (d.recycle ? "Y" : "")
                  + (d.infinite ? "I" : "") + (d.unplayable ? "U" : "") + (d.temporary ? "T" : "")
                  + (d.singleUse ? "S" : "") + (d.buoyant ? "B" : "");
                if (missingOwner == null && !string.IsNullOrEmpty(d.description))
                {
                    string nativeDescription = StripTags(d.description);
                    descTruncated = nativeDescription.Length > 1024;
                    desc = Trunc(nativeDescription, 1024);
                }
            }
            catch (Exception e) { Log.Error("card data " + key, e); }

            w.WriteStartObject();
            w.WriteString("key", key);
            w.WriteNumber("id", card.uuid);
            w.WriteString("name", name);
            w.WriteBoolean("flipped", card.flipped);
            if (flippable.HasValue) w.WriteBoolean("flippable", flippable.Value);
            if (floppable.HasValue) w.WriteBoolean("floppable", floppable.Value);
            if (cost.HasValue) w.WriteNumber("cost", cost.Value); else w.WriteNull("cost");
            if (card.upgrade != Upgrade.None) w.WriteString("up", card.upgrade.ToString());
            if (f.Length > 0) w.WriteString("f", f);
            if (missingOwner != null) w.WriteString("owner_missing", missingOwner);
            if (desc != null) w.WriteString("desc", desc);
            if (descTruncated) w.WriteBoolean("desc_truncated", true);
            w.WriteEndObject();
        }
        w.WriteEndArray();
    });

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static byte[] Piles(Combat c, State s) => Render(w =>
    {
        w.WriteStartObject();
        w.WriteNumber("draw", s.deck.Count);     // State.deck is the draw pile during combat
        w.WriteNumber("discard", c.discard.Count);
        w.WriteNumber("exhaust", c.exhausted.Count);
        w.WriteEndObject();
    });

    // ---------------------------------------------------------------- helpers

    private static string Trunc(string? str, int n)
        => str == null ? "" : (str.Length <= n ? str : str.Substring(0, n - 1) + "~");

    // Card descriptions carry color tags like <c=keyword>...</c>; drop them.
    private static string StripTags(string str)
    {
        var sb = new System.Text.StringBuilder(str.Length);
        bool inTag = false;
        foreach (char ch in str)
        {
            if (ch == '<') { inTag = true; continue; }
            if (ch == '>') { inTag = false; continue; }
            if (!inTag) sb.Append(ch == '\n' ? ' ' : ch);
        }
        return sb.ToString();
    }
}
