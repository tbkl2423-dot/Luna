using System;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;

namespace SonaInstaller;

internal static class InstallProgress
{
    private sealed record Phase(int Value, string Status);

    // File extraction can finish in a fraction of the presentation time. Slow
    // installs must never display more progress than the worker has reported.
    internal static int PendingValue(long elapsedMs, int minimumMs, int actual)
    {
        var paced = minimumMs > 0 ? elapsedMs * 100 / minimumMs : 100;
        return (int)Math.Clamp(Math.Min(paced, actual), 0, 99);
    }

    internal static async Task RunAsync(int minimumMs, Action<Action<int, string>> install,
        Action<int, string> display)
    {
        var latest = new Phase(0, "Preparing…");
        var shown = latest;
        display(shown.Value, shown.Status);
        var clock = Stopwatch.StartNew();
        var worker = Task.Run(() => install((value, status) =>
            Volatile.Write(ref latest, new Phase(value, status))));

        while (!worker.IsCompleted || clock.ElapsedMilliseconds < minimumMs)
        {
            var phase = Volatile.Read(ref latest);
            var value = Math.Max(shown.Value, PendingValue(clock.ElapsedMilliseconds, minimumMs, phase.Value));
            var status = phase.Value >= 100 ? "Finishing installation…" : phase.Status;
            if (value != shown.Value || status != shown.Status)
            {
                shown = new Phase(value, status);
                display(value, status);
            }
            await Task.Delay(20);
        }

        // Propagate errors before publishing the only successful completion.
        await worker;
        display(100, "Ready. Opening Sona…");
    }
}
