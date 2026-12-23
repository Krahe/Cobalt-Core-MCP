using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text;
using System.Threading;

namespace HuginStateExport;

/// <summary>
/// The visible native map graph and proven native mouse targets. No generation,
/// route construction, enemy selection, tooltip callback or content rendering.
/// </summary>
internal static class MapProjection
{
    private const int MaxBoxes = 4096, MaxNodes = 96, MaxPieces = 512;
    private static readonly FieldInfo? UiTimer = typeof(MapRoute).GetField("uiTimer",
        BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
    private static long identitySequence;
    private static readonly ConditionalWeakTable<object, InstanceIdentity> Identities = new();

    public static bool TryCapture(G g, Route route, out Dictionary<string, object?> map)
    {
        map = new();
        // The assumptions below describe this exact native renderer/handler.
        if (route == null || route.GetType() != typeof(MapRoute)) return false;
        map = new Dictionary<string, object?> {
            ["route"] = "MapRoute", ["ready"] = false, ["map_id"] = "unavailable",
            ["zone"] = "unknown", ["zone_source"] = "unavailable",
            ["nodes"] = new List<Dictionary<string, object?>>()
        };
        try { return Capture(g, (MapRoute)route, map); }
        catch (Exception e)
        {
            map["nodes"] = new List<Dictionary<string, object?>>();
            map["ready"] = false; map["reason"] = "map_projection_unavailable";
            map["err_map"] = e.GetType().Name;
            return true;
        }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static bool Capture(G g, MapRoute route, Dictionary<string, object?> output)
    {
        if (g?.state?.map == null) return NotReady(output, "map_unavailable");
        if (g.metaRoute != null || g.state.routeOverride != null)
            return NotReady(output, "map_overlay");
        MapBase map = g.state.map;
        output["map_id"] = InstanceId(map) + ":" + InstanceId(route);
        // Prose topology can survive a recreated MapRoute. The full map_id
        // above continues to bind each route's current input authority.
        output["topology_id"] = InstanceId(map);
        ValidateGraph(map);
        if (g.boxes == null || g.boxes.Count > MaxBoxes)
            return NotReady(output, "map_boxes_unavailable");
        bool owned = g.boxes.Any(b => b != null &&
            (ReferenceEquals(b.onInputPhase, route) || ReferenceEquals(b.onMouseDown, route)));
        if (!owned) return NotReady(output, "map_not_rendered");
        string? zone = Zone(g, map);
        if (zone != null) { output["zone"] = zone; output["zone_source"] = "localized_rule"; }

        bool preview = !ReferenceEquals(g.state.route, route);
        bool canInput = !preview && Settled(route) && !Input.gamepadIsActiveInput && g.tutorial != null;
        var nodes = (List<Dictionary<string, object?>>)output["nodes"]!;
        var visible = new Dictionary<Vec, Dictionary<string, object?>>();
        foreach (var pair in map.markers.OrderBy(p => p.Key.y).ThenBy(p => p.Key.x))
        {
            // Match the full key, including its string (UIKey.Equals omits str).
            string keyString = pair.Key.ToString();
            Box? box = UniqueBox(g, new UIKey(UK.map_node, 0, keyString));
            if (box == null || !FullyVisible(box.rect)) continue;
            if (box.onMouseDown != null && !ReferenceEquals(box.onMouseDown, route))
                throw new InvalidOperationException("Foreign map node handler.");
            bool reachable = NativeReachable(map, pair.Key);
            bool enabled = canInput && reachable && ReferenceEquals(box.onMouseDown, route) &&
                !box.noInput && g.tutorial!.WillAllowInputOn(box);
            Rect region = box.rect;
            if (enabled)
            {
                var safe = SafeRegion(g, box);
                if (safe == null) enabled = false;
                else region = new Rect(safe.x, safe.y, safe.w, safe.h);
            }
            var node = new Dictionary<string, object?> {
                ["id"] = Id(pair.Key), ["x"] = (int)pair.Key.x, ["y"] = (int)pair.Key.y,
                ["type"] = NodeType(pair.Value), ["reachable"] = reachable,
                ["current"] = map.currentLocation == pair.Key, ["visited"] = pair.Value.wasVisited,
                ["enabled"] = enabled, ["rect"] = new[] { region.x, region.y, region.w, region.h },
                ["edges"] = Array.Empty<string>()
            };
            nodes.Add(node); visible.Add(pair.Key, node);
        }
        if (nodes.Count == 0) return NotReady(output, "map_nodes_not_rendered");
        foreach (var pair in visible)
            pair.Value["edges"] = map.markers[pair.Key].paths.OrderBy(x => x)
                .Select(x => new Vec(x, pair.Key.y + 1)).Where(visible.ContainsKey).Select(Id).ToArray();
        output["ready"] = nodes.Any(n => n["enabled"] is true);
        if (output["ready"] is not true)
            output["reason"] = preview ? "map_preview" : !Settled(route) ? "map_input_delay" : "map_input_unavailable";
        return true;
    }

    // Exact MapBase.CanGoHere1.2.9 public-data rule. Calling GetDim or
    // GetMarkerPos would unnecessarily run caches/virtual map callbacks.
    private static bool NativeReachable(MapBase map, Vec point)
        => point.y == map.currentLocation.y + 1 && map.markers[map.currentLocation].paths.Contains((int)point.x);

    private static string Id(Vec point) => "node:" + ((int)point.x).ToString(CultureInfo.InvariantCulture) +
        "," + ((int)point.y).ToString(CultureInfo.InvariantCulture);

    // These IDs identify observed native objects within the already-bound
    // exporter process session. Weak keys do not keep a completed map/route alive.
    private static string InstanceId(object instance)
        => Identities.GetValue(instance, _ => new InstanceIdentity(
            Interlocked.Increment(ref identitySequence))).Id;
    private sealed class InstanceIdentity
    {
        public readonly string Id;
        public InstanceIdentity(long id) => Id = id.ToString(CultureInfo.InvariantCulture);
    }

    private static string NodeType(Marker marker)
    {
        if (marker.isMystery || marker.contents == null) return "unknown";
        Type type = marker.contents.GetType();
        if (type == typeof(MapBattle)) return ((MapBattle)marker.contents).battleType switch {
            BattleType.Easy or BattleType.Normal => "fight", BattleType.Elite => "elite",
            BattleType.Boss => "boss", _ => "unknown"
        };
        if (type == typeof(MapShop)) return "shop";
        if (type == typeof(MapEvent)) return "event";
        if (type == typeof(MapArtifact)) return "artifact";
        if (type == typeof(MapExit)) return "exit";
        if (type == typeof(MapWormhole)) return "wormhole";
        return "unknown"; // Never inspect a mod node's fields or callbacks.
    }

    private static string? Zone(G g, MapBase map)
    {
        Type type = map.GetType();
        string? key = type == typeof(MapFirst) || type == typeof(MapDemo) ? "zone.zone_first"
            : type == typeof(MapLawless) ? "zone.zone_lawless"
            : type == typeof(MapThree) ? (g.state.storyVars?.HasEverSeen("RunWinWho_Dizzy_3") == true
                ? "zone.zone_three_true" : "zone.zone_three")
            : type == typeof(MapTunnels) ? "zone.zone_hollow"
            : type == typeof(MapMagic) ? "zone.zone_magic"
            : type == typeof(MapFinale) ? "zone.zone_finale" : null;
        if (key == null) return null;
        if (FeatureFlags.LocWithJibberish) return Loc.jibberish;
        if (DB.currentLocale?.strings?.TryGetValue(key, out var text) != true || text == null) return null;
        var visible = new StringBuilder(); bool inTag = false;
        foreach (char c in text)
        {
            if (c == '<') { inTag = true; continue; }
            if (c == '>' && inTag) { inTag = false; continue; }
            if (!inTag) visible.Append(c);
        }
        string result = visible.ToString();
        return result.Length is > 0 and <= 256 ? result : null;
    }

    private static bool Settled(MapRoute route)
        => UiTimer?.GetValue(route) is double timer && double.IsFinite(timer) && timer >= 0.5;

    private static void ValidateGraph(MapBase map)
    {
        if (map.markers == null || map.markers.Count is < 1 or > MaxNodes || !Coordinate(map.currentLocation) ||
            !map.markers.ContainsKey(map.currentLocation)) throw new InvalidOperationException("Invalid map graph.");
        foreach (var pair in map.markers)
        {
            if (!Coordinate(pair.Key) || pair.Value == null || pair.Value.paths == null || pair.Value.paths.Count > 16)
                throw new InvalidOperationException("Invalid map marker.");
            foreach (int next in pair.Value.paths)
                if (!map.markers.ContainsKey(new Vec(next, pair.Key.y + 1)))
                    throw new InvalidOperationException("Dangling map edge.");
        }
    }

    private static bool Coordinate(Vec p) => double.IsFinite(p.x) && double.IsFinite(p.y) &&
        p.x == Math.Truncate(p.x) && p.y == Math.Truncate(p.y) && p.x is >= 0 and <= 255 && p.y is >= 0 and <= 255;

    // Bind the public graph and visible-label rule across the native render.
    // The delegates only append values/references to SceneExporter's stamp.
    internal static void Stamp(G g, MapRoute route, Action<object?> reference, Action<object?> value)
    {
        reference(g.state?.map); value(Settled(route));
        MapBase? map = g.state?.map;
        if (map == null) return;
        ValidateGraph(map);
        value(map.currentLocation); value(Zone(g, map)); reference(map.markers); value(map.markers.Count);
        foreach (var pair in map.markers.OrderBy(p => p.Key.y).ThenBy(p => p.Key.x))
        {
            value(pair.Key); reference(pair.Value); reference(pair.Value.contents);
            value(NodeType(pair.Value)); value(pair.Value.isMystery); value(pair.Value.wasVisited);
            reference(pair.Value.paths); value(pair.Value.paths.Count);
            foreach (int path in pair.Value.paths.OrderBy(x => x)) value(path);
        }
    }

    private static HandUiRect? SafeRegion(G g, Box target)
    {
        var pieces = new List<HandUiRect> { new(target.rect.x, target.rect.y, target.rect.w, target.rect.h) };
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
        foreach (var piece in pieces.OrderByDescending(r => r.w * r.h))
        {
            HandUiRect? inset = piece.Inset(0.5);
            if (inset != null && ReferenceEquals(Winner(g, inset.Center), target)) return inset;
        }
        return null;
    }

    private static Box? Winner(G g, HandUiPoint point)
    {
        int depth = int.MinValue; Box? winner = null;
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

    private static bool Eligible(G g, Box box) => box.key.HasValue && !box.noInput &&
        g.tutorial != null && g.tutorial.WillAllowFocusOn(box) &&
        (box.onMouseDown != null || box.onMouseDownRight != null || box._isHover_listen);
    private static Box? UniqueBox(G g, UIKey key)
    {
        Box? found = null;
        foreach (Box box in g.boxes)
            if (box?.key != null && box.key == key)
            {
                if (found != null) throw new InvalidOperationException("Ambiguous rendered map key.");
                found = box;
            }
        return found;
    }
    private static bool FullyVisible(Rect r) => double.IsFinite(r.x) && double.IsFinite(r.y) &&
        double.IsFinite(r.w) && double.IsFinite(r.h) && r.w > 0 && r.h > 0 && r.x >= 0 && r.y >= 0 &&
        r.x + r.w <= G.screenSize.x && r.y + r.h <= G.screenSize.y;
    private static bool NotReady(Dictionary<string, object?> output, string reason)
    { output["ready"] = false; output["reason"] = reason; return true; }
}
