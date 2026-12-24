using System.Diagnostics;

namespace SonaInstaller;

internal static class Program
{
    private static readonly object LogLock = new();

    internal static string LogFilePath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Sona", "Logs", "installer.log");

    [STAThread]
    private static int Main(string[] args)
    {
        var options = new HashSet<string>(args, StringComparer.OrdinalIgnoreCase);
        var silent = options.Contains("--silent") ||
                     options.Contains("/S") ||
                     options.Contains("/SILENT") ||
                     options.Contains("/VERYSILENT");
        var isUpdateFlag = options.Contains("--update") || options.Contains("/SONAUPDATE=1");
        var closeApps = options.Contains("/CLOSEAPPLICATIONS") ||
                        options.Contains("--close-apps") ||
                        isUpdateFlag;
        var restartApps = options.Contains("/RESTARTAPPLICATIONS") || isUpdateFlag;
        var finishUninstall = args.Length == 2 && options.Contains("--finish-uninstall");

        LogInfo($"start version={InstallerEngine.Version} pid={Environment.ProcessId} silent={silent} update={isUpdateFlag}");

        try
        {
            if (finishUninstall)
            {
                LogInfo($"mode=finish-uninstall previousPid={args[1]}");
                InstallerEngine.FinishUninstall(int.Parse(args[1]));
                LogInfo("finish-uninstall complete");
                return 0;
            }

            ApplicationConfiguration.Initialize();
            if (options.Contains("--uninstall"))
            {
                LogInfo("mode=uninstall");
                InstallerEngine.StartUninstall();
            }
            else if (silent)
            {
                var location = InstallerEngine.FindInstallation();
                var shouldRelaunch = restartApps;
                LogInfo($"mode=silent dir=\"{location.Directory}\" existing={location.Existing} closeApps={closeApps} relaunch={shouldRelaunch}");
                InstallerEngine.Install(location.Directory, location.DesktopShortcut, closeApps, null);
                if (shouldRelaunch)
                {
                    InstallerEngine.Launch(location.Directory);
                }
                LogInfo("silent install complete");
            }
            else
            {
                var autoUpdate = options.Contains("--update");
                LogInfo($"mode={(autoUpdate ? "auto-update-ui" : "interactive-ui")}");
                using var window = new InstallerWindow(autoUpdate: autoUpdate);
                Application.Run(window);
                LogInfo("ui exited");
            }
            return 0;
        }
        catch (Exception error)
        {
            LogError(error, "fatal");
            if (!finishUninstall && !silent)
            {
                MessageBox.Show(
                    $"Sona could not update:\n\n{error.Message}\n\nLog: {LogFilePath}",
                    "Sona Setup",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
            }
            return 1;
        }
    }

    internal static void LogInfo(string message)
    {
        WriteLogLine($"[{DateTimeOffset.Now:O}] [INFO] {message}");
    }

    internal static void LogError(Exception error, string? context = null)
    {
        var prefix = string.IsNullOrWhiteSpace(context) ? "[ERROR]" : $"[ERROR:{context}]";
        WriteLogLine($"[{DateTimeOffset.Now:O}] {prefix} {error.GetType().Name} code={error.HResult:X8}");
    }

    private static void WriteLogLine(string line)
    {
        lock (LogLock)
        {
            try
            {
                var path = LogFilePath;
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                File.AppendAllText(path, line + Environment.NewLine);
            }
            catch (Exception logError) when (logError is IOException or UnauthorizedAccessException)
            {
                Debug.WriteLine(logError);
            }
        }
    }
}
