using System;
using System.IO;
using System.Linq;
using System.Windows.Forms;

namespace Lumora.Structures
{
    internal static class Panel
    {
        public static void Bind(Form form, string host, Func<string> model, Func<Member[]> export, Action<Member[]> select)
        {
            form.Text = "Lumora · " + host;
            form.AutoScaleMode = AutoScaleMode.Font;
            form.ClientSize = new System.Drawing.Size(470, 225);
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.MaximizeBox = false;
            var tip = new Label { Left = 18, Top = 16, Width = 430, Height = 48, Text = "Selecciona barras rectas en el modelo. Abre el JSON en Blender desde Pórtico 3D. Para localizar una selección de vuelta, usa el mismo modelo." };
            var save = new Button { Left = 18, Top = 74, Width = 209, Height = 42, Text = "Enviar selección a Blender" };
            var find = new Button { Left = 239, Top = 74, Width = 210, Height = 42, Text = "Localizar selección de Blender" };
            var status = new Label { Left = 18, Top = 134, Width = 430, Height = 76, Text = "Intercambio local · Ejes globales en milímetros. Los elementos sin sección I compatible se envían como ejes." };
            form.Controls.AddRange(new Control[] { tip, save, find, status });
            const string filter = "Selección Lumora (*.json)|*.json";
            save.Click += (s, e) =>
            {
                try
                {
                    string name = model();
                    var p = new Packet { source = host, model = name, members = export() };
                    using (var memory = new MemoryStream())
                    using (var dialog = new SaveFileDialog { FileName = "Lumora-" + host + ".json", Filter = filter })
                    {
                        p.Save(memory);
                        if (memory.Length > 8 * 1024 * 1024) throw new InvalidDataException("Divide la selección en archivos menores de 8 MiB.");
                        if (dialog.ShowDialog(form) != DialogResult.OK) return;
                        File.WriteAllBytes(dialog.FileName, memory.ToArray());
                    }
                    status.Text = $"Enviadas {p.members.Length} barras de {name}. Solo eje en {p.members.Count(m => m.section == null)}.";
                }
                catch (Exception ex) { status.Text = "No se exportó la selección. " + ex.Message; }
            };
            find.Click += (s, e) =>
            {
                try
                {
                    using (var dialog = new OpenFileDialog { Filter = filter })
                    {
                        if (dialog.ShowDialog(form) != DialogResult.OK) return;
                        Packet p;
                        using (var stream = File.OpenRead(dialog.FileName)) p = Packet.Read(stream, host, model());
                        select(p.members);
                        status.Text = $"Localizadas {p.members.Length} barras de {p.model}.";
                    }
                }
                catch (Exception ex) { status.Text = "Revisa la selección. " + ex.Message; }
            };
        }
    }
}
