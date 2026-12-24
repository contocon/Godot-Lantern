using Godot;
using MegaCrit.Sts2.Core.Modding;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace Lantern;

[ModInitializer(nameof(Init))]
public static class Measure
{
    private static string[] paths = [], priority = [];
    private static readonly HashSet<string> Found = new(StringComparer.Ordinal);
    private static StreamWriter? log;
    private static int frame, index, cursor;

    private static string[] ReadList(string path) =>
        File.ReadLines(path).Where(p => p.StartsWith("res://", StringComparison.Ordinal)
            && p.Length > 6 && !p.Contains('\t') && !p.Contains('\0')).ToArray();

    public static void Init()
    {
        string? root = System.Environment.GetEnvironmentVariable("LANTERN_TRACE_DIR");
        if (string.IsNullOrEmpty(root) || log != null) return;
        try
        {
            if (!Path.IsPathFullyQualified(root) || Engine.GetMainLoop() is not SceneTree tree) return;
            paths = ReadList(Path.Combine(root, "paths.txt"));
            if (paths.Length == 0) return;
            string hot = Path.Combine(root, "priority.txt");
            priority = File.Exists(hot) ? ReadList(hot) : [];
            log = new StreamWriter(new FileStream(Path.Combine(root, "cache.tsv"),
                FileMode.CreateNew, System.IO.FileAccess.Write, FileShare.Read), new UTF8Encoding(false))
                { AutoFlush = true };
            tree.ProcessFrame += Tick;
            tree.Root.TreeExiting += Stop;
        }
        catch (Exception) { Stop(); }
    }

    private static void Stop()
    {
        var writer = log;
        log = null;
        try { writer?.Dispose(); } catch (Exception) { }
    }

    private static void Check(string path, StringBuilder lines)
    {
        if (!Found.Contains(path) && ResourceLoader.HasCached(path) && Found.Add(path))
            lines.Append(frame).Append('\t').AppendLine(path);
    }

    private static void Tick()
    {
        if (log == null) return;
        try
        {
            ++frame;
            long start = Stopwatch.GetTimestamp();
            var lines = new StringBuilder();
            for (int i = 0; i < Math.Min(64, priority.Length); ++i)
            {
                Check(priority[cursor++], lines);
                if (cursor == priority.Length) cursor = 0;
            }
            int end = Math.Min(index + 128, paths.Length);
            while (index < end) Check(paths[index++], lines);
            if (index == paths.Length) index = 0;
            var us = Stopwatch.GetElapsedTime(start).TotalMicroseconds;
            lines.Append(frame).Append("\t#\t").Append(us.ToString("F1", CultureInfo.InvariantCulture))
                .Append('\t').Append(index).AppendLine();
            log.Write(lines.ToString());
        }
        catch (Exception) { Stop(); }
    }
}
