using System;
using System.IO;
using System.Linq;
using System.Windows.Forms;

namespace Lumora.Structures
{
    internal static class Panel
    {
        public static void Bind(Form form, string host, Func<string> model, Func<Member[]> export, Action<Member[]> select, Func<string> path, Func<Change[], Member[]> apply, Func<Factor[]> factors, Action<Factor[], Factor[]> applyFactors, Func<Member[], ForcePoint[]> readForces)
        {
            form.Text = "Lumora · " + host;
            form.AutoScaleMode = AutoScaleMode.Font;
            form.ClientSize = new System.Drawing.Size(810, 615);
            form.FormBorderStyle = FormBorderStyle.FixedDialog;
            form.MaximizeBox = false;
            var tip = new Label { Left = 18, Top = 16, Width = 430, Height = 48, Text = "Selecciona barras rectas en el modelo. Abre el JSON en Blender desde Pórtico 3D. Para localizar una selección de vuelta, usa el mismo modelo." };
            var save = new Button { Left = 18, Top = 74, Width = 209, Height = 42, Text = "Guardar selección JSON" };
            var find = new Button { Left = 239, Top = 74, Width = 210, Height = 42, Text = "Localizar selección de Blender" };
            var status = new Label { Left = 18, Top = 540, Width = 771, Height = 66, Text = "Intercambio local · Ejes globales en milímetros. Los elementos sin sección I compatible se envían como ejes." };
            form.Controls.AddRange(new Control[] { tip, save, find, status });
            var label = new Label { Left = 470, Top = 16, Width = 315, Height = 24, Text = "Vínculo local · Copiar código en Blender" };
            var code = new TextBox { Left = 470, Top = 42, Width = 317, UseSystemPasswordChar = true };
            var compare = new Button { Left = 470, Top = 74, Width = 317, Height = 42, Text = "Comparar selección con Blender" };
            var table = new DataGridView
            {
                Left = 18,
                Top = 129,
                Width = 769,
                Height = 245,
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
            var send = new Button { Left = 18, Top = 385, Width = 375, Height = 40, Text = "Aplicar filas en Blender", Enabled = false };
            var receive = new Button { Left = 406, Top = 385, Width = 381, Height = 40, Text = "Aplicar barras en " + host, Enabled = false };
            form.Controls.AddRange(new Control[] { label, code, compare, table, send, receive });
            var inspectForces = new Button { Left = 18, Top = 480, Width = 375, Height = 40, Text = "Ver resultados de Blender y otros modelos", Enabled = false };
            var importForces = new Button { Left = 406, Top = 480, Width = 381, Height = 40, Text = "Comparar esfuerzos de " + host, Enabled = false };
            form.Controls.AddRange(new Control[] { inspectForces, importForces });
            Review review = null;
            Sync link = null;
            var import = new Button { Left = 18, Top = 432, Width = 375, Height = 40, Enabled = false };
            var publish = new Button { Left = 406, Top = 432, Width = 381, Height = 40, Enabled = false, Text = host == "Tekla" ? "Guardar referencia en Tekla" : "Aplicar factores en ETABS" };
            form.Controls.AddRange(new Control[] { import, publish });
            table.DefaultCellStyle.WrapMode = DataGridViewTriState.True;
            table.AutoSizeRowsMode = DataGridViewAutoSizeRowsMode.AllCells;
            string Axis(Member m) => m == null ? "—" : m.profile + " · " + m.material + (m.overrideName == null ? "" : " (sustitución)") + "\n" +
                string.Join("", (m.loads ?? Array.Empty<LineLoad>()).Select(t => $"{t.pattern} {t.axis} = {t.value:G9} " + (host == "ETABS" ? "kN/m" : "ud. nativa") + "\n")) + string.Join(" → ", new[] { m.start, m.end }.Select(p => "(" + string.Join(", ", p.Select(x => x.ToString("0.##"))) + ")"));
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
                inspectForces.Enabled = importForces.Enabled = send.Enabled = receive.Enabled = import.Enabled = publish.Enabled = false;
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
                inspectForces.Enabled = importForces.Enabled = send.Enabled = receive.Enabled = true;
                var state = result.book?.state;
                import.Text = "Factores → Blender · " + State(state);
                import.Enabled = new[] { "new", "incoming", "conflict", "aligned" }.Contains(state);
                publish.Enabled = state == "outgoing" || state == "conflict";
            }
            code.TextChanged += (s, e) => Clear();
            compare.Click += (s, e) =>
            {
                Clear();
                try
                {
                    link = new Sync(code.Text, host, path());
                    var live = Live();
                    ShowRows(link.Call<Review>("Stage", new Request { packet = live, terms = factors() }), live);
                    status.Text = "Elige filas con Ctrl o Mayús. Los conflictos requieren confirmación. Compara perfiles, materiales y cargas. Los factores afectan al modelo completo.";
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
                            Assignment.Check(change.native, change.blender, current.members, host);
                        }
                        review.Check(Live());
                        var applied = apply(changes);
                        written = true;
                        foreach (var row in applied)
                        {
                            Sync.Match(byId[row.id], row);
                            current.members[Array.FindIndex(current.members, x => x.id == row.id)] = row;
                        }
                        var aligned = link.Call<Review>("Stage", new Request { packet = current, terms = factors() });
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
            void Combinations(bool toHost)
            {
                bool written = false;
                try
                {
                    var book = review.book;
                    var target = toHost ? host : "Blender";
                    var old = toHost ? book.native : book.blender;
                    var next = toHost ? book.blender : book.native;
                    Factor.Validate(old); Factor.Validate(next);
                    string Summary(Factor[] terms) => string.Join("\r\n", terms.Select(x => $"{x.combo} · {x.caseName} × {x.factor:G12}"));
                    using (var dialog = new Form { Width = 680, Height = 480, Text = "Combinaciones del modelo · " + State(book.state), StartPosition = FormStartPosition.CenterParent })
                    {
                        var ok = new Button { Text = "Confirmar en " + target, DialogResult = DialogResult.OK, Dock = DockStyle.Bottom, Height = 40 };
                        var cancel = new Button { Text = "Cancelar", DialogResult = DialogResult.Cancel, Dock = DockStyle.Bottom, Height = 40 };
                        dialog.Controls.Add(new TextBox
                        {
                            ReadOnly = true,
                            Multiline = true,
                            ScrollBars = ScrollBars.Both,
                            WordWrap = false,
                            Dock = DockStyle.Fill,
                            Text = (host == "Tekla" ? "Solo referencia de proyecto. Sin efecto sobre el cálculo de Tekla." : "Afecta a todo el modelo. Recalcula sobre una copia.") +
                           "\r\nAntes en " + target + "\r\n" + Summary(old) + "\r\nDespués en " + target + "\r\n" + Summary(next)
                        });
                        dialog.Controls.Add(ok); dialog.Controls.Add(cancel); dialog.CancelButton = cancel;
                        if (dialog.ShowDialog(form) != DialogResult.OK) return;
                    }
                    var current = Live();
                    if (new Sync(code.Text, host, path()).scope != link.scope) throw new InvalidDataException("Cambió el archivo.");
                    review.Check(current);
                    Factor.Match(book.native, factors());
                    var req = new Request { revision = review.revision, operation = "fetch", overwrite = book.state == "conflict" };
                    if (toHost)
                    {
                        var proposed = link.Call<Request>("Factors", req);
                        Factor.Match(book.blender, proposed.terms);
                        applyFactors(book.native, book.blender);
                        written = true;
                        var staged = link.Call<Review>("Stage", new Request { packet = current, terms = factors() });
                        staged.Check(current);
                        Factor.Match(book.blender, staged.book.native);
                        if (staged.book.state != "aligned") throw new InvalidDataException("Revisa los cambios simultáneos.");
                        req.revision = staged.revision; req.overwrite = false;
                    }
                    req.operation = "receive";
                    ShowRows(link.Call<Review>("Factors", req), current);
                    status.Text = "Factores confirmados en " + target + ". Guarda la copia y revisa el cálculo.";
                }
                catch (Exception ex) { Clear(); status.Text = (written ? "Se escribió el modelo. Vuelve a comparar. " : "") + ex.Message; }
            }
            import.Click += (s, e) => Combinations(false);
            publish.Click += (s, e) => Combinations(true);
            void Results(bool importResults)
            {
                try
                {
                    var changes = table.SelectedRows.Cast<DataGridViewRow>().Select(r => (Change)r.Tag).ToArray();
                    if (changes.Length == 0 || changes.Length > 50 || changes.Any(c => c.state != "same"))
                        throw new InvalidDataException("Selecciona entre 1 y 50 barras sin cambios pendientes.");
                    var selected = changes.Select(c => c.native).ToArray();
                    var ids = selected.Select(r => r.id).ToArray();
                    void CheckModel()
                    {
                        if (new Sync(code.Text, host, path()).scope != link.scope) throw new InvalidDataException("Cambió el modelo.");
                        review.Check(Live());
                        if (review.book != null) Factor.Match(review.book.native, factors());
                    }
                    CheckModel();
                    var request = new Request { revision = review.revision, ids = ids, operation = importResults ? "preview" : "read" };
                    if (importResults)
                    {
                        request.samples = readForces(selected);
                        ForcePoint.Check(request.samples, ids);
                    }
                    var sheet = link.Call<ForceSheet>("Results", request);
                    using (var dlg = new Form { Width = 1090, Height = 595, Text = "Resultados · " + host, StartPosition = FormStartPosition.CenterParent })
                    {
                        var grid = new DataGridView
                        {
                            ReadOnly = true,
                            AllowUserToAddRows = false,
                            AllowUserToDeleteRows = false,
                            RowHeadersVisible = false,
                            Dock = DockStyle.Fill,
                            AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.DisplayedCells
                        };
                        foreach (string col in new[] { "Aplicación", "Modelo", "Barra", "Caso", "Paso", "x/L", "N", "Vy", "Vz", "T", "My", "Mz", "Registro" })
                            grid.Columns.Add(col, col);
                        foreach (var p in sheet.items)
                        {
                            object val(int i) => p.values[i].HasValue ? (object)p.values[i].Value : "—";
                            grid.Rows.Add(p.host, p.model, p.name, p.caseName, p.step, p.station, val(0), val(1), val(2), val(3), val(4), val(5), p.stamp);
                        }
                        var description = new TextBox
                        {
                            Dock = DockStyle.Top,
                            Multiline = true,
                            ReadOnly = true,
                            ScrollBars = ScrollBars.Vertical,
                            Height = 90,
                            Text = "Fuerzas en kN y momentos en kN·m. Ejes y signos propios de cada programa. ETABS usa P, V2, V3, T, M2 y M3. Blender muestra el caso H1 con compresión positiva. Verifica equivalencia de casos, pasos y orientación. Las envolventes pueden contener extremos no simultáneos.\r\n" +
                            "Los registros guardados corresponden a la última lectura y requieren revisar el modelo completo. " + (sheet.items.Length == 0 ? "No hay resultados vinculados. " : "") + string.Join(" ", sheet.notes)
                        };
                        var saveResults = new Button { Dock = DockStyle.Bottom, Height = 40, Text = "Reemplazar las lecturas de " + host + " en Blender", DialogResult = DialogResult.OK, Visible = importResults };
                        var close = new Button { Dock = DockStyle.Bottom, Height = 38, DialogResult = DialogResult.Cancel, Text = "Cerrar" };
                        dlg.CancelButton = close;
                        dlg.Controls.AddRange(new Control[] { grid, description, saveResults, close });
                        if (dlg.ShowDialog(form) != DialogResult.OK || !importResults) return;
                    }
                    CheckModel();
                    ForcePoint.Match(request.samples, readForces(selected), ids);
                    request.operation = "save"; request.proof = sheet.proof;
                    var reply = link.Call<ForceSheet>("Results", request);
                    status.Text = string.Join(" ", reply.notes);
                }
                catch (Exception ex) { status.Text = "Revisa los resultados. " + ex.Message; }
            }
            inspectForces.Click += (s, e) => Results(false);
            importForces.Click += (s, e) => Results(true);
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
