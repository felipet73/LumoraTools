using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace Lumora.Civil3D;

/// <summary>WebView2 page of the Lumora palette in Civil 3D, bound to <see cref="CivilBridge"/>.</summary>
internal sealed class CivilWebPane : Grid, IDisposable
{
    private readonly Uri? portal = PanelAddress.Resolve(Environment.GetEnvironmentVariable(PanelAddress.Setting));
    private readonly TextBlock status = new() { Margin = new Thickness(12), TextWrapping = TextWrapping.Wrap };
    private readonly Button reload = new() { Content = "↻ Recargar", Margin = new Thickness(4), MinHeight = 25 };
    private WebView2? browser;
    private bool started;
    private bool disposed;

    internal CivilWebPane()
    {
        Background = SystemColors.WindowBrush;
        RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        RowDefinitions.Add(new RowDefinition());
        var bar = new StackPanel { Orientation = Orientation.Horizontal };
        bar.Children.Add(reload);
        Children.Add(bar);
        SetRow(status, 1);
        Children.Add(status);
        status.Text = portal is null
            ? $"Configura {PanelAddress.Setting} con la URL HTTPS de LumoraNet y reinicia Civil 3D."
            : "Cargando LumoraNet…";
        reload.Click += (_, _) => Reload();
        Loaded += (_, _) => _ = StartAsync();
    }

    internal void Reload()
    {
        if (browser?.CoreWebView2 is { } core) core.Navigate(portal!.AbsoluteUri);
        else _ = StartAsync(force: true);
    }

    private async Task StartAsync(bool force = false)
    {
        if (portal is null || disposed || (started && !force)) return;
        started = true;
        try
        {
            var profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Lumora", "Civil3D", "WebView2");
            var environment = await CoreWebView2Environment.CreateAsync(userDataFolder: profile);
            if (disposed) return;
            browser ??= new WebView2();
            if (!Children.Contains(browser))
            {
                SetRow(browser, 1);
                Children.Add(browser);
            }
            await browser.EnsureCoreWebView2Async(environment);
            if (disposed) return;
            Configure(browser.CoreWebView2);
            status.Visibility = Visibility.Collapsed;
            browser.CoreWebView2.Navigate(portal.AbsoluteUri);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            started = false;
            status.Text = "Instala Microsoft Edge WebView2 Runtime y pulsa Recargar.";
            status.Visibility = Visibility.Visible;
        }
        catch (Exception error)
        {
            started = false;
            status.Text = $"No se pudo abrir LumoraNet ({error.Message}). Pulsa Recargar.";
            status.Visibility = Visibility.Visible;
        }
    }

    private void Configure(CoreWebView2 core)
    {
        core.Settings.AreHostObjectsAllowed = false;
        core.Settings.IsWebMessageEnabled = true;
        core.WebMessageReceived += (_, args) =>
        {
            // Only the configured panel page may talk to the drawing.
            if (!IsPanel(args.Source) || !IsPanel(core.Source)) return;
            var message = args.WebMessageAsJson;
            Dispatcher.BeginInvoke(DispatcherPriority.Normal, new Action(() =>
            {
                if (disposed || !IsPanel(core.Source)) return;
                var reply = CivilBridge.Respond(message);
                if (reply is not null) core.PostWebMessageAsJson(reply);
            }));
        };
        core.NavigationStarting += (_, args) =>
        {
            if (!CivilProtocol.IsSafeUrl(args.Uri)) args.Cancel = true;
        };
        core.NewWindowRequested += (_, args) =>
        {
            args.Handled = true;
            if (args.IsUserInitiated && CivilProtocol.IsSafeUrl(args.Uri))
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(args.Uri) { UseShellExecute = true });
        };
    }

    private bool IsPanel(string source) =>
        portal is not null && Uri.TryCreate(source, UriKind.Absolute, out var address)
        && string.Equals(address.GetLeftPart(UriPartial.Authority), portal.GetLeftPart(UriPartial.Authority),
            StringComparison.OrdinalIgnoreCase)
        && address.AbsolutePath.StartsWith(portal.AbsolutePath, StringComparison.Ordinal);

    public void Dispose()
    {
        disposed = true;
        browser?.Dispose();
        browser = null;
    }
}
