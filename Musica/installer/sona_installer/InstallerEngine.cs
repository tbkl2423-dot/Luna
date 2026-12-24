using System.ComponentModel;
using System.Diagnostics;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace SonaInstaller;

internal static class InstallerEngine
{
    private const string Executable = "Sona.exe";
    private const string LegacyExecutable = "ytmusic_client.exe";
    internal const string Uninstaller = "Sona-Uninstall.exe";
    private const string FileList = "Sona-InstalledFiles.txt";
    private const string Registrations = @"Software\Microsoft\Windows\CurrentVersion\Uninstall";
    private const string CurrentKey = Registrations + @"\Sona";
    private const string LegacyKey = Registrations + @"\{8B58AFD3-2BD8-4B03-AEB7-16EF5B4C5B54}_is1";
    private const int HResultSharingViolation = unchecked((int)0x80070020);
    private const int HResultLockViolation = unchecked((int)0x80070021);
    private const int HResultUserMappedFile = unchecked((int)0x800704C8);
    private const int HResultAccessDenied = unchecked((int)0x80070005);

    private static readonly StringComparer Paths = StringComparer.OrdinalIgnoreCase;
    private static readonly string StartMenu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Sona.lnk");
    private static readonly string Desktop = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Sona.lnk");

    internal static string Version { get; } = typeof(InstallerEngine).Assembly
        .GetCustomAttribute<AssemblyInformationalVersionAttribute>()!.InformationalVersion.Split('+')[0];

    internal sealed record Location(string Directory, bool Existing, bool DesktopShortcut);

    internal static Location FindInstallation()
    {
        var directory = RegisteredDirectory(CurrentKey) ?? RegisteredDirectory(LegacyKey);
        if (directory != null)
            return new(directory, true,
                ShortcutTargets(Desktop, Path.Combine(directory, Executable)) ||
                ShortcutTargets(Desktop, Path.Combine(directory, LegacyExecutable)) ||
                ShortcutTargetsSona(Desktop));

        return new(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Programs", "Sona"), false, true);
    }

    private static string? RegisteredDirectory(string subkey)
    {
        using var key = Registry.CurrentUser.OpenSubKey(subkey);
        if (key?.GetValue("InstallLocation") is not string value || !Path.IsPathFullyQualified(value))
            return null;
        var path = Path.TrimEndingDirectorySeparator(Path.GetFullPath(value));
        return File.Exists(Path.Combine(path, Executable)) ||
            File.Exists(Path.Combine(path, LegacyExecutable)) ||
            File.Exists(Path.Combine(path, FileList))
            ? path : null;
    }

    internal static Stream OpenResource(string resource) =>
        typeof(InstallerEngine).Assembly.GetManifestResourceStream(resource)
        ?? throw new InvalidDataException($"Sona resource missing: {resource}");

    internal static void Install(string directory, bool desktopShortcut, bool closeApplications,
        Action<int, string>? progress)
    {
        using var operation = LockOperation();
        directory = Path.TrimEndingDirectorySeparator(Path.GetFullPath(directory));
        var previous = FindInstallation();
        var upgrading = previous.Existing && Paths.Equals(previous.Directory, directory);
        Program.LogInfo($"install_begin upgrading={upgrading} closeApplications={closeApplications}");
        RejectReparsePoints(directory);
        if (!upgrading && (previous.Existing ||
            Directory.Exists(directory) && Directory.EnumerateFileSystemEntries(directory).Any()))
        {
            throw new IOException("Choose an empty folder. Updates use the existing Sona folder.");
        }

        var parent = Directory.GetParent(directory)?.FullName
            ?? throw new IOException("Choose a folder below the drive root.");
        Directory.CreateDirectory(parent);
        var workspace = Path.Combine(parent, $".sona-setup-{Guid.NewGuid():N}");
        var staged = Directory.CreateDirectory(Path.Combine(workspace, "payload")).FullName;
        var backup = Directory.CreateDirectory(Path.Combine(workspace, "backup")).FullName;
        var displaced = Directory.CreateDirectory(Path.Combine(workspace, "displaced")).FullName;
        var keepBackup = false;
        try
        {
            progress?.Invoke(5, "Preparing…");
            Program.LogInfo("extract_start");
            using var zip = new ZipArchive(OpenResource("Sona.Payload"), ZipArchiveMode.Read);
            var entries = zip.Entries.Where(entry => entry.Name.Length != 0).ToArray();
            var files = new HashSet<string>(Paths);
            long totalBytes = 0;
            for (var index = 0; index < entries.Length; index++)
            {
                var entry = entries[index];
                var target = SafePath(staged, entry.FullName);
                var relative = Path.GetRelativePath(staged, target);
                if (!files.Add(relative))
                    throw new InvalidDataException($"Duplicate file in package: {relative}");
                Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                entry.ExtractToFile(target);
                totalBytes += entry.Length;
                progress?.Invoke(5 + (index + 1) * 65 / Math.Max(1, entries.Length), "Preparing files…");
            }
            if (!files.Contains(Executable) || !files.Contains("SonaAudioMeter.exe") || !files.Contains(@"data\app.so"))
                throw new InvalidDataException("The Sona installation package is incomplete.");

            File.Copy(Environment.ProcessPath!, Path.Combine(staged, Uninstaller));
            totalBytes += new FileInfo(Path.Combine(staged, Uninstaller)).Length;
            files.Add(Uninstaller);
            files.Add(FileList);
            File.WriteAllLines(Path.Combine(staged, FileList), files);
            Program.LogInfo($"extract_complete files={files.Count} bytes={totalBytes}");

            var oldFileList = Path.Combine(directory, FileList);
            RejectReparsePoints(oldFileList);
            var retiredFiles = File.Exists(oldFileList)
                ? File.ReadAllLines(oldFileList).Where(file => !files.Contains(file)).ToList()
                : [];
            if (upgrading && !retiredFiles.Contains(LegacyExecutable, Paths) &&
                File.Exists(Path.Combine(directory, LegacyExecutable)))
            {
                retiredFiles.Add(LegacyExecutable);
            }
            if (Paths.Equals(RegisteredDirectory(LegacyKey), directory))
            {
                retiredFiles.Add("unins000.exe");
                retiredFiles.Add("unins000.dat");
            }

            var exe = Path.Combine(directory, Executable);
            progress?.Invoke(72, "Waiting for Sona to close…");
            WaitForSonaExit(directory, closeApplications);

            var existingTargets = files.Concat(retiredFiles)
                .Select(relative => SafePath(directory, relative))
                .Where(File.Exists)
                .Distinct(Paths)
                .ToArray();
            if (existingTargets.Length > 0)
            {
                progress?.Invoke(76, "Waiting for files to become available…");
                WaitForFilesUnlocked(existingTargets, TimeSpan.FromSeconds(15));
            }

            Program.LogInfo($"replace_start targets={files.Count} retired={retiredFiles.Count}");
            var changes = new List<(string Destination, string? Previous)>();
            var previousRegistration = ReadRegistration();
            var displacedIndex = 0;
            try
            {
                foreach (var relative in retiredFiles)
                    ReplaceFile(SafePath(directory, relative), null);
                var copied = 0;
                var totalToCopy = Math.Max(1, files.Count);
                foreach (var relative in files)
                {
                    ReplaceFile(SafePath(directory, relative), SafePath(staged, relative));
                    copied++;
                    progress?.Invoke(78 + copied * 16 / totalToCopy, "Installing files…");
                }
                Program.LogInfo("replace_complete");

                progress?.Invoke(95, "Creating shortcuts…");
                var shortcut = Path.Combine(workspace, "Sona.lnk");
                WriteShortcut(shortcut, exe);
                ReplaceFile(StartMenu, shortcut);
                if (desktopShortcut)
                    ReplaceFile(Desktop, shortcut);
                else if (ShortcutTargets(Desktop, exe) || ShortcutTargetsSona(Desktop))
                    ReplaceFile(Desktop, null);

                WriteRegistration(directory, totalBytes);
            }
            catch (Exception installError)
            {
                Program.LogError(installError, "install_replace");
                try
                {
                    for (var index = changes.Count - 1; index >= 0; index--)
                    {
                        var (destination, prior) = changes[index];
                        if (prior != null)
                            CopyOrDisplaceWithRetry(prior, destination, displaced, ref displacedIndex, TimeSpan.FromSeconds(5));
                        else if (File.Exists(destination))
                            DeleteWithRetry(destination, TimeSpan.FromSeconds(5));
                    }
                    RestoreRegistration(previousRegistration);
                }
                catch (Exception rollbackError)
                {
                    keepBackup = true;
                    Program.LogError(rollbackError, "rollback");
                    throw new IOException($"The installer could not roll back the changes. Backup folder: {workspace}", rollbackError);
                }
                throw;
            }

            if (upgrading)
                RetireLegacyRegistration(directory, exe);
            Program.LogInfo("install_success");
            progress?.Invoke(100, "Ready. Opening Sona…");

            void ReplaceFile(string destination, string? source)
            {
                RejectReparsePoints(destination);
                var exists = File.Exists(destination);
                if (source == null && !exists) return;

                string? saved = null;
                if (exists)
                {
                    saved = Path.Combine(backup, changes.Count.ToString());
                    CopyWithRetry(destination, saved, TimeSpan.FromSeconds(10));
                }

                if (source == null)
                {
                    DeleteWithRetry(destination, TimeSpan.FromSeconds(15));
                    changes.Add((destination, saved));
                    return;
                }

                Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
                CopyOrDisplaceWithRetry(source, destination, displaced, ref displacedIndex, TimeSpan.FromSeconds(15));
                changes.Add((destination, saved));
            }
        }
        finally
        {
            if (!keepBackup)
            {
                try { Directory.Delete(workspace, recursive: true); }
                catch (IOException error) { Program.LogError(error, "cleanup_workspace"); }
                catch (UnauthorizedAccessException error) { Program.LogError(error, "cleanup_workspace"); }
            }
        }
    }

    private static IDisposable LockOperation()
    {
        var directory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SonaInstaller");
        Directory.CreateDirectory(directory);
        return new FileStream(Path.Combine(directory, "operation.lock"), FileMode.OpenOrCreate,
            FileAccess.ReadWrite, FileShare.None);
    }

    private static string SafePath(string root, string relative)
    {
        var normalized = relative.Replace('/', '\\');
        if (Path.IsPathRooted(normalized) ||
            normalized.Split('\\').Any(part => part.Length == 0 || part.EndsWith('.') ||
                part.EndsWith(' ') || part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0))
            throw new InvalidDataException($"Invalid file path: {relative}");
        return Path.Combine(root, normalized);
    }

    private static void RejectReparsePoints(string path)
    {
        for (string? part = path; part != null; part = Path.GetDirectoryName(part))
        {
            try
            {
                if ((File.GetAttributes(part) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException($"The installation path contains a link: {part}");
            }
            catch (FileNotFoundException) { }
            catch (DirectoryNotFoundException) { }
        }
    }

    /// <summary>
    /// Polls up to 15 seconds for running <c>Sona.exe</c> (or legacy <c>ytmusic_client.exe</c>)
    /// instances inside <paramref name="directory"/> to exit. Gives the app a 3-second grace period to
    /// shut down cleanly on its own before requesting close/kill (when permitted).
    /// Processes whose <c>MainModule</c> cannot be queried while exiting are still waited
    /// on instead of skipped, preventing races with memory-mapped fonts/DLLs.
    /// </summary>
    private static void WaitForSonaExit(string directory, bool closeApplications)
    {
        var targets = new[]
        {
            (Name: Path.GetFileNameWithoutExtension(Executable), Path: Path.Combine(directory, Executable)),
            (Name: Path.GetFileNameWithoutExtension(LegacyExecutable), Path: Path.Combine(directory, LegacyExecutable))
        };
        var stopwatch = Stopwatch.StartNew();
        var maxWait = TimeSpan.FromSeconds(15);
        var gracePeriod = TimeSpan.FromSeconds(3);
        var sawProcess = false;
        var closeSent = new HashSet<int>();
        var killSent = new HashSet<int>();

        while (true)
        {
            var alive = new List<(int Pid, bool PathConfirmed)>();
            foreach (var target in targets)
            {
                foreach (var app in Process.GetProcessesByName(target.Name))
                {
                    using (app)
                    {
                        if (app.Id == Environment.ProcessId) continue;
                        bool hasExited;
                        try { hasExited = app.HasExited; }
                        catch (Win32Exception) { hasExited = false; }
                        catch (InvalidOperationException) { continue; }
                        if (hasExited) continue;

                        string? path = null;
                        var pathUnknown = false;
                        try { path = app.MainModule?.FileName; }
                        catch (Win32Exception) { pathUnknown = true; }
                        catch (InvalidOperationException) { pathUnknown = true; }

                        if (!pathUnknown && !Paths.Equals(path, target.Path))
                            continue;

                        sawProcess = true;
                        alive.Add((app.Id, !pathUnknown));

                        if (stopwatch.Elapsed >= gracePeriod)
                        {
                            if (!closeApplications)
                                throw new IOException("Close Sona to continue.");

                            if (closeSent.Add(app.Id))
                            {
                                Program.LogInfo($"close_main_window pid={app.Id} confirmed={!pathUnknown}");
                                try { app.CloseMainWindow(); }
                                catch (InvalidOperationException) { }
                                catch (Win32Exception) { }
                            }
                            else if (stopwatch.Elapsed >= TimeSpan.FromSeconds(6) && killSent.Add(app.Id))
                            {
                                Program.LogInfo($"kill_process pid={app.Id} confirmed={!pathUnknown}");
                                try { app.Kill(); }
                                catch (InvalidOperationException) { }
                                catch (Win32Exception) { }
                            }
                        }
                    }
                }
            }

            if (alive.Count == 0)
            {
                if (sawProcess)
                {
                    // Allow kernel memory-mapped sections (e.g. Flutter fonts/DLLs) to finish unmapping.
                    Program.LogInfo($"wait_process_exit_done elapsedMs={stopwatch.ElapsedMilliseconds}");
                    Thread.Sleep(350);
                }
                return;
            }

            if (stopwatch.Elapsed >= maxWait)
                throw new IOException("Close Sona manually and try again.");

            Thread.Sleep(200);
        }
    }

    private static void WaitForFilesUnlocked(string[] filePaths, TimeSpan timeout)
    {
        var stopwatch = Stopwatch.StartNew();
        while (true)
        {
            string? lockedFile = null;
            foreach (var file in filePaths)
            {
                if (!File.Exists(file)) continue;
                if (!CanOpenExclusive(file))
                {
                    lockedFile = file;
                    break;
                }
            }

            if (lockedFile == null)
            {
                if (stopwatch.ElapsedMilliseconds > 50)
                    Program.LogInfo($"wait_file_locks_cleared elapsedMs={stopwatch.ElapsedMilliseconds}");
                return;
            }

            if (stopwatch.Elapsed >= timeout)
            {
                Program.LogInfo($"wait_file_locks_timeout elapsedMs={stopwatch.ElapsedMilliseconds}");
                return;
            }

            Thread.Sleep(200);
        }
    }

    private static bool CanOpenExclusive(string path)
    {
        try
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            return true;
        }
        catch (FileNotFoundException)
        {
            return true;
        }
        catch (IOException)
        {
            return false;
        }
        catch (UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static bool IsTransientLockError(Exception error)
    {
        if (error is UnauthorizedAccessException) return true;
        if (error is IOException io)
        {
            return io.HResult is HResultSharingViolation or HResultLockViolation or HResultUserMappedFile or HResultAccessDenied;
        }
        return false;
    }

    private static void CopyWithRetry(string source, string destination, TimeSpan timeout)
    {
        var stopwatch = Stopwatch.StartNew();
        while (true)
        {
            try
            {
                File.Copy(source, destination, overwrite: true);
                return;
            }
            catch (Exception error) when (IsTransientLockError(error) && stopwatch.Elapsed < timeout)
            {
                Thread.Sleep(250);
            }
        }
    }

    private static void CopyOrDisplaceWithRetry(string source, string destination, string displacedDir,
        ref int displacedIndex, TimeSpan timeout)
    {
        var stopwatch = Stopwatch.StartNew();
        var triedDisplace = false;
        while (true)
        {
            try
            {
                File.Copy(source, destination, overwrite: true);
                return;
            }
            catch (Exception error) when (IsTransientLockError(error))
            {
                // On Windows, a file with an open read-only memory-mapped section (ERROR_USER_MAPPED_FILE)
                // cannot be overwritten in-place, but its directory entry CAN be moved aside so the new
                // file can be written cleanly at the destination path.
                if (!triedDisplace && File.Exists(destination) && stopwatch.Elapsed >= TimeSpan.FromSeconds(2))
                {
                    triedDisplace = true;
                    try
                    {
                        var displacedTarget = Path.Combine(displacedDir, $"{displacedIndex++}.old");
                        File.Move(destination, displacedTarget);
                        Program.LogInfo("displaced_locked_file");
                        File.Copy(source, destination, overwrite: true);
                        return;
                    }
                    catch (Exception moveError) when (IsTransientLockError(moveError))
                    {
                        // Keep retrying until timeout.
                    }
                }

                if (stopwatch.Elapsed >= timeout)
                    throw;

                Thread.Sleep(250);
            }
        }
    }

    private static void DeleteWithRetry(string path, TimeSpan timeout)
    {
        var stopwatch = Stopwatch.StartNew();
        while (true)
        {
            try
            {
                if (File.Exists(path))
                    File.Delete(path);
                return;
            }
            catch (Exception error) when (IsTransientLockError(error) && stopwatch.Elapsed < timeout)
            {
                Thread.Sleep(250);
            }
        }
    }

    internal static void Launch(string directory)
    {
        var exePath = Path.Combine(directory, Executable);
        Program.LogInfo("relaunch");
        using var app = Process.Start(new ProcessStartInfo(exePath)
        {
            WorkingDirectory = directory,
            UseShellExecute = true
        });
        Program.LogInfo($"relaunch_started pid={app?.Id ?? -1}");
    }

    private static void WithShortcut(string path, Action<dynamic> action)
    {
        var shellType = Type.GetTypeFromProgID("WScript.Shell", throwOnError: true)!;
        dynamic shell = Activator.CreateInstance(shellType)!;
        try
        {
            dynamic link = shell.CreateShortcut(path);
            try { action(link); }
            finally { Marshal.FinalReleaseComObject(link); }
        }
        finally { Marshal.FinalReleaseComObject(shell); }
    }

    private static void WriteShortcut(string path, string target) =>
        WithShortcut(path, link =>
        {
            link.TargetPath = target;
            link.WorkingDirectory = Path.GetDirectoryName(target);
            link.IconLocation = $"{target},0";
            link.Save();
        });

    private static bool ShortcutTargets(string path, string target)
    {
        if (!File.Exists(path)) return false;
        var matches = false;
        WithShortcut(path, link => matches = Paths.Equals((string)link.TargetPath, target));
        return matches;
    }

    private static bool ShortcutTargetsSona(string path)
    {
        if (!File.Exists(path)) return false;
        var matches = false;
        WithShortcut(path, link =>
        {
            var raw = (string?)link.TargetPath;
            if (!string.IsNullOrWhiteSpace(raw))
            {
                var name = Path.GetFileName(raw);
                matches = Paths.Equals(name, Executable) || Paths.Equals(name, LegacyExecutable);
            }
        });
        return matches;
    }

    private static Dictionary<string, (object Value, RegistryValueKind Kind)>? ReadRegistration()
    {
        using var key = Registry.CurrentUser.OpenSubKey(CurrentKey);
        return key?.GetValueNames().ToDictionary(name => name, name => (
            key.GetValue(name, null, RegistryValueOptions.DoNotExpandEnvironmentNames)!,
            key.GetValueKind(name)));
    }

    private static void RestoreRegistration(Dictionary<string, (object Value, RegistryValueKind Kind)>? values)
    {
        Registry.CurrentUser.DeleteSubKeyTree(CurrentKey, throwOnMissingSubKey: false);
        if (values == null) return;
        using var key = Registry.CurrentUser.CreateSubKey(CurrentKey);
        foreach (var (name, (value, kind)) in values)
            key.SetValue(name, value, kind);
    }

    private static void WriteRegistration(string directory, long bytes)
    {
        using var key = Registry.CurrentUser.CreateSubKey(CurrentKey);
        key.SetValue("DisplayName", "Sona");
        key.SetValue("DisplayVersion", Version);
        key.SetValue("Publisher", "Sona");
        key.SetValue("DisplayIcon", Path.Combine(directory, Executable));
        key.SetValue("InstallLocation", directory);
        key.SetValue("UninstallString", $"\"{Path.Combine(directory, Uninstaller)}\" --uninstall");
        key.SetValue("QuietUninstallString", $"\"{Path.Combine(directory, Uninstaller)}\" --uninstall --silent");
        key.SetValue("EstimatedSize", (int)Math.Min(int.MaxValue, (bytes + 1023) / 1024), RegistryValueKind.DWord);
        key.SetValue("NoModify", 1, RegistryValueKind.DWord);
        key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
    }

    private static void RetireLegacyRegistration(string directory, string target)
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(LegacyKey);
            if (key?.GetValue("InstallLocation") is not string path ||
                !Paths.Equals(Path.TrimEndingDirectorySeparator(path), directory)) return;
            var group = key.GetValue("Inno Setup: Icon Group") as string ?? "Sona";
            try
            {
                var programs = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                var link = SafePath(programs, Path.Combine(group, "Sona.lnk"));
                var legacyTarget = Path.Combine(directory, LegacyExecutable);
                if (ShortcutTargets(link, target) || ShortcutTargets(link, legacyTarget)) File.Delete(link);
                TryRemoveEmptyDirectory(Path.GetDirectoryName(link)!);
            }
            catch (IOException error) { Program.LogError(error, "retire_legacy_shortcut"); }
            Registry.CurrentUser.DeleteSubKeyTree(LegacyKey, throwOnMissingSubKey: false);
        }
        catch (Exception error) { Program.LogError(error, "retire_legacy"); }
    }

    internal static void StartUninstall()
    {
        var directory = RegisteredDirectory(CurrentKey) ?? throw new IOException("No Sona installation was found.");
        if (!Paths.Equals(Environment.ProcessPath, Path.Combine(directory, Uninstaller)))
            throw new IOException("Uninstall Sona from Installed apps in Windows Settings.");
        var helperDirectory = Directory.CreateDirectory(
            Path.Combine(Path.GetTempPath(), $"sona-remove-{Guid.NewGuid():N}"));
        var helper = Path.Combine(helperDirectory.FullName, Uninstaller);
        File.Copy(Environment.ProcessPath!, helper);
        using var child = Process.Start(new ProcessStartInfo(helper)
        {
            UseShellExecute = false,
            ArgumentList = { "--finish-uninstall", Environment.ProcessId.ToString() }
        });
    }

    internal static void FinishUninstall(int previousPid)
    {
        var helperDirectory = Path.GetDirectoryName(Environment.ProcessPath!)!;
        var temp = Path.TrimEndingDirectorySeparator(Path.GetTempPath());
        var helperName = Path.GetFileName(helperDirectory);
        if (!Paths.Equals(Path.GetDirectoryName(helperDirectory), temp) ||
            !Paths.Equals(Path.GetFileName(Environment.ProcessPath), Uninstaller) ||
            !helperName.StartsWith("sona-remove-", StringComparison.Ordinal) ||
            !Guid.TryParseExact(helperName["sona-remove-".Length..], "N", out _))
            throw new IOException("Invalid uninstall request.");

        try
        {
            using var previous = Process.GetProcessById(previousPid);
            if (!previous.WaitForExit(5000)) throw new IOException("The uninstaller did not close.");
        }
        catch (ArgumentException) { }

        try
        {
            using var operation = LockOperation();
            var directory = RegisteredDirectory(CurrentKey) ?? throw new IOException("No Sona installation was found.");
            var manifest = Path.Combine(directory, FileList);
            RejectReparsePoints(manifest);
            var paths = File.ReadAllLines(manifest).Select(file => SafePath(directory, file)).ToArray();
            foreach (var file in paths) RejectReparsePoints(file);
            var target = Path.Combine(directory, Executable);
            var legacyTarget = Path.Combine(directory, LegacyExecutable);
            WaitForSonaExit(directory, closeApplications: true);
            foreach (var link in new[] { StartMenu, Desktop })
                if (ShortcutTargets(link, target) || ShortcutTargets(link, legacyTarget)) File.Delete(link);
            foreach (var file in paths)
                if (!Paths.Equals(file, manifest) && !Paths.Equals(file, Path.Combine(directory, Uninstaller)))
                    DeleteWithRetry(file, TimeSpan.FromSeconds(10));
            DeleteWithRetry(Path.Combine(directory, Uninstaller), TimeSpan.FromSeconds(10));
            DeleteWithRetry(manifest, TimeSpan.FromSeconds(10));
            Registry.CurrentUser.DeleteSubKeyTree(CurrentKey, throwOnMissingSubKey: false);
            foreach (var file in paths)
            {
                for (var folder = Path.GetDirectoryName(file)!; !Paths.Equals(folder, directory); folder = Path.GetDirectoryName(folder)!)
                    TryRemoveEmptyDirectory(folder);
            }
            TryRemoveEmptyDirectory(directory);
        }
        finally
        {
            DeleteHelperAfterExit(temp, helperName);
        }
    }

    private static void TryRemoveEmptyDirectory(string directory)
    {
        if (Directory.Exists(directory) && !Directory.EnumerateFileSystemEntries(directory).Any())
            Directory.Delete(directory);
    }

    private static void DeleteHelperAfterExit(string temp, string helperName)
    {
        using var cleanup = Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"))
        {
            WorkingDirectory = temp,
            UseShellExecute = false,
            CreateNoWindow = true,
            Arguments = $"/d /c ping -n 3 127.0.0.1 >nul & del /q {helperName}\\{Uninstaller} & rmdir {helperName}"
        });
    }
}
