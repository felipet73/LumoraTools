using System;
using System.IO;
using System.Linq;
using Lumora.Structures;

static void Reject(Action a)
{
    try { a(); } catch (InvalidDataException) { return; }
    throw new Exception("Faltó rechazar una selección incompatible");
}

var column = new Member
{
    id = "A1",
    name = "Columna 1",
    profile = "I 580",
    material = "A572 Gr. 50",
    start = new double[] { 0, 0, 0 },
    end = new double[] { 0, 0, 3200 },
    section = new double[] { 580, 320, 20, 26 }
};
column.normal = column.CsiNormal(0);
var axis = new Member { id = "B2", name = "Viga 2", profile = "RHS", start = column.end, end = new double[] { 3000, 0, 3200 } };
if (column.normal[1] != 1 || axis.CsiNormal(0)[1] != -1 || Math.Abs(axis.CsiNormal(90)[2] + 1) > 1e-9)
    throw new Exception("Rotación incorrecta");
foreach (var host in new[] { "Tekla", "ETABS" })
{
    column.sourceGroup = host == "Tekla" ? "17" : "Nivel 1";
    column.loads = new[] { new LineLoad { key = "LL", pattern = "LL", axis = host == "Tekla" ? "LZ" : "G", value = 9.5 } };
    var terms = new[] { new Factor { combo = "U", caseName = "D", factor = 1.2 } };
    Reject(() => Factor.Validate(new[] { terms[0], terms[0] }));
    Reject(() => Factor.Match(terms, Array.Empty<Factor>()));
    Reject(() => LineLoad.Validate(new[] { column.loads[0], column.loads[0] }));
    var packet = new Packet { source = host, model = "Pórtico 01", members = new[] { column, axis } };
    using var stream = new MemoryStream();
    packet.Save(stream);
    stream.Position = 0;
    var result = Packet.Read(stream, host, packet.model);
    Packet.Match(column, result.members[0]);
    result.members[0].sourceGroup = "Cambiado";
    Reject(() => Sync.Match(column, result.members[0]));
    Reject(() => Assignment.Check(column, result.members[0], packet.members, host));
    result.members[0].sourceGroup = column.sourceGroup;
    result.members[0].loads[0].value = 5;
    Assignment.Check(column, result.members[0], packet.members, host);
    Reject(() => Sync.Match(column, result.members[0]));
    result.members[0].loads[0].axis = "LX";
    Reject(() => Assignment.Check(column, result.members[0], packet.members, host));
    Reject(() => result.Validate(host, "Otro"));
    Reject(() => result.Validate("Otro", packet.model));
    result.members[0].end[2] += 1;
    Reject(() => Packet.Match(column, result.members[0]));
    result.members[1].id = column.id;
    Reject(() => result.Validate(host, packet.model));
    string code = "48731:" + new string('a', 32);
    string path = Path.GetFullPath("Project.edb");
    Reject(() => new Sync("48730:" + new string('a', 32), host, path));
    Reject(() => new Sync("48731:invalid", host, path));
    if (new Sync(code, host, path).scope == new Sync(code, host, path + "1").scope) throw new Exception("Se confundieron modelos.");
    var view = new Review { revision = "x", source = host, model = packet.model, rows = packet.members.Select(m => new Change { id = m.id, native = m }).ToArray() };
    view.Check(packet);
    stream.Position = 0;
    var moved = Packet.Read(stream, host, packet.model);
    moved.members[0].end[2] += 300;
    Sync.CheckAxis(column, moved.members[0]);
    Reject(() => view.Check(moved));
    moved.members[0].profile = "Otra";
    Reject(() => Sync.CheckAxis(column, moved.members[0]));
    var log = "";
    try
    {
        Sync.Apply(view.rows, (row, undo) =>
        {
            log += (undo ? "-" : "+") + row.id;
            if (!undo && row.id == axis.id) throw new InvalidOperationException();
        }, () => log += "!");
        throw new Exception("Se ignoró el rechazo");
    }
    catch (InvalidOperationException)
    {
        if (log != "+A1+B2-B2-A1!") throw new Exception("Orden de recuperación inválido");
    }
    // Optional end-to-end test. Use a new empty scene in an isolated Blender process.
    var live = Environment.GetEnvironmentVariable("LUMORA_TEST_LINK");
    if (!string.IsNullOrEmpty(live))
    {
        var link = new Sync(live, host, path);
        var r = link.Call<Review>("Stage", new Request { packet = packet });
        r.Check(packet);
        var ids = packet.members.Select(m => m.id).ToArray();
        var loaded = link.Call<Review>("Pull", new Request { revision = r.revision, ids = ids });
        loaded.Check(packet);
        if (loaded.rows.Any(x => x.state != "same")) throw new Exception("Copia de origen incorrecta");
        var local = link.Call<Review>("Move", new Request { revision = loaded.revision, ids = ids, delta = new double[] { 10, 20, 30 } });
        var desired = link.Call<Packet>("Fetch", new Request { revision = local.revision, ids = ids });
        desired.Validate(host, packet.model);
        foreach (var change in local.rows)
        {
            var proposed = desired.members.Single(m => m.id == change.id);
            Sync.Match(change.blender, proposed);
            Sync.CheckAxis(change.native, proposed);
            if (Member.Length(Member.Sub(Member.Sub(proposed.start, change.native.start), new double[] { 10, 20, 30 })) > 0.05)
                throw new Exception("Desplazamiento incorrecto");
        }
        var accepted = link.Call<Review>("Stage", new Request { packet = desired });
        if (accepted.rows.Any(x => x.state != "aligned")) throw new Exception("No se detectó la coincidencia");
        link.Call<Review>("Pull", new Request { revision = accepted.revision, ids = ids }).Check(desired);
        var refreshed = link.Call<Review>("Stage", new Request { packet = desired });
        if (refreshed.rows.Any(x => x.state != "same")) throw new Exception("Faltó actualizar la referencia");
        var staged = link.Call<Review>("Stage", new Request { packet = desired, terms = terms });
        var received = link.Call<Review>("Factors", new Request { operation = "receive", revision = staged.revision });
        Factor.Match(terms, received.book.blender);
        var point = new ForcePoint { id = "A1", caseName = "D", station = .5, step = "Caso 1", values = new double?[] { 4, -2, null, 6.2, 7, 0 } };
        var request = new Request { operation = "preview", revision = received.revision, ids = new[] { "A1" }, samples = new[] { point } };
        ForcePoint.Check(request.samples, request.ids);
        var points = link.Call<ForceSheet>("Results", request);
        if (!points.items.Any(x => x.host == host && x.values[2] == null && x.values[1] == -2)) throw new Exception("Estación inválida");
        request.proof = points.proof;
        request.operation = "save";
        link.Call<ForceSheet>("Results", request);
        request.operation = "read"; request.samples = null;
        var stored = link.Call<ForceSheet>("Results", request);
        if (!stored.items.Any(x => x.host == host && x.values[3] == 6.2)) throw new Exception("Falta lectura");
        var edited = link.Call<Review>("Factors", new Request { operation = "edit", revision = received.revision, combo = "U", caseName = "D", factor = 1.45 });
        var published = link.Call<Request>("Factors", new Request { operation = "fetch", revision = edited.revision });
        if (published.terms.Single().factor != 1.45) throw new Exception("Factor");
        var adjusted = link.Call<Review>("Assign", new Request { ids = new[] { "A1" }, operation = "load", key = "LL", value = 2.75, revision = edited.revision });
        var changed = adjusted.rows.First(x => x.id == "A1");
        Assignment.Check(changed.native, changed.blender, desired.members, host);
        if (changed.state != "outgoing" || changed.blender.loads[0].value != 2.75) throw new Exception("Carga");
        Console.WriteLine("OK · vínculo nativo · " + host);
    }
    if (args.Length > 0) File.WriteAllBytes(Path.Combine(args[0], host + ".json"), stream.ToArray());
    if (args.Length > 1)
    {
        using var back = File.OpenRead(Path.Combine(args[1], host + "-subset.json"));
        Packet.Match(column, Packet.Read(back, host, packet.model).members.Single());
    }
}
column.normal = new[] { 1d, 2, 3 };
Reject(column.Validate);
column.start[0] = double.NaN;
Reject(column.Validate);
Console.WriteLine("OK · identidad, coordenadas, giro, selección y rechazo de modelos distintos.");
