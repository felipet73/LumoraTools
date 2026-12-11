using System.Windows.Input;
using Autodesk.AutoCAD.Runtime;
using Autodesk.AutoCAD.Windows;
using Autodesk.Windows;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

[assembly: ExtensionApplication(typeof(Lumora.Civil3D.CivilApplication))]
[assembly: CommandClass(typeof(Lumora.Civil3D.CivilApplication))]

namespace Lumora.Civil3D;

/// <summary>Lumora para Civil 3D: comandos LUMORACIVIL y LUMORACIVILRECARGAR y pestaña de cinta.</summary>
public sealed class CivilApplication : IExtensionApplication
{
    private const string TabId = "Lumora.Civil3D.Ribbon";
    private static readonly Guid PaletteId = new("6b0a4f52-2a31-4c55-9d3e-1f0e9a7c2b84");
    private static PaletteSet? palette;
    private static CivilWebPane? pane;

    public void Initialize()
    {
        ComponentManager.ItemInitialized += (_, _) => AddRibbon();
        Acad.Idle += FirstIdle;
    }

    public void Terminate()
    {
        pane?.Dispose();
        palette?.Dispose();
    }

    private static void FirstIdle(object? sender, EventArgs e)
    {
        Acad.Idle -= FirstIdle;
        AddRibbon();
    }

    [CommandMethod("LUMORACIVIL", CommandFlags.Session)]
    public static void Open()
    {
        if (palette is null)
        {
            pane = new CivilWebPane();
            palette = new PaletteSet("Lumora · Civil 3D", PaletteId)
            {
                MinimumSize = new System.Drawing.Size(320, 300),
                DockEnabled = DockSides.Left | DockSides.Right,
                Style = PaletteSetStyles.ShowCloseButton | PaletteSetStyles.ShowAutoHideButton,
            };
            palette.AddVisual("LumoraNet", pane, true);
        }
        palette.Visible = true;
    }

    [CommandMethod("LUMORACIVILRECARGAR", CommandFlags.Session)]
    public static void Reload()
    {
        Open();
        pane?.Reload();
    }

    private static void AddRibbon()
    {
        var ribbon = ComponentManager.Ribbon;
        if (ribbon is null || ribbon.Tabs.Any(t => t.Id == TabId)) return;
        var source = new RibbonPanelSource { Id = TabId + ".Panel", Title = "LumoraNet" };
        source.Items.Add(new RibbonButton
        {
            Id = TabId + ".Open",
            Text = "Abrir Lumora",
            ShowText = true,
            ToolTip = "Abre el panel de LumoraNet: alineamientos, superficies, corte y relleno, LandXML.",
            CommandHandler = new Run(Open),
        });
        source.Items.Add(new RibbonButton
        {
            Id = TabId + ".Reload",
            Text = "Recargar panel",
            ShowText = true,
            CommandHandler = new Run(Reload),
        });
        var tab = new RibbonTab { Id = TabId, Title = "Lumora Civil" };
        tab.Panels.Add(new RibbonPanel { Source = source });
        ribbon.Tabs.Add(tab);
    }

    private sealed class Run(Action action) : ICommand
    {
        public bool CanExecute(object? parameter) => true;
        public void Execute(object? parameter) => action();
        public event EventHandler? CanExecuteChanged
        {
            add { }
            remove { }
        }
    }
}
