using System.Runtime.InteropServices;
using System.Text.Json;

namespace Lumora.Blender.WebView;

internal sealed record Command(string Action, string? Url, string? Title, int[]? Bounds, int? WidthPercent);

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        if (args.Length != 2 || !nint.TryParse(args[0], out var parent) || parent == 0 ||
            !uint.TryParse(args[1], out var pid) || !BelongsTo(parent, pid)) return;

        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
        Application.EnableVisualStyles();
        using var app = new ApplicationContext();
        using var pane = new WebPane(parent);
        _ = pane.Handle;
        using var watchdog = new System.Windows.Forms.Timer { Interval = 500 };
        watchdog.Tick += (_, _) =>
        {
            if (!BelongsTo(parent, pid)) app.ExitThread();
        };
        watchdog.Start();
        pane.CloseRequested += app.ExitThread;
        _ = ReadCommands(pane, app);
        Application.Run(app);
    }

    private static bool BelongsTo(nint handle, uint pid) =>
        GetWindowThreadProcessId(handle, out var process) != 0 && process == pid;

    private static Task ReadCommands(WebPane pane, ApplicationContext app) => Task.Run(() =>
    {
        var options = new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
        try
        {
            while (Console.ReadLine() is { } line)
            {
                var command = JsonSerializer.Deserialize<Command>(line, options);
                if (command is not null) pane.BeginInvoke(() => pane.Apply(command));
            }
        }
        catch (IOException) { }
        catch (InvalidOperationException) { }
        catch (JsonException) { }
        finally
        {
            if (pane.IsHandleCreated)
            {
                try { pane.BeginInvoke(app.ExitThread); }
                catch (InvalidOperationException) { }
            }
        }
    });

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(nint window, out uint pid);
}
