using SonaInstaller;
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Threading;

// Use the production timer and simulated workers. No installation or registry writes.
static void Check(bool valid, string reason)
{
    if (!valid) throw new Exception(reason);
}

foreach (var (time, value) in new[] { (0,0), (1750,25), (3500,50), (5250,75), (6999,99), (7000,99) })
    Check(InstallProgress.PendingValue(time, 7000, 100) == value, $"Bad progress at {time} ms");
Check(InstallProgress.PendingValue(8000, 7000, 76) == 76, "Progress exceeded worker");

var clock = Stopwatch.StartNew();
var frames = new List<(long Ms, int Value)>();
await InstallProgress.RunAsync(7000, report => report(100, "early"), (value, status) => {
    Check(status != "early", "Completion message leaked before the worker returned");
    Check(frames.Count == 0 || value >= frames[^1].Value, "Progress reversed");
    frames.Add((clock.ElapsedMilliseconds, value));
});
Check(frames[0].Value == 0 && frames[^1].Value == 100, "Missing endpoints");
Check(frames.Count(x => x.Value == 100) == 1 && frames[^1].Ms >= 7000, "Premature completion");
foreach (var percent in new[] { 0, 25, 50, 75, 100 }) {
    var frame = frames.First(x => x.Value >= percent);
    Console.WriteLine($"{frame.Ms} ms -> {frame.Value}%");
    Check(Math.Abs(frame.Ms - percent * 70) <= 350, "Progress did not span seven seconds");
}

bool finished = false;
await InstallProgress.RunAsync(60, report => {
    report(76, "waiting");
    Thread.Sleep(180);
    report(100, "working");
    Thread.Sleep(80);
    Volatile.Write(ref finished, true);
}, (value, _) => Check(value < 100 || Volatile.Read(ref finished), "Slow task still running"));

try {
    await InstallProgress.RunAsync(60, report => {
        report(100, "working");
        throw new IOException("simulated");
    }, (value, _) => Check(value != 100, "Failed install reported success"));
    throw new Exception("Failure not propagated");
} catch (IOException error) when (error.Message == "simulated") {}
Console.WriteLine("Fast, slow and failed installer timing OK");
