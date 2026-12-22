using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;

namespace Lumora.Blender.WebView;

internal sealed class WebPane : Panel
{
    private static readonly Color Surface = Color.FromArgb(35, 41, 49);
    private static readonly Color Ink = Color.FromArgb(235, 241, 248);
    private readonly nint parent;
    private readonly ToolStripLabel heading = new("Lumora");
    private readonly Panel viewport = new() { Dock = DockStyle.Fill };
    private readonly Label status = new()
    {
        BackColor = Surface, ForeColor = Ink, Dock = DockStyle.Fill,
        TextAlign = ContentAlignment.MiddleCenter, Padding = new Padding(16),
        Text = "Cargando Lumora…"
    };
    private WebView2? browser;
    private Uri? address;
    private bool initializing;
    private bool shown;

    public event Action? CloseRequested;

    public WebPane(nint parent)
    {
        this.parent = parent;
        BackColor = Surface;
        var toolbar = new ToolStrip
        {
            GripStyle = ToolStripGripStyle.Hidden,
            Dock = DockStyle.Top,
            BackColor = Surface,
            ForeColor = Ink,
            Padding = new Padding(6, 3, 6, 3)
        };
        var reload = new ToolStripButton("Recargar", null, (_, _) => Reload());
        var close = new ToolStripButton("Cerrar panel", null, (_, _) => CloseRequested?.Invoke())
        {
            Alignment = ToolStripItemAlignment.Right
        };
        toolbar.Items.AddRange([heading, new ToolStripSeparator(), reload, close]);
        viewport.Controls.Add(status);
        Controls.Add(viewport);
        Controls.Add(toolbar);
    }

    protected override CreateParams CreateParams
    {
        get
        {
            const int child = 0x40000000, clipSiblings = 0x04000000, clipChildren = 0x02000000;
            const int popup = unchecked((int)0x80000000), visible = 0x10000000;
            var parameters = base.CreateParams;
            parameters.Parent = parent;
            parameters.Style = (parameters.Style & ~(popup | visible)) | child | clipSiblings | clipChildren;
            return parameters;
        }
    }

    public void Apply(Command command)
    {
        if (command.Action == "layout")
        {
            UpdateBounds(command.Bounds);
        }
        else if (command.Action == "open" && WebAddress(command.Url) is { } url)
        {
            address = url;
            heading.Text = command.Title ?? "Lumora";
            if (browser?.CoreWebView2 is { } core) core.Navigate(url.AbsoluteUri);
            else _ = Initialize();
        }
    }

    private void UpdateBounds(int[]? bounds)
    {
        const uint noActivate = 0x10, noZOrder = 0x04;
        if (bounds is not [var x, var y, > 0 and var width, > 0 and var height])
        {
            if (shown) ShowWindow(Handle, 0);
            shown = false;
            return;
        }
        SetWindowPos(Handle, 0, x, y, width, height, shown ? noActivate | noZOrder : noActivate);
        if (!shown) ShowWindow(Handle, 4); // SW_SHOWNOACTIVATE
        shown = true;
    }

    private async Task Initialize()
    {
        if (initializing || address is null) return;
        initializing = true;
        ShowStatus("Cargando Lumora…");
        browser?.Dispose();
        var control = new WebView2 { Dock = DockStyle.Fill, DefaultBackgroundColor = Surface };
        browser = control;
        viewport.Controls.Add(control);
        status.BringToFront();
        try
        {
            var profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                       "Lumora", "Blender", "WebView2");
            var environment = await CoreWebView2Environment.CreateAsync(userDataFolder: profile);
            if (IsDisposed || control.IsDisposed) return;
            await control.EnsureCoreWebView2Async(environment);
            if (IsDisposed || control.IsDisposed) return;
            var core = control.CoreWebView2;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.NavigationStarting += (_, eventArgs) =>
            {
                if (WebAddress(eventArgs.Uri) is null) eventArgs.Cancel = true;
                else status.Visible = false;
            };
            core.NavigationCompleted += (_, eventArgs) =>
            {
                if (!eventArgs.IsSuccess && eventArgs.WebErrorStatus != CoreWebView2WebErrorStatus.OperationCanceled)
                    ShowStatus("No se pudo cargar Lumora. Revisa la dirección y pulsa Recargar.");
            };
            core.ProcessFailed += (_, _) => ShowStatus("El panel se interrumpió. Pulsa Recargar.");
            core.NewWindowRequested += (_, eventArgs) =>
            {
                eventArgs.Handled = true;
                if (!eventArgs.IsUserInitiated || WebAddress(eventArgs.Uri) is not { } target) return;
                if (WebAddress(core.Source) is { } current && current.GetLeftPart(UriPartial.Authority) == target.GetLeftPart(UriPartial.Authority))
                    core.Navigate(target.AbsoluteUri);
                else
                {
                    try { Process.Start(new ProcessStartInfo(target.AbsoluteUri) { UseShellExecute = true }); }
                    catch (Win32Exception) { ShowStatus("No se pudo abrir el enlace en el navegador."); }
                }
            };
            core.Navigate(address.AbsoluteUri);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            ShowStatus("Instala Microsoft Edge WebView2 Runtime y pulsa Recargar.");
        }
        catch (Exception)
        {
            ShowStatus("No se pudo iniciar el panel de Lumora. Pulsa Recargar.");
        }
        finally
        {
            initializing = false;
        }
    }

    private void Reload()
    {
        if (initializing) return;
        if (status.Visible) _ = Initialize();
        else browser?.CoreWebView2?.Reload();
    }

    private void ShowStatus(string text)
    {
        if (IsDisposed) return;
        status.Text = text;
        status.Visible = true;
        status.BringToFront();
    }

    private static Uri? WebAddress(string? value) =>
        Uri.TryCreate(value, UriKind.Absolute, out var uri) && uri.UserInfo.Length == 0 &&
        (uri.Scheme == Uri.UriSchemeHttps || (uri.Scheme == Uri.UriSchemeHttp && uri.Host is "localhost" or "127.0.0.1"))
            ? uri : null;

    [DllImport("user32.dll")]
    private static extern bool ShowWindow(nint window, int command);

    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(nint window, nint insertAfter, int x, int y, int width, int height, uint flags);
}
