using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;

namespace Lumora.Blender.WebView;

internal sealed class WebPane : Panel
{
    private sealed class DragLabel : Label
    {
        protected override void WndProc(ref Message message)
        {
            // Treat the title as a client input surface, even when Windows
            // would pass pointer events through a static label.
            const int hitTest = 0x0084, mouseMove = 0x0200, leftDown = 0x0201, leftUp = 0x0202, leftButton = 0x0001;
            if (message.Msg == hitTest)
            {
                message.Result = 1; // HTCLIENT
                return;
            }
            bool dragging = message.Msg == mouseMove && Capture && (message.WParam.ToInt64() & leftButton) != 0;
            if (message.Msg is leftDown or leftUp || dragging)
            {
                long coordinates = message.LParam.ToInt64();
                var args = new MouseEventArgs(MouseButtons.Left, 1,
                    unchecked((short)coordinates), unchecked((short)(coordinates >> 16)), 0);
                if (message.Msg == leftDown) OnMouseDown(args);
                else if (message.Msg == leftUp) OnMouseUp(args);
                else OnMouseMove(args);
                return;
            }
            base.WndProc(ref message);
        }
    }

    private static readonly Color Surface = Color.FromArgb(35, 41, 49);
    private static readonly Color Ink = Color.FromArgb(235, 241, 248);
    private readonly nint parent;
    private readonly Panel header = new() { Dock = DockStyle.Top, BackColor = Surface };
    private readonly DragLabel heading = new()
    {
        Text = "⠿  Lumora", ForeColor = Ink, Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft,
        AutoEllipsis = true, Cursor = Cursors.SizeAll
    };
    private readonly FlowLayoutPanel actions = new()
    {
        Dock = DockStyle.Right, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, WrapContents = false
    };
    private readonly Button restore;
    private readonly ToolTip tooltips = new();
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
    private bool minimized;
    private Rectangle available;
    private Rectangle displayed;
    private int widthPercent = 42;
    private Point? preferredPosition;
    private (Point Mouse, Point Origin)? drag;

    public event Action? CloseRequested;

    public WebPane(nint parent)
    {
        this.parent = parent;
        BackColor = Surface;
        restore = HeaderButton("Mostrar Lumora", (_, _) => SetMinimized(false));
        restore.Dock = DockStyle.Fill;
        var reload = HeaderButton("Recargar", (_, _) => Reload());
        var hide = HeaderButton("Ocultar", (_, _) => SetMinimized(true));
        var close = HeaderButton("Cerrar", (_, _) => CloseRequested?.Invoke());
        actions.Controls.AddRange([reload, hide, close]);
        header.Controls.Add(heading);
        header.Controls.Add(actions);
        header.Controls.Add(restore);
        viewport.Controls.Add(status);
        Controls.Add(viewport);
        Controls.Add(header);
        tooltips.SetToolTip(heading, "Arrastra la barra para mover el panel");
        tooltips.SetToolTip(hide, "Reduce Lumora a una pestaña y conserva la página");

        heading.MouseDown += (_, e) =>
        {
            if (e.Button != MouseButtons.Left) return;
            drag = (heading.PointToScreen(e.Location), new Point(displayed.X - available.X, displayed.Y - available.Y));
            heading.Capture = true;
        };
        heading.MouseMove += (_, e) =>
        {
            if (e.Button != MouseButtons.Left || drag is not { } start) return;
            var mouse = heading.PointToScreen(e.Location);
            preferredPosition = new Point(start.Origin.X + mouse.X - start.Mouse.X, start.Origin.Y + mouse.Y - start.Mouse.Y);
            Place();
        };
        heading.MouseUp += (_, _) =>
        {
            drag = null;
            heading.Capture = false;
        };
        heading.MouseCaptureChanged += (_, _) => { if (!heading.Capture) drag = null; };
    }

    private static Button HeaderButton(string label, EventHandler click)
    {
        var button = new Button
        {
            Text = label, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            ForeColor = Ink, BackColor = Surface, FlatStyle = FlatStyle.Flat,
            Margin = new Padding(2, 0, 0, 0), Padding = new Padding(5, 0, 5, 0),
            UseVisualStyleBackColor = false, Cursor = Cursors.Hand
        };
        button.FlatAppearance.BorderSize = 0;
        button.Click += click;
        return button;
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) tooltips.Dispose();
        base.Dispose(disposing);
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
            available = command.Bounds is [var x, var y, > 0 and var width, > 0 and var height]
                ? new Rectangle(x, y, width, height) : Rectangle.Empty;
            widthPercent = Math.Clamp(command.WidthPercent ?? 42, 30, 80);
            Place();
        }
        else if (command.Action == "toggle") SetMinimized(!minimized);
        else if (command.Action == "show") SetMinimized(false);
        else if (command.Action == "open" && WebAddress(command.Url) is { } url)
        {
            address = url;
            heading.Text = "⠿  " + (command.Title ?? "Lumora");
            SetMinimized(false);
            if (browser?.CoreWebView2 is { } core) core.Navigate(url.AbsoluteUri);
            else _ = Initialize();
        }
    }

    private void SetMinimized(bool value)
    {
        minimized = value;
        Place();
    }

    private int ScalePixels(int pixels) => (int)Math.Round(pixels * DeviceDpi / 96.0);

    private void Place()
    {
        const uint noActivate = 0x10, noZOrder = 0x04;
        var region = Rectangle.Inflate(available, -ScalePixels(8), -ScalePixels(8));
        var tabSize = new Size(ScalePixels(144), ScalePixels(36));
        if (region.Width < tabSize.Width || region.Height < tabSize.Height)
        {
            if (shown) ShowWindow(Handle, 0);
            shown = false;
            return;
        }

        var compact = minimized || region.Width < ScalePixels(360) || region.Height < ScalePixels(250);
        restore.Visible = compact;
        heading.Visible = actions.Visible = viewport.Visible = !compact;
        header.Height = tabSize.Height;
        header.Padding = new Padding(ScalePixels(6), ScalePixels(3), ScalePixels(5), ScalePixels(3));
        Rectangle target;
        if (compact)
        {
            target = new Rectangle(region.Right - tabSize.Width, region.Bottom - tabSize.Height, tabSize.Width, tabSize.Height);
        }
        else
        {
            int width = Math.Min(Math.Clamp(region.Width * widthPercent / 100, ScalePixels(360), ScalePixels(630)), region.Width);
            int height = Math.Min(Math.Clamp(region.Height * 68 / 100, ScalePixels(250), ScalePixels(740)), region.Height);
            var position = preferredPosition ?? new Point(region.Right - width - available.X, region.Top - available.Y);
            int left = Math.Clamp(available.X + position.X, region.Left, region.Right - width);
            int top = Math.Clamp(available.Y + position.Y, region.Top, region.Bottom - height);
            target = new Rectangle(left, top, width, height);
        }
        if (displayed != target || !shown)
            SetWindowPos(Handle, 0, target.X, target.Y, target.Width, target.Height, shown ? noActivate | noZOrder : noActivate);
        displayed = target;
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
