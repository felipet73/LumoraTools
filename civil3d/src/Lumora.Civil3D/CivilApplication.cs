using System.Windows.Input;
using Autodesk.AutoCAD.Runtime;
using Autodesk.AutoCAD.Windows;
using Autodesk.Windows;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

[assembly: ExtensionApplication(typeof(Lumora.Civil3D.CivilApplication))]
[assembly: CommandClass(typeof(Lumora.Civil3D.CivilApplication))]

namespace Lumora.Civil3D;

/// <summary>Lumora para Civil 3D: comandos LUMORACIVIL y LUMORACIVILRECARGAR y pestaña de cinta.</summary>
public sealed partial class CivilApplication : IExtensionApplication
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

    [CommandMethod("LUMORAOBRALINEAL", CommandFlags.Session)]
    public static void ExportLinear()
    {
        var doc = Acad.DocumentManager.MdiActiveDocument;
        if (doc is null) return;
        var dialog = new Microsoft.Win32.SaveFileDialog
        {
            Title = "Obra lineal a Blender", Filter = "LandXML 1.2|*.xml",
            FileName = System.IO.Path.GetFileNameWithoutExtension(doc.Name) + ".xml",
            AddExtension = true, OverwritePrompt = true
        };
        if (dialog.ShowDialog() != true) return;
        try
        {
            var drawing = CivilReader.Read(doc, true);
            foreach (var warning in drawing.Warnings) doc.Editor.WriteMessage($"\nLumora · {warning}");
            int axes = drawing.Alignments.Count(x => x.Points.Count >= 2);
            if (axes == 0 && drawing.Items.Count == 0 && !drawing.Surfaces.Any(s => s.Triangles.Count > 0))
            {
                doc.Editor.WriteMessage("\nLumora · Sin geometría exportable. Revisa los avisos.");
                return;
            }
            var xml = LandXmlWriter.Write(drawing, DateTime.Now);
            if (System.Text.Encoding.UTF8.GetByteCount(xml) > 32 * 1024 * 1024)
            {
                doc.Editor.WriteMessage("\nLumora · Divide la exportación para no superar 32 MiB.");
                return;
            }
            System.IO.File.WriteAllText(dialog.FileName, xml);
            doc.Editor.WriteMessage($"\nLumora · {axes} ejes, {drawing.Alignments.Sum(a => a.Sections.Count)} perfiles, " +
                $"{drawing.Items.Count} piezas de corredores y redes. Abre {dialog.FileName} en Terreno y CAD 3D.\n");
        }
        catch (System.Exception ex) { doc.Editor.WriteMessage($"\nLumora · Error al exportar · {ex.Message}\n"); }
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
        source.Items.Add(new RibbonButton
        {
            Id = TabId + ".Linear",
            Text = "Obra lineal a Blender",
            ShowText = true,
            ToolTip = "Guardar LandXML de terreno, ejes, perfiles, corredores y redes para revisar en Blender.",
            CommandHandler = new Run(ExportLinear),
        });
        source.Items.Add(new RibbonButton { Id=TabId+".Mass", Text="Diagrama de masas", ShowText=true,
            ToolTip="Dibujar el balance por progresivas desde el JSON de Blender.",
            CommandHandler=new Run(() => Acad.DocumentManager.MdiActiveDocument?.SendStringToExecute("LUMORAMASAS ",true,false,false)) });
        source.Items.Add(new RibbonButton { Id=TabId+".Grade", Text="Rasante optimizada", ShowText=true,
            ToolTip="Crear un perfil de diseño alternativo desde el JSON de masas.",
            CommandHandler=new Run(() => Acad.DocumentManager.MdiActiveDocument?.SendStringToExecute("LUMORARASANTE ",true,false,false)) });
        source.Items.Add(new RibbonButton { Id=TabId+".Sight", Text="Visibilidad 3D", ShowText=true,
            ToolTip="Revisar visuales temporales y obstáculos del JSON de Blender.",
            CommandHandler=new Run(() => Acad.DocumentManager.MdiActiveDocument?.SendStringToExecute("LUMORAVISIBILIDAD ",true,false,false)) });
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
