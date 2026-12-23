using System;
using System.Collections.Generic;
using System.IO;

namespace HuginStateExport;

/// <summary>
/// Sidecar log (state-export.log next to state.json). Never throws. Repeated errors are
/// rate-limited by key (first 5, then every 1000th) so a per-frame failure cannot fill the disk;
/// the file rotates to .old past 512 KB.
/// </summary>
internal static class Log
{
    private const long MaxBytes = 512 * 1024;
    private static string? path;
    private static readonly Dictionary<string, int> counts = new();
    private static readonly object gate = new();

    public static void Init(string logPath) => path = logPath;

    public static void Info(string msg) => Append("INFO", msg);
    public static void Warn(string msg) => Append("WARN", msg);

    public static void Error(string where, Exception e)
    {
        string key = where + "|" + e.GetType().FullName + "|" + e.Message;
        int n;
        lock (gate)
        {
            counts.TryGetValue(key, out n);
            counts[key] = ++n;
        }
        if (n > 5 && n % 1000 != 0) return;
        Append("ERROR", $"{where}: {e.GetType().Name}: {e.Message} (x{n})\n    {e.StackTrace?.Replace("\n", "\n    ")}");
    }

    private static void Append(string level, string msg)
    {
        try
        {
            string p = path ?? Path.Combine(Path.GetTempPath(), "state-export.log");
            lock (gate)
            {
                var fi = new FileInfo(p);
                if (fi.Exists && fi.Length > MaxBytes)
                    File.Move(p, p + ".old", overwrite: true);
                File.AppendAllText(p, $"{DateTimeOffset.Now:yyyy-MM-dd HH:mm:ss.fff} {level} {msg}{Environment.NewLine}");
            }
        }
        catch
        {
            // Logging must never be the thing that breaks the game.
        }
    }
}
