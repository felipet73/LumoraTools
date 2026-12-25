using System;
using System.IO;
using System.Linq;
using System.Windows.Forms;

namespace Lumora.Structures
{
    internal static class Panel
    {
        public static void Bind(Form form, string host, Func<string> model, Func<Member[]> export, Action<Member[]> select, Func<string> path, Func<Change[], Member[]> apply)
        {
            form.Text = "Lumora · " + host;
            form.AutoScaleMode = AutoScaleMode.Font;
            form.ClientSize = new System.Drawing.Size(810, 555);
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.MaximizeBox = false;
            var tip = new Label { Left = 18, Top = 16, Width = 430, Height = 48, Text = "Selecciona barras rectas en el modelo. Abre el JSON en Blender desde Pórtico 3D. Para localizar una selección de vuelta, usa el mismo modelo." };
            var save = new Button { Left = 18, Top = 74, Width = 209, Height = 42, Text = "Guardar selección JSON" };
            var find = new Button { Left = 239, Top = 74, Width = 210, Height = 42, Text = "Localizar selección de Blender" };
            var status = new Label { Left = 18, Top = 483, Width = 771, Height = 66, Text = "Intercambio local · Ejes globales en milímetros. Los elementos sin sección I compatible se envían como ejes." };
            form.Controls.AddRange(new Control[] { tip, save, find, status });
            var label = new Label { Left = 470, Top = 16, Width = 315, Height = 24, Text = "Vínculo local · Copiar código en Blender" };
            var code = new TextBox { Left = 470, Top = 42, Width = 317, UseSystemPasswordChar = true };
            var compare = new Button { Left = 470, Top = 74, Width = 317, Height = 42, Text = "Comparar selección con Blender" };
            var table = new DataGridView
            {
                Left = 18,
                Top = 129,
                Width = 769,
                Height = 292,
                ReadOnly = true,
                MultiSelect = true,
                SelectionMode = DataGridViewSelectionMode.FullRowSelect,
                AllowUserToAddRows = false,
                AllowUserToDeleteRows = false,
                RowHeadersVisible = false
            };
            table.Columns.Add("name", "Barra"); table.Columns.Add("profile", "Perfil"); table.Columns.Add("state", "Cambio");
            table.Columns.Add("native", host + " · mm"); table.Columns.Add("local", "Blender · mm");
            table.Columns[2].Width = 117;
            table.Columns[3].Width = table.Columns[4].Width = 210;
            var send = new Button { Left = 18, Top = 432, Width = 375, Height = 40, Text = "Aplicar filas en Blender", Enabled = false };
            var receive = new Button { Left = 406, Top = 432, Width = 381, Height = 40, Text = "Aplicar ejes en " + host, Enabled = false };
            form.Controls.AddRange(new Control[] { label, code, compare, table, send, receive });
            Review review = null;
            Sync link = null;
            string Axis(Member m) => m == null ? "—" : string.Join(" → ", new[] { m.start, m.end }.Select(p => "(" + string.Join(", ", p.Select(x => x.ToString("0.##"))) + ")"));
            string State(string value)
            {
                switch (value)
                {
                    case "new": return "Nueva";
                    case "outgoing": return "En Blender";
                    case "incoming": return "En " + host;
                    case "conflict": return "Conflicto";
                    case "same": return "Sin cambios";
                    case "aligned": return "Confirmar par";
                    default: return "Bloqueada";
                }
            }
            Packet Live()
            {
                var packet = new Packet { source = host, model = model(), members = export() };
                packet.Validate(host, packet.model);
                if (packet.members.Length > 500) throw new InvalidDataException("Compara hasta 500 barras por lote.");
                return packet;
            }
            void Clear()
            {
                send.Enabled = receive.Enabled = false;
                table.Rows.Clear();
                review = null; link = null;
            }
            void ShowRows(Review result, Packet live)
            {
                result.Check(live);
                review = result;
                table.Rows.Clear();
                foreach (var x in review.rows)
                {
                    var index = table.Rows.Add(x.native.name, x.native.profile, State(x.state), Axis(x.native), Axis(x.blender));
                    var row = table.Rows[index]; row.Tag = x;
                    if (x.state == "conflict") row.DefaultCellStyle.BackColor = System.Drawing.Color.Bisque;
                }
                table.ClearSelection();
                send.Enabled = receive.Enabled = true;
            }
            code.TextChanged += (s, e) => Clear();
            compare.Click += (s, e) =>
            {
                Clear();
                try
                {
                    link = new Sync(code.Text, host, path());
                    var live = Live();
                    ShowRows(link.Call<Review>("Stage", new Request { packet = live }), live);
                    status.Text = "Elige filas con Ctrl o Mayús. Los conflictos requieren confirmación. Solo se modifican ejes en el programa de origen.";
                }
                catch (Exception ex) { Clear(); status.Text = ex.Message; }
            };
            void Transfer(bool toHost)
            {
                bool written = false;
                try
                {
                    var changes = table.SelectedRows.Cast<DataGridViewRow>().Select(r => (Change)r.Tag).ToArray();
                    var allowed = toHost ? new[] { "outgoing", "conflict" } : new[] { "new", "incoming", "aligned", "conflict" };
                    if (changes.Length == 0 || changes.Any(c => !allowed.Contains(c.state)))
                    {
                        status.Text = "Selecciona solo filas con cambios en la dirección elegida."; return;
                    }
                    bool conflicts = changes.Any(c => c.state == "conflict");
                    string to = toHost ? host : "Blender";
                    string note = toHost ? "Usa una copia. Revisa nudos, uniones, cargas y vuelve a calcular." : "Se reemplazará la geometría de las barras indicadas.";
                    if (MessageBox.Show(form, $"Aplicar {changes.Length} barras en {to}. " + (conflicts ? "Se sobrescribirán conflictos. " : "") + note,
                        "Confirmar cambios", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
                    var current = Live();
                    if (new Sync(code.Text, host, path()).scope != link.scope) throw new InvalidDataException("Cambió el archivo.");
                    review.Check(current);
                    var request = new Request { revision = review.revision, ids = changes.Select(x => x.id).ToArray(), overwrite = conflicts };
                    if (toHost)
                    {
                        var proposed = link.Call<Packet>("Fetch", request);
                        proposed.Validate(host, current.model);
                        var byId = proposed.members.ToDictionary(x => x.id);
                        foreach (var change in changes)
                        {
                            Sync.Match(change.blender, byId[change.id]);
                            Sync.CheckAxis(change.native, change.blender);
                        }
                        review.Check(Live());
                        var applied = apply(changes);
                        written = true;
                        foreach (var row in applied)
                        {
                            Sync.Match(byId[row.id], row);
                            current.members[Array.FindIndex(current.members, x => x.id == row.id)] = row;
                        }
                        var aligned = link.Call<Review>("Stage", new Request { packet = current });
                        aligned.Check(current);
                        var ids = aligned.rows.Where(x => request.ids.Contains(x.id) && x.state == "aligned").Select(x => x.id).ToArray();
                        if (aligned.rows.Any(x => request.ids.Contains(x.id) && x.state != "aligned" && x.state != "same"))
                            throw new InvalidDataException("Blender cambió durante la escritura.");
                        if (ids.Length > 0) aligned = link.Call<Review>("Pull", new Request { revision = aligned.revision, ids = ids });
                        ShowRows(aligned, current);
                    }
                    else ShowRows(link.Call<Review>("Pull", request), current);
                    status.Text = $"{changes.Length} barras aplicadas en {to}. Comprueba el resultado y guarda el modelo.";
                }
                catch (Exception ex) { Clear(); status.Text = (written ? "Modelo actualizado, falta confirmar en Blender. " : "") + ex.Message; }
            }
            send.Click += (s, e) => Transfer(false);
            receive.Click += (s, e) => Transfer(true);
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
