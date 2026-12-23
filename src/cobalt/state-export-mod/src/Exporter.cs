using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text.Json;

namespace HuginStateExport;

/// <summary>Read-only combat snapshots plus a short-lived, process-bound readiness heartbeat.</summary>
internal static class Exporter
{
    public const int SchemaVersion = 1;
    public const int SoftByteCap = 4096;
    // The supported launcher sets HUGIN_STATE_PATH. Keep an unconfigured
    // manual Nickel launch within this user's own application data.
    public static string DefaultStatePath
    {
        get
        {
            var root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            return Path.Combine(string.IsNullOrWhiteSpace(root) ? Path.GetTempPath() : root,
                                "HuginStateExport", "state.json");
        }
    }
    public const int HeartbeatIntervalMs = 250;
    public static readonly int ProducerPid = Environment.ProcessId;
    public static readonly string SessionId = Guid.NewGuid().ToString("D");
    private sealed class CombatIdentity { public readonly string Id = Guid.NewGuid().ToString("D"); }
    private static readonly ConditionalWeakTable<Combat, CombatIdentity> CombatIdentities = new();
    public static string CombatId(Combat combat)
        => CombatIdentities.GetValue(combat, _ => new CombatIdentity()).Id;

    public static string StatePath { get; private set; } = DefaultStatePath;
    public static string LivePath => Path.Combine(Path.GetDirectoryName(StatePath) ?? ".", "state-live.json");
    public static long CurrentSeq => seq;
    public static bool Ready => heartbeatReady;

    private static long seq;
    private static WeakReference<Combat>? current;
    private static bool startWritten;
    private static bool endWritten;
    private static byte[]? lastSemantic;
    private static long lastSampleTick = long.MinValue;
    private static long lastHeartbeatTick = long.MinValue;
    private static bool heartbeatReady;

    public static void Init()
    {
        var env = Environment.GetEnvironmentVariable("HUGIN_STATE_PATH");
        StatePath = string.IsNullOrWhiteSpace(env) ? DefaultStatePath : env.Trim();
        try
        {
            var dir = Path.GetDirectoryName(StatePath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        }
        catch (Exception e)
        {
            StatePath = Path.Combine(Path.GetTempPath(), "hugin-state.json");
            Log.Error("state dir unusable; falling back to " + StatePath, e);
        }
        Log.Init(Path.Combine(Path.GetDirectoryName(StatePath) ?? Path.GetTempPath(), "state-export.log"));
        seq = ReadPreviousSeq();
        current = null;
        startWritten = false;
        endWritten = false;
        lastSemantic = null;
        lastSampleTick = long.MinValue;
        lastHeartbeatTick = long.MinValue;
        PublishHeartbeat(false, force: true);
        ResolutionJournal.Init();
    }

    private static long ReadPreviousSeq()
    {
        try
        {
            if (!File.Exists(StatePath)) return 0;
            using var doc = JsonDocument.Parse(File.ReadAllBytes(StatePath));
            return doc.RootElement.TryGetProperty("seq", out var p) && p.TryGetInt64(out var v) ? v : 0;
        }
        catch { return 0; }
    }

    private static bool IsCurrent(Combat c)
        => current != null && current.TryGetTarget(out var cur) && ReferenceEquals(cur, c);

    private static void Track(Combat c, State s)
    {
        ResolutionJournal.Track(c, s);
        if (IsCurrent(c)) return;
        PublishHeartbeat(false, force: true);
        current = new WeakReference<Combat>(c);
        startWritten = false;
        endWritten = false;
        lastSemantic = null;
        lastSampleTick = long.MinValue;
    }

    public static void OnCombatEntered(Combat c, State s)
    {
        try
        {
            Track(c, s);
            PublishHeartbeat(false, force: true);
            if (startWritten) return;
            startWritten = Write("combat_start", c, s, result: null, out _);
        }
        catch (Exception e) { FailClosed("combat entered", e); }
    }

    public static void OnCombatLeaving(Combat c, State s)
    {
        // Invalidate before reading any game fields, including after an earlier win/loss export.
        PublishHeartbeat(false, force: true);
        try
        {
            ResolutionJournal.FinishLeft(c, s);
            if (!IsCurrent(c) || endWritten) return;
            endWritten = Write("combat_end", c, s, result: Result(c, s) ?? "left", out _);
            lastSemantic = null;
        }
        catch (Exception e) { FailClosed("combat leaving", e); }
    }

    public static void OnCombatFrame(Combat c, State s)
    {
        // Separate NoInlining method also puts game-member JIT failures inside this catch.
        try { ProcessCombatFrame(c, s); }
        catch (Exception e) { FailClosed("combat frame", e); }
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void ProcessCombatFrame(Combat c, State s)
    {
        Track(c, s);
        if (!startWritten)
            startWritten = Write("combat_start", c, s, result: null, out _);
        if (endWritten)
        {
            PublishHeartbeat(false);
            return;
        }

        bool queueEmpty = c.currentCardAction == null && c.cardActions.Count == 0;
        string? result = Result(c, s);
        if (result != null)
        {
            ResolutionJournal.FinishTerminal(c, s);
            PublishHeartbeat(false);
            if (queueEmpty)
                endWritten = Write("combat_end", c, s, result, out _);
            return;
        }

        bool settled = queueEmpty && c.isPlayerTurn && c.routeOverride == null
            && ReferenceEquals(s.route, c) && c.otherShip != null;
        if (!settled)
        {
            lastSampleTick = long.MinValue;
            PublishHeartbeat(false);
            return;
        }

        ResolutionJournal.FinishSettled(c, s);

        long tick = Environment.TickCount64;
        if (lastSampleTick != long.MinValue && tick - lastSampleTick < HeartbeatIntervalMs)
            return;
        lastSampleTick = tick;

        // Compare the entire projection with fixed envelope values. The old hand-written
        // fingerprint missed changed intent values, card costs and existing midrow objects.
        byte[] semantic = Build("player_turn", 0, c, s, null, DateTimeOffset.UnixEpoch);
        bool complete = IsComplete(semantic);
        if (lastSemantic == null || !semantic.AsSpan().SequenceEqual(lastSemantic))
        {
            if (!Write("player_turn", c, s, null, out bool writtenComplete))
            {
                PublishHeartbeat(false, force: true);
                return;
            }
            // Do not certify partial section exports, even when the file was written.
            complete &= writtenComplete;
            if (complete) lastSemantic = semantic;
        }
        PublishHeartbeat(complete, force: true);
    }

    private static string? Result(Combat c, State s)
    {
        if (s.ship.hull <= 0) return "loss";
        if (c.otherShip != null && c.otherShip.hull <= 0) return "win";
        return null;
    }

    private static byte[] Build(string phase, long nextSeq, Combat c, State s, string? result, DateTimeOffset? asOf = null)
    {
        byte[] bytes = Projection.Build(phase, nextSeq, c, s, result, full: true, asOf);
        if (bytes.Length > SoftByteCap)
            bytes = Projection.Build(phase, nextSeq, c, s, result, full: false, asOf);
        return bytes;
    }

    private static bool IsComplete(byte[] bytes)
    {
        using var doc = JsonDocument.Parse(bytes);
        return !doc.RootElement.EnumerateObject().Any(p => p.Name.StartsWith("err_", StringComparison.Ordinal));
    }

    private static bool Write(string phase, Combat c, State s, string? result, out bool complete)
    {
        complete = false;
        try
        {
            long nextSeq = seq + 1;
            byte[] bytes = Build(phase, nextSeq, c, s, result);
            if (bytes.Length > SoftByteCap)
                Log.Warn($"state is {bytes.Length} bytes (> {SoftByteCap}) even in compact mode; writing anyway");
            complete = IsComplete(bytes);
            AtomicWrite(StatePath, bytes);
            seq = nextSeq;
            // A retry of combat_start can replace a previously written player_turn.
            // Force the next settled sample to restore the actionable phase.
            if (phase != "player_turn") lastSemantic = null;
            return true;
        }
        catch (Exception e)
        {
            Log.Error("write " + phase, e);
            PublishHeartbeat(false, force: true);
            return false;
        }
    }

    internal static void AtomicWrite(string path, byte[] bytes)
    {
        string tmp = path + ".tmp";
        File.WriteAllBytes(tmp, bytes);
        ReplaceSnapshot(tmp, path, PublishFile);
    }

    // A single rename lets a concurrent open see either complete version.
    // ReplaceFileW can temporarily deny opens or leave the name absent.
    // Ordinary MoveFileExW can fail while readers still hold the destination.
    [DllImport("kernel32.dll", EntryPoint = "CreateFileW", ExactSpelling = true,
        CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle OpenForRename(string path, uint access, FileShare share,
        IntPtr security, FileMode disposition, uint attributes, IntPtr template);

    [DllImport("kernel32.dll", ExactSpelling = true, SetLastError = true)]
    private static extern bool SetFileInformationByHandle(SafeFileHandle file, int infoClass,
        [In] byte[] data, uint size);

    private static bool TryRenameSnapshot(string tmp, string path)
    {
        const uint deleteAccess = 0x10000;
        const int renameInfoEx = 22;
        const uint replaceExisting = 1, posixSemantics = 2;
        // FILE_RENAME_INFO on x64: flags at 0, null root HANDLE at 8,
        // UTF-16 byte length at 16, absolute filename at 20.
        const int nameOffset = 20;
        string name = Path.GetFullPath(path);
        byte[] data = new byte[24 + Encoding.Unicode.GetByteCount(name)];
        BitConverter.TryWriteBytes(data.AsSpan(0), replaceExisting | posixSemantics);
        int length = Encoding.Unicode.GetBytes(name.AsSpan(), data.AsSpan(nameOffset));
        BitConverter.TryWriteBytes(data.AsSpan(16), length);
        using var file = OpenForRename(tmp, deleteAccess, FileShare.ReadWrite | FileShare.Delete,
            IntPtr.Zero, FileMode.Open, 0, IntPtr.Zero);
        if (file.IsInvalid)
            throw new IOException("Cannot open staged snapshot for rename.", Marshal.GetHRForLastWin32Error());
        if (SetFileInformationByHandle(file, renameInfoEx, data, (uint)data.Length))
            return true;
        int error = Marshal.GetLastWin32Error();
        if (error is 1 or 50 or 87 or 120) // Older Windows or a volume without extended rename.
            return false;
        throw new IOException("Cannot rename staged snapshot.", unchecked((int)0x80070000) | error);
    }

    private static void PublishFile(string tmp, string path, bool overwrite)
    {
        if (OperatingSystem.IsWindows() && overwrite)
        {
            if (IntPtr.Size == 8 && TryRenameSnapshot(tmp, path))
                return;
            if (File.Exists(path))
            {
                File.Replace(tmp, path, null);
                return;
            }
        }
        File.Move(tmp, path, overwrite);
    }

    // A Windows reader can briefly hold the old destination open. Retry
    // only the rename, once. Never truncate a published file or advance
    // sequence/heartbeat state before the atomic replacement succeeds.
    internal static void ReplaceSnapshot(string tmp, string path, Action<string, string, bool> move)
    {
        try { move(tmp, path, true); }
        catch (Exception ex) when ((ex is UnauthorizedAccessException || ex is IOException) &&
                                   (ex.HResult == unchecked((int)0x80070005) ||  // access denied
                                    ex.HResult == unchecked((int)0x80070020) ||  // sharing violation
                                    ex.HResult == unchecked((int)0x80070021)))   // lock violation
        {
            System.Threading.Thread.Sleep(1);
            move(tmp, path, true);
        }
    }

    private static void PublishHeartbeat(bool ready, bool force = false)
    {
        long tick = Environment.TickCount64;
        if (!force && ready == heartbeatReady && lastHeartbeatTick != long.MinValue && tick - lastHeartbeatTick < HeartbeatIntervalMs)
            return;
        try
        {
            var heartbeat = new
            {
                v = SchemaVersion,
                scene_schema = 1,
                producer_pid = ProducerPid,
                session_id = SessionId,
                ms = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                ready,
                state_seq = seq
            };
            AtomicWrite(LivePath, JsonSerializer.SerializeToUtf8Bytes(heartbeat));
            heartbeatReady = ready;
            lastHeartbeatTick = tick;
        }
        catch (Exception e)
        {
            heartbeatReady = false;
            // Removing the old heartbeat is preferable to leaving a recently-ready one.
            try { File.Delete(LivePath); } catch { }
            Log.Error("heartbeat", e);
        }
    }

    private static void FailClosed(string where, Exception e)
    {
        PublishHeartbeat(false, force: true);
        lastSemantic = null;
        Log.Error(where, e);
    }
}
