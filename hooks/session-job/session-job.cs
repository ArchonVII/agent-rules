// session-job: tie everything an agent session launches to that session's lifetime.
//
//   session-job attach [--announce]
//                             SessionStart hook for Claude Code and Codex. Puts the owning agent
//                             process (claude.exe, or codex.exe) in a Windows Job Object with
//                             KILL_ON_JOB_CLOSE, then hands the only job handle to that process
//                             itself. Every process it launches from then on (shells, background
//                             servers, headless browsers, their children) is in the job, and the
//                             kernel kills them all when it exits for any reason, including a
//                             crash or a closed terminal. --announce prints the agent-facing
//                             guidance (or the failure) on stdout and always exits 0.
//   session-job keep <cmd..>  Launch a command (hidden window) OUTSIDE the job, so it outlives
//                             the session.
//   session-job open <target> [args..]
//                             Open a URL, file or program with its default handler, visibly,
//                             outside the job.
//   session-job list          List the processes that will be killed when this session ends.
//
// The job deliberately does NOT allow breakaway: Git Bash (Cygwin) spawns every child with
// CREATE_BREAKAWAY_FROM_JOB whenever its job permits it, so permitting it would let every
// `cmd &` escape. keep/open instead ask WMI to create the process; WMI's provider host is not in
// the job, so neither is the new process. That process gets the user's default environment and
// this process's working directory, not this shell's environment variables.
//
// Job Object semantics: https://learn.microsoft.com/windows/win32/procthread/job-objects
// Build: C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe -nologo -r:System.Management.dll -out:session-job.exe session-job.cs
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Management;
using System.Runtime.InteropServices;
using System.Text;

static class SessionJob
{
    // winnt.h
    const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000;
    const int JobObjectBasicProcessIdList = 3;
    const int JobObjectExtendedLimitInformation = 9;
    const uint PROCESS_TERMINATE = 0x0001;
    const uint PROCESS_DUP_HANDLE = 0x0040;
    const uint PROCESS_SET_QUOTA = 0x0100;
    const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;
    const uint JOB_OBJECT_QUERY = 0x0004;
    const uint DUPLICATE_SAME_ACCESS = 0x2;
    const uint TH32CS_SNAPPROCESS = 0x2;
    // winuser.h ShowWindow values, passed to Win32_ProcessStartup.ShowWindow
    const ushort SW_HIDE = 0;
    const ushort SW_SHOWNORMAL = 1;

    [StructLayout(LayoutKind.Sequential)]
    struct IO_COUNTERS { public ulong a, b, c, d, e, f; }

    [StructLayout(LayoutKind.Sequential)]
    struct JOBOBJECT_BASIC_LIMIT_INFORMATION
    {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    {
        public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
        public IO_COUNTERS IoInfo;
        public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct PROCESSENTRY32
    {
        public uint dwSize, cntUsage, th32ProcessID;
        public IntPtr th32DefaultHeapID;
        public uint th32ModuleID, cntThreads, th32ParentProcessID;
        public int pcPriClassBase;
        public uint dwFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string szExeFile;
    }

    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern IntPtr CreateJobObject(IntPtr attrs, string name);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern IntPtr OpenJobObject(uint access, bool inherit, string name);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool SetInformationJobObject(IntPtr job, int cls, ref JOBOBJECT_EXTENDED_LIMIT_INFORMATION info, int len);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool QueryInformationJobObject(IntPtr job, int cls, IntPtr info, int len, IntPtr ret);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool AssignProcessToJobObject(IntPtr job, IntPtr proc);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool IsProcessInJob(IntPtr proc, IntPtr job, out bool result);
    [DllImport("kernel32", SetLastError = true)]
    static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
    [DllImport("kernel32")]
    static extern IntPtr GetCurrentProcess();
    [DllImport("kernel32", SetLastError = true)]
    static extern bool DuplicateHandle(IntPtr srcProc, IntPtr src, IntPtr dstProc, out IntPtr dst, uint access, bool inherit, uint options);
    [DllImport("kernel32", SetLastError = true)]
    static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32", SetLastError = true)]
    static extern IntPtr CreateToolhelp32Snapshot(uint flags, uint pid);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool Process32First(IntPtr snap, ref PROCESSENTRY32 e);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool Process32Next(IntPtr snap, ref PROCESSENTRY32 e);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool QueryFullProcessImageName(IntPtr proc, int flags, StringBuilder name, ref int size);

    // The name predates Codex support; live sessions were attached under it.
    static string JobName(int pid) { return "Local\\claude-session-job-" + pid; }

    static readonly string[] AgentExes = { "claude.exe", "codex.exe" };

    static int Main(string[] args)
    {
        if (args.Length == 0) return Usage();
        try
        {
            switch (args[0])
            {
                case "attach": return Attach(args);
                case "keep": return Keep(args, 1);
                case "open": return Open(args);
                case "open-here": return OpenHere(args);
                case "list": return List(args);
                default: return Usage();
            }
        }
        catch (Exception ex)
        {
            if (args[0] == "attach" && HasFlag(args, "--announce"))
            {
                // A hook must never block a session; tell the agent instead.
                Console.WriteLine("session-job: attach failed (" + ex.Message + "); this session's processes are NOT tied to it");
                return 0;
            }
            Console.Error.WriteLine("session-job: " + ex.Message);
            return 1;
        }
    }

    static int Usage()
    {
        Console.Error.WriteLine("usage: session-job attach [--pid N] [--announce] | keep <command> [args..] | open <url|file|program> [args..] | list [--pid N]");
        return 2;
    }

    // attach [--pid N]: without --pid, the owner is the nearest agent ancestor.
    static int Attach(string[] args)
    {
        bool announce = HasFlag(args, "--announce");
        int owner = PidArg(args);
        if (owner == 0) owner = FindOwner();
        if (owner == 0)
        {
            if (announce) return 0; // not under an agent CLI: nothing to attach, nothing to say
            Console.Error.WriteLine("session-job: no agent ancestor found; nothing attached");
            return 3;
        }

        // SessionStart also fires on resume, /clear and compaction: one job per agent process.
        IntPtr existing = OpenJobObject(JOB_OBJECT_QUERY, false, JobName(owner));
        if (existing != IntPtr.Zero)
        {
            CloseHandle(existing);
            if (announce) Announce();
            return 0;
        }

        IntPtr job = CreateJobObject(IntPtr.Zero, JobName(owner));
        if (job == IntPtr.Zero) throw new Win32Exception();
        IntPtr proc = IntPtr.Zero;
        try
        {
            var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if (!SetInformationJobObject(job, JobObjectExtendedLimitInformation, ref info, Marshal.SizeOf(info)))
                throw new Win32Exception();

            proc = OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE | PROCESS_DUP_HANDLE, false, owner);
            if (proc == IntPtr.Zero) throw new Win32Exception();
            if (!AssignProcessToJobObject(job, proc)) throw new Win32Exception();

            // The job lives as long as a handle to it is open. Parking the only surviving handle
            // inside the agent process (non-inheritable) means the job closes exactly when that
            // process exits, with no watcher process that could itself be killed.
            IntPtr parked;
            if (!DuplicateHandle(GetCurrentProcess(), job, proc, out parked, 0, false, DUPLICATE_SAME_ACCESS))
                throw new Win32Exception();
            if (announce) Announce();
            else Console.WriteLine("session-job: pid " + owner + " attached; its processes end when it exits");
            return 0;
        }
        finally
        {
            if (proc != IntPtr.Zero) CloseHandle(proc);
            CloseHandle(job);
        }
    }

    static int Keep(string[] args, int start)
    {
        if (args.Length <= start) return Usage();
        // Hidden: a kept server gets its own invisible console rather than a window.
        return Launch(JoinArgs(args, start), SW_HIDE);
    }

    static int Open(string[] args)
    {
        if (args.Length < 2) return Usage();
        // A second copy of this program, started outside the job, does the opening, so an app that
        // was not already running (e.g. the browser) is outside too. Going through `cmd /c start`
        // instead would run whatever follows an `&` in an address as a command.
        string self = System.Reflection.Assembly.GetExecutingAssembly().Location;
        return Launch(Quote(self) + " open-here " + JoinArgs(args, 1), SW_HIDE);
    }

    // Not for direct use: `open` runs it outside the job. No shell reads the target.
    static int OpenHere(string[] args)
    {
        if (args.Length < 2) return Usage();
        var start = new ProcessStartInfo(args[1], JoinArgs(args, 2));
        start.UseShellExecute = true; // the default handler, shown normally
        Process.Start(start);
        return 0;
    }

    static string JoinArgs(string[] args, int start)
    {
        var cmd = new StringBuilder();
        for (int i = start; i < args.Length; i++)
        {
            if (cmd.Length > 0) cmd.Append(' ');
            cmd.Append(Quote(args[i]));
        }
        return cmd.ToString();
    }

    // Win32_Process.Create: https://learn.microsoft.com/windows/win32/cimwin32prov/create-method-in-class-win32-process
    static int Launch(string commandLine, ushort showWindow)
    {
        using (var startupClass = new ManagementClass("Win32_ProcessStartup"))
        using (var startup = startupClass.CreateInstance())
        using (var processClass = new ManagementClass("Win32_Process"))
        {
            startup["ShowWindow"] = showWindow;
            var input = processClass.GetMethodParameters("Create");
            input["CommandLine"] = commandLine;
            input["CurrentDirectory"] = Environment.CurrentDirectory;
            input["ProcessStartupInformation"] = startup;
            var result = processClass.InvokeMethod("Create", input, null);
            uint rc = (uint)result["ReturnValue"];
            if (rc != 0) throw new Exception("Win32_Process.Create returned " + rc + " for: " + commandLine);
            Console.WriteLine("session-job: pid " + result["ProcessId"] + " started outside the session job");
            return 0;
        }
    }

    static int List(string[] args)
    {
        int owner = PidArg(args);
        if (owner == 0) owner = FindOwner();
        if (owner == 0) { Console.Error.WriteLine("session-job: no Claude Code ancestor found"); return 1; }
        IntPtr job = OpenJobObject(JOB_OBJECT_QUERY, false, JobName(owner));
        if (job == IntPtr.Zero) { Console.WriteLine("session-job: pid " + owner + " has no session job"); return 1; }
        try
        {
            const int max = 4096;
            int size = 8 + IntPtr.Size * max; // JOBOBJECT_BASIC_PROCESS_ID_LIST
            IntPtr buf = Marshal.AllocHGlobal(size);
            try
            {
                if (!QueryInformationJobObject(job, JobObjectBasicProcessIdList, buf, size, IntPtr.Zero))
                    throw new Win32Exception();
                int n = Marshal.ReadInt32(buf, 4);
                var names = Snapshot();
                Console.WriteLine("session-job: pid " + owner + " job holds " + n + " processes:");
                for (int i = 0; i < n; i++)
                {
                    int pid = (int)Marshal.ReadIntPtr(buf, 8 + i * IntPtr.Size).ToInt64();
                    PROCESSENTRY32 e;
                    Console.WriteLine("  " + pid + "  " + (names.TryGetValue(pid, out e) ? e.szExeFile : "?"));
                }
                return 0;
            }
            finally { Marshal.FreeHGlobal(buf); }
        }
        finally { CloseHandle(job); }
    }

    static int PidArg(string[] args)
    {
        for (int i = 1; i + 1 < args.Length; i++)
            if (args[i] == "--pid") return int.Parse(args[i + 1]);
        return 0;
    }

    // The parent-pid chain breaks under Git Bash, whose fork emulation leaves a shell's Windows
    // parent pointing at an exited process. Job membership survives that, so fall back to asking
    // which session job this process is already in.
    static int FindOwner()
    {
        int pid = FindAgentAncestor();
        if (pid != 0) return pid;
        // Sessions nest (Codex run from inside Claude), so this process can be in several session
        // jobs; the owner is the innermost one, i.e. the owner that sits inside the most others.
        var owners = new List<int>();
        foreach (var e in Snapshot().Values)
        {
            if (!IsAgentExe(e.szExeFile)) continue;
            if (InSessionJob(GetCurrentProcess(), (int)e.th32ProcessID)) owners.Add((int)e.th32ProcessID);
        }
        int best = 0, bestDepth = -1;
        foreach (int o in owners)
        {
            IntPtr h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, o);
            if (h == IntPtr.Zero) continue;
            int depth = 0;
            try { foreach (int other in owners) if (other != o && InSessionJob(h, other)) depth++; }
            finally { CloseHandle(h); }
            if (depth > bestDepth) { best = o; bestDepth = depth; }
        }
        return best;
    }

    static bool InSessionJob(IntPtr proc, int owner)
    {
        IntPtr job = OpenJobObject(JOB_OBJECT_QUERY, false, JobName(owner));
        if (job == IntPtr.Zero) return false;
        try
        {
            bool inJob;
            return IsProcessInJob(proc, job, out inJob) && inJob;
        }
        finally { CloseHandle(job); }
    }

    static bool IsAgentExe(string name)
    {
        foreach (string a in AgentExes)
            if (string.Equals(name, a, StringComparison.OrdinalIgnoreCase)) return true;
        return false;
    }

    // Nearest agent ancestor: the Claude Code CLI's claude.exe, or codex.exe (the Codex CLI's
    // native binary, or the Codex desktop app's app-server, which serves every desktop thread, so
    // desktop leftovers end when the app exits). The Claude desktop app is also named claude.exe
    // (under \AnthropicClaude\); jobbing the whole Claude desktop app is out of scope.
    static int FindAgentAncestor()
    {
        var procs = Snapshot();
        int pid = Process.GetCurrentProcess().Id;
        var seen = new HashSet<int>();
        PROCESSENTRY32 e;
        while (procs.TryGetValue(pid, out e) && seen.Add(pid))
        {
            int parent = (int)e.th32ParentProcessID;
            PROCESSENTRY32 pe;
            if (!procs.TryGetValue(parent, out pe)) return 0;
            if (IsAgentExe(pe.szExeFile))
            {
                string path = ImagePath(parent);
                if (path != null && path.IndexOf("\\AnthropicClaude\\", StringComparison.OrdinalIgnoreCase) < 0)
                    return parent;
            }
            pid = parent;
        }
        return 0;
    }

    static bool HasFlag(string[] args, string flag)
    {
        foreach (string a in args) if (a == flag) return true;
        return false;
    }

    static void Announce()
    {
        string exe = Process.GetCurrentProcess().MainModule.FileName;
        Console.WriteLine("SESSION JOB: every process this session launches ends when the session ends. " +
            "To leave something running for the owner, launch it with: " + exe + " keep <command> [args]. " +
            "To open a URL or file for the owner: " + exe + " open <url-or-path>.");
    }

    static Dictionary<int, PROCESSENTRY32> Snapshot()
    {
        var map = new Dictionary<int, PROCESSENTRY32>();
        IntPtr snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if (snap == new IntPtr(-1)) throw new Win32Exception();
        try
        {
            var e = new PROCESSENTRY32();
            e.dwSize = (uint)Marshal.SizeOf(typeof(PROCESSENTRY32));
            for (bool ok = Process32First(snap, ref e); ok; ok = Process32Next(snap, ref e))
                map[(int)e.th32ProcessID] = e;
        }
        finally { CloseHandle(snap); }
        return map;
    }

    static string ImagePath(int pid)
    {
        IntPtr h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
        if (h == IntPtr.Zero) return null;
        try
        {
            var sb = new StringBuilder(1024);
            int size = sb.Capacity;
            return QueryFullProcessImageName(h, 0, sb, ref size) ? sb.ToString() : null;
        }
        finally { CloseHandle(h); }
    }

    // CommandLineToArgvW-compatible quoting.
    static string Quote(string a)
    {
        if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return a;
        var sb = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in a)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') { sb.Append('\\', slashes * 2 + 1); sb.Append('"'); }
            else { sb.Append('\\', slashes); sb.Append(c); }
            slashes = 0;
        }
        sb.Append('\\', slashes * 2);
        sb.Append('"');
        return sb.ToString();
    }
}
